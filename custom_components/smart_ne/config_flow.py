"""Graphical setup and options. No YAML or fixed entity names."""
from copy import deepcopy
from uuid import uuid4

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import DOMAIN
from .controller import ACTION_LIMIT, DEFAULTS, FIELDS, default_stages, validate_stages
from .runtime import config_for, indevolt_device_ok


def sel(kind, **kwargs):
    return selector.selector({kind: kwargs})


def required(key, value=None):
    return vol.Required(key, **({"default": value} if value is not None else {}))


def optional(key, value=None):
    return vol.Optional(key, **({"default": value} if value else {}))


def num(lo, hi, step=1, unit=None):
    return sel("number", min=lo, max=hi, step=step, mode="box",
               **({"unit_of_measurement": unit} if unit else {}))


def meter_schema(cfg, first=False):
    items = {}
    if first:
        items[required("name", cfg.get("name", "Smart NE"))] = sel("text")
    items.update({
        required("meter", cfg.get("meter")): sel("entity", filter={"domain":"sensor", "device_class":"power"}),
        required("meter_reverse", cfg.get("meter_reverse", False)): sel("boolean"),
        optional("backup", cfg.get("backup")): sel("entity", filter={"domain":"sensor", "device_class":"power"}),
        required("backup_reverse", cfg.get("backup_reverse", False)): sel("boolean"),
    })
    return vol.Schema(items)


def meter_valid(data):
    return not data.get("backup") or data["meter"] != data["backup"]


def battery_schema(adapter, b):
    cap = ACTION_LIMIT if adapter == "indevolt" else 50000
    fields = {
        required("name", b.get("name", "Speicher")): sel("text"),
        required("soc", b.get("soc")): sel("entity", filter={"domain":"sensor"}),
    }
    if adapter == "indevolt":
        fields[required("device", b.get("device"))] = sel("device", filter={"integration":"indevolt"})
    else:
        fields[required("control", b.get("control"))] = sel("entity", filter={"domain":"number"})
        fields[required("reverse", b.get("reverse", False))] = sel("boolean")
    fields.update({
        required("capacity", b.get("capacity", 5600)): num(1, 200000, 1, "Wh"),
        required("min_soc", b.get("min_soc", 10)): num(0, 99, 1, "%"),
        required("release", b.get("release", 5)): num(0, 99, 1, "%"),
        required("max_soc", b.get("max_soc", 100)): num(1, 100, 1, "%"),
        required("dmin", b.get("dmin", 0)): num(0, cap, 1, "W"),
        required("dmax", b.get("dmax", 800)): num(0, cap, 1, "W"),
        required("cmin", b.get("cmin", 0)): num(0, cap, 1, "W"),
        required("cmax", b.get("cmax", 800)): num(0, cap, 1, "W"),
        required("enabled", b.get("enabled", True)): sel("boolean"),
        required("discharge_enabled", b.get("discharge_enabled", True)): sel("boolean"),
        required("charge_enabled", b.get("charge_enabled", True)): sel("boolean"),
    })
    return vol.Schema(fields)


def normalize_battery(data, key, adapter):
    b = dict(data, key=key, adapter=adapter)
    for k in ("capacity", "min_soc", "release", "max_soc", "dmin", "dmax", "cmin", "cmax"):
        b[k] = int(b[k])
    return b


def battery_error(hass, b, others):
    if (not b["name"].strip() or not 0 <= b["min_soc"] < b["max_soc"] <= 100
            or not 0 <= b["release"] <= b["max_soc"]-b["min_soc"]
            or not 0 <= b["dmin"] <= b["dmax"]
            or not 0 <= b["cmin"] <= b["cmax"] or b["capacity"] <= 0):
        return "invalid_battery"
    if b["adapter"] == "indevolt":
        if max(b["dmax"], b["cmax"]) > ACTION_LIMIT:
            return "invalid_battery"
        if not indevolt_device_ok(hass, b["device"], b["soc"]):
            return "invalid_mapping"
    if any(x["soc"] == b["soc"] or (x["adapter"] == b["adapter"] and
           x.get("device" if b["adapter"] == "indevolt" else "control") ==
           b.get("device" if b["adapter"] == "indevolt" else "control")) for x in others):
        return "duplicate_battery"
    return None


def resize_stages(cfg):
    size = len(cfg["batteries"])-1
    for direction in ("charge", "discharge"):
        stages = cfg["stages"][direction][:size]
        while len(stages) < size:
            if stages:
                last = stages[-1]
                stages.append({"on": last["on"]+700, "off": last["off"]+500})
            else:
                stages.append(default_stages(2)[0])
        cfg["stages"][direction] = stages


def settings_schema(cfg):
    items = {required(k, cfg[k]): num(lo, hi, step, unit)
             for k, (lo, hi, step, unit) in FIELDS.items()}
    for k in ("charge_enabled", "discharge_enabled"):
        items[required(k, cfg[k])] = sel("boolean")
    return vol.Schema(items)


def choice(options):
    return sel("select", options=options, mode="dropdown")


def battery_choice(batteries):
    return choice([{"value": b["key"], "label": b["name"]} for b in batteries])


class SmartNEConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        errors = {}
        if user_input is not None:
            if meter_valid(user_input) and user_input["name"].strip():
                self.cfg = {**user_input, "settings": dict(DEFAULTS), "batteries": [],
                            "stages": {"discharge": [], "charge": []}}
                return await self.async_step_adapter()
            errors["base"] = "invalid_meter"
        return self.async_show_form(step_id="user", data_schema=meter_schema({}, True), errors=errors)

    async def async_step_adapter(self, user_input=None):
        if user_input is not None:
            self.adapter = user_input["adapter"]
            return await self.async_step_battery()
        return self.async_show_form(step_id="adapter", data_schema=vol.Schema({
            required("adapter", "indevolt"): choice(["indevolt", "signed_number"])}))

    async def async_step_battery(self, user_input=None):
        errors = {}
        if user_input is not None:
            b = normalize_battery(user_input, uuid4().hex, self.adapter)
            error = battery_error(self.hass, b, [])
            if not error:
                self.cfg["batteries"].append(b)
                return self.async_create_entry(title=self.cfg["name"], data=self.cfg)
            errors["base"] = error
        return self.async_show_form(step_id="battery",
            data_schema=battery_schema(self.adapter, user_input or {}), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return SmartNEOptionsFlow()


class SmartNEOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        runtime = self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)
        if runtime and (runtime.armed or runtime.pending):
            return self.async_abort(reason="disarm_first")
        self.cfg = config_for(self.config_entry)
        return self.async_show_menu(step_id="init", menu_options=[
            "meter", "settings", "add", "edit", "remove", "threshold"])

    def finish(self):
        # If someone armed the switch during a long form, do not reload mid-operation.
        runtime = self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)
        if runtime and (runtime.armed or runtime.pending):
            return self.async_abort(reason="disarm_first")
        return self.async_create_entry(title="", data=self.cfg)

    async def async_step_meter(self, user_input=None):
        errors = {}
        if user_input is not None:
            if meter_valid(user_input):
                self.cfg.pop("backup", None)
                self.cfg.update(user_input)
                return self.finish()
            errors["base"] = "invalid_meter"
        return self.async_show_form(step_id="meter", data_schema=meter_schema(self.cfg), errors=errors)

    async def async_step_settings(self, user_input=None):
        errors = {}
        if user_input is not None:
            if user_input["meter_timeout"] < user_input["interval"]:
                errors["base"] = "invalid_settings"
            else:
                self.cfg["settings"] = {k: (float(v) if k == "gain" else int(v) if k in FIELDS else v)
                                        for k, v in user_input.items()}
                return self.finish()
        return self.async_show_form(step_id="settings",
            data_schema=settings_schema(user_input or self.cfg["settings"]), errors=errors)

    async def async_step_add(self, user_input=None):
        if user_input is not None:
            self.adapter = user_input["adapter"]
            self.edit_key = None
            return await self.async_step_battery()
        return self.async_show_form(step_id="add", data_schema=vol.Schema({
            required("adapter", "indevolt"): choice(["indevolt", "signed_number"])}))

    async def async_step_edit(self, user_input=None):
        if user_input is not None:
            self.edit_key = user_input["battery"]
            self.adapter = next(b["adapter"] for b in self.cfg["batteries"] if b["key"] == self.edit_key)
            return await self.async_step_battery()
        return self.async_show_form(step_id="edit", data_schema=vol.Schema({
            required("battery"): battery_choice(self.cfg["batteries"])}))

    async def async_step_battery(self, user_input=None):
        errors = {}
        old = next((b for b in self.cfg["batteries"] if b["key"] == self.edit_key), {})
        if user_input is not None:
            b = normalize_battery(user_input, self.edit_key or uuid4().hex, self.adapter)
            others = [x for x in self.cfg["batteries"] if x["key"] != self.edit_key]
            error = battery_error(self.hass, b, others)
            if not error:
                before = deepcopy(self.cfg)
                if self.edit_key:
                    self.cfg["batteries"] = [b if x["key"] == self.edit_key else x for x in self.cfg["batteries"]]
                else:
                    self.cfg["batteries"].append(b)
                resize_stages(self.cfg)
                if all(validate_stages(v) for v in self.cfg["stages"].values()):
                    return self.finish()
                self.cfg = before
                errors["base"] = "invalid_thresholds"
            else:
                errors["base"] = error
        return self.async_show_form(step_id="battery",
            data_schema=battery_schema(self.adapter, user_input or old), errors=errors)

    async def async_step_remove(self, user_input=None):
        if len(self.cfg["batteries"]) <= 1:
            return self.async_abort(reason="last_battery")
        if user_input is not None:
            self.cfg["batteries"] = [b for b in self.cfg["batteries"] if b["key"] != user_input["battery"]]
            resize_stages(self.cfg)
            return self.finish()
        return self.async_show_form(step_id="remove", data_schema=vol.Schema({
            required("battery"): battery_choice(self.cfg["batteries"])}))

    async def async_step_threshold(self, user_input=None):
        if len(self.cfg["batteries"]) < 2:
            return self.async_abort(reason="one_battery")
        if user_input is not None:
            self.stage_direction = user_input["direction"]
            self.stage_index = int(user_input["stage"])-2
            return await self.async_step_stage()
        return self.async_show_form(step_id="threshold", data_schema=vol.Schema({
            required("direction", "discharge"): choice(["discharge", "charge"]),
            required("stage", "2"): choice([str(i) for i in range(2, len(self.cfg["batteries"])+1)])}))

    async def async_step_stage(self, user_input=None):
        errors = {}
        stages = deepcopy(self.cfg["stages"][self.stage_direction])
        current = stages[self.stage_index]
        if user_input is not None:
            stages[self.stage_index] = {k: int(v) for k, v in user_input.items()}
            if validate_stages(stages):
                self.cfg["stages"][self.stage_direction] = stages
                return self.finish()
            errors["base"] = "invalid_thresholds"
        return self.async_show_form(step_id="stage", data_schema=vol.Schema({
            required("on", current["on"]): num(1, 50000, 1, "W"),
            required("off", current["off"]): num(0, 49999, 1, "W")}), errors=errors,
            description_placeholders={"stage": str(self.stage_index+2), "direction": self.stage_direction})
