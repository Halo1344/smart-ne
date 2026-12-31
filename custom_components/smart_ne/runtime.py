"""HA adapter: dry run, explicit arming, stale-data interlocks, safe writes."""
from __future__ import annotations

import asyncio
from collections import deque
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
from math import isfinite
from time import monotonic

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .controller import ACTION_LIMIT, Battery, Memory, allocate, requested_power, DEFAULTS, FIELDS, update_locks

_LOGGER = logging.getLogger(__name__)


def stamp(state):
    return getattr(state, "last_reported", state.last_updated)


@dataclass(frozen=True)
class Reading:
    status: str
    limit: float
    age: float | None = None
    at: datetime | None = None
    value: float | None = None

    def diagnostic(self):
        return {"status": self.status, "age_s": round(self.age, 1) if self.age is not None else None,
                "limit_s": self.limit, "last_reported": self.at.isoformat() if self.at else None}


def inspect_number(hass, entity, timeout, kind):
    """Keep the original validation rules, but retain the reason and age on failure."""
    if not entity:
        return Reading("not_configured", timeout)
    state = hass.states.get(entity)
    if state is None:
        return Reading("missing", timeout)
    at = None
    age = None
    try:
        at = stamp(state)
        age = (datetime.now(timezone.utc) - at).total_seconds()
    except (ValueError, TypeError, AttributeError):
        return Reading("invalid_timestamp", timeout)
    def result(status, value=None):
        return Reading(status, timeout, age, at, value)
    if state.state in ("unavailable", "unknown"):
        return result(state.state)
    try:
        val = float(state.state)
        if not isfinite(val):
            return result("invalid_value")
        if age > timeout:
            return result("stale")
        if age < -5:
            return result("future_timestamp")
        unit = state.attributes.get("unit_of_measurement")
        if kind == "power":
            if unit == "kW":
                val *= 1000
            elif unit != "W":
                return result("invalid_unit")
            if not isfinite(val):
                return result("invalid_value")
        elif unit != "%":
            return result("invalid_unit")
        elif not 0 <= val <= 100:
            return result("invalid_value")
        return result("ok", val)
    except (ValueError, TypeError, AttributeError):
        return result("invalid_value")


def read_number(hass, entity, timeout, kind):
    reading = inspect_number(hass, entity, timeout, kind)
    return (reading.value, reading.at) if reading.status == "ok" else (None, None)


def config_for(entry):
    cfg = deepcopy(dict(entry.options or entry.data))
    cfg["settings"] = {**DEFAULTS, **cfg.get("settings", {})}
    return cfg


def indevolt_device_ok(hass, device_id, soc_entity):
    device = dr.async_get(hass).async_get(device_id)
    entity = er.async_get(hass).async_get(soc_entity)
    return bool(device and any(domain == "indevolt" for domain, _ in device.identifiers)
                and entity and entity.device_id == device_id)


class Runtime:
    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.cfg = config_for(entry)
        self.store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self.memory = Memory()
        self.sim_memory = Memory()
        self.armed = False
        self.pending = set()
        self.commanded = {b["key"]: 0 for b in self.cfg["batteries"]}
        self.planned = dict(self.commanded)
        self.grid = None
        self.source = None
        self.socs = {}
        self.meter_readings = {}
        self.soc_readings = {}
        self.last_data_fault = ""
        self.last_data_fault_at = None
        self.data_fault_count = 0
        self.data_events = deque(maxlen=50)
        self._data_signature = ()
        self._blocking_signature = ()
        self._blocking_message = ""
        self.status = "dry_run"
        self.last_error = ""
        self.last_meter = None
        self.after_write = datetime.min.replace(tzinfo=timezone.utc)
        self.next_run = 0.0
        self.lock = asyncio.Lock()
        self.unsub = []
        self.signal = f"{DOMAIN}_{entry.entry_id}"
        self.stopped = False

    async def async_start(self):
        saved = await self.store.async_load() or {}
        self.memory.locked = {str(k): bool(v) for k, v in saved.get("locked", {}).items()}
        self.sim_memory.locked = dict(self.memory.locked)
        self.unsub.append(async_track_time_interval(self.hass, self.async_tick, timedelta(seconds=1)))
        self.unsub.append(self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self.async_shutdown))

    @callback
    def notify(self):
        async_dispatcher_send(self.hass, self.signal)

    def battery_data(self):
        batteries = []
        for b in self.cfg["batteries"]:
            reading = inspect_number(self.hass, b["soc"], self.cfg["settings"]["soc_timeout"], "soc")
            self.soc_readings[b["key"]] = reading
            soc = reading.value
            self.socs[b["key"]] = soc
            if soc is None:
                continue
            batteries.append(Battery(b["key"], soc, b["capacity"], b["min_soc"], b["release"],
                b["max_soc"], b["dmin"], b["dmax"], b["cmin"], b["cmax"],
                b["enabled"] and b["discharge_enabled"], b["enabled"] and b["charge_enabled"]))
        return batteries

    def meter(self):
        s = self.cfg["settings"]
        # Inspect the optional backup even when the primary is healthy.
        self.meter_readings = {
            key: inspect_number(self.hass, self.cfg.get(key), s["meter_timeout"], "power")
            for key in ("meter", "backup")
        }
        for key in ("meter", "backup"):
            entity = self.cfg.get(key)
            reading = self.meter_readings[key]
            if entity and reading.status == "ok":
                return reading.value * (-1 if self.cfg.get(f"{key}_reverse", False) else 1), entity, reading.at
        return None, None, None

    @staticmethod
    def describe_issues(issues):
        return "; ".join(
            f"{label}: {reading.status}" +
            (f" ({reading.age:.1f} s, limit {reading.limit:g} s)" if reading.age is not None else "")
            for label, reading in issues
        )

    def record_data_health(self, enabled, valid):
        """Record transitions, not every repeated stale sample; no control side effects."""
        issues = []
        blocking = []
        for key, label in (("meter", "Grid primary"), ("backup", "Grid backup")):
            reading = self.meter_readings[key]
            if self.cfg.get(key) and reading.status != "ok":
                issues.append((label, reading))
                if self.grid is None:
                    blocking.append((label, reading))
        for i, b in enumerate(self.cfg["batteries"], 1):
            if b["key"] not in enabled or b["key"] in valid:
                continue
            reading = self.soc_readings[b["key"]]
            label = f"Battery {i} SOC"
            if reading.status == "ok":
                reading = Reading("invalid_config", reading.limit, reading.age, reading.at)
            issues.append((label, reading))
            blocking.append((label, reading))
        signature = tuple((label, reading.status) for label, reading in issues)
        blocking_signature = tuple((label, reading.status) for label, reading in blocking)
        if blocking_signature != self._blocking_signature:
            self._blocking_message = self.describe_issues(blocking)
            self._blocking_signature = blocking_signature
        if signature != self._data_signature:
            now = datetime.now(timezone.utc).isoformat()
            if issues:
                self.last_data_fault = self.describe_issues(issues)
                self.last_data_fault_at = now
                self.data_fault_count += 1
                _LOGGER.warning("Smart NE readings: %s", self.last_data_fault)
            else:
                _LOGGER.info("Smart NE readings recovered")
            self.data_events.append({"at": now, "event": "fault" if issues else "recovered",
                "blocks_control": bool(blocking), "issues": [
                    {"channel": label, **reading.diagnostic()} for label, reading in issues]})
            self._data_signature = signature
        return self._blocking_message

    def validate_adapter(self, b, power=0):
        if b["adapter"] == "indevolt":
            if not indevolt_device_ok(self.hass, b["device"], b["soc"]):
                raise HomeAssistantError(f"{b['name']}: Indevolt device/SOC mapping invalid")
            if not all(self.hass.services.has_service("indevolt", a) for a in ("charge", "discharge")):
                raise HomeAssistantError("Indevolt charge/discharge actions unavailable")
            if abs(power) > ACTION_LIMIT:
                raise HomeAssistantError("Indevolt action limit exceeded")
        else:
            state = self.hass.states.get(b["control"])
            if state is None or state.state in ("unknown", "unavailable"):
                raise HomeAssistantError(f"{b['name']}: setpoint entity unavailable")
            attrs = state.attributes
            try:
                low, high, step = float(attrs["min"]), float(attrs["max"]), float(attrs["step"])
            except (KeyError, ValueError, TypeError) as exc:
                raise HomeAssistantError("Number entity must expose min/max/step") from exc
            # Explicit zero and every integer W must be expressible in first version.
            if (attrs.get("unit_of_measurement") != "W" or not all(isfinite(x) for x in (low, high, step))
                    or not low <= 0 <= high or step != 1 or low != int(low)
                    or not low <= (-power if b["reverse"] else power) <= high):
                raise HomeAssistantError(f"{b['name']}: number must support signed W, zero and 1 W steps")
            if not self.hass.services.has_service(b["control"].split(".")[0], "set_value"):
                raise HomeAssistantError("Number set_value action unavailable")

    async def write(self, b, power):
        self.validate_adapter(b, power)
        old = self.commanded.get(b["key"], 0)
        if b["adapter"] == "indevolt":
            action = "charge" if power < 0 or (power == 0 and old < 0) else "discharge"
            data = {"device_id": b["device"], "power": abs(int(power)),
                    "target_soc": b["max_soc"] if action == "charge" else b["min_soc"]}
            await asyncio.wait_for(self.hass.services.async_call("indevolt", action, data, blocking=True), 10)
        else:
            await asyncio.wait_for(self.hass.services.async_call(
                b["control"].split(".")[0], "set_value",
                {"entity_id": b["control"], "value": -power if b["reverse"] else power}, blocking=True), 10)
        self.commanded[b["key"]] = power
        self.after_write = datetime.now(timezone.utc)

    async def stop_pending(self):
        for b in self.cfg["batteries"]:
            if b["key"] not in self.pending:
                continue
            try:
                await self.write(b, 0)
                self.pending.discard(b["key"])
            except Exception as exc:
                self.last_error = f"{b['name']}: STOP failed ({type(exc).__name__})"
                _LOGGER.warning("Smart NE could not send zero to %s: %s", b["name"], type(exc).__name__)
        self.status = "stop_failed" if self.pending else "dry_run"

    async def disarm_locked(self, reason="dry_run"):
        if self.armed:
            self.pending.update(b["key"] for b in self.cfg["batteries"] if b["enabled"])
        self.armed = False
        self.memory.active, self.memory.direction = [], 0
        await self.stop_pending()
        if not self.pending:
            self.status = reason
        self.notify()

    async def async_arm(self):
        async with self.lock:
            if self.pending or self.stopped:
                raise HomeAssistantError("Stop pending or integration stopped")
            if self.armed:
                return
            enabled = [b for b in self.cfg["batteries"] if b["enabled"]]
            grid, source, at = self.meter()
            if grid is None or not enabled:
                raise HomeAssistantError("Valid grid measurement and enabled batteries required")
            valid = {b.key for b in self.battery_data() if b.valid()}
            for b in enabled:
                if b["key"] not in valid:
                    raise HomeAssistantError(f"{b['name']}: valid SOC required")
                if max(b["dmin"], b["cmin"]) > self.cfg["settings"]["ramp"]:
                    raise HomeAssistantError(f"{b['name']}: ramp must be at least minimum active power")
                self.validate_adapter(b, 0)
                self.validate_adapter(b, b["dmax"])
                self.validate_adapter(b, -b["cmax"])
            # Arming explicitly takes ownership: first zero every enabled setpoint.
            self.armed = True
            self.last_error = ""
            try:
                for b in enabled:
                    await self.write(b, 0)
            except Exception as exc:
                self.last_error = f"Arming failed: {type(exc).__name__}"
                await self.disarm_locked("fault")
                raise HomeAssistantError(self.last_error) from exc
            self.source = source
            self.last_meter = None
            self.next_run = monotonic() + self.cfg["settings"]["interval"]
            self.status = "waiting"
            self.notify()

    async def async_disarm(self):
        async with self.lock:
            await self.disarm_locked()
            if self.pending:
                raise HomeAssistantError("Zero could not be sent; retries active. Stop manually if needed.")

    async def async_shutdown(self, _event=None):
        async with self.lock:
            await self.disarm_locked()

    async def async_close(self):
        async with self.lock:
            await self.disarm_locked()
            if self.pending:
                return False
            self.stopped = True
            for unsub in self.unsub:
                unsub()
            self.unsub.clear()
            return True

    async def async_tick(self, _now=None):
        if self.lock.locked() or self.stopped or monotonic() < self.next_run:
            return
        async with self.lock:
            self.next_run = monotonic() + self.cfg["settings"]["interval"]
            try:
                await self.cycle()
            except Exception as exc:
                self.last_error = f"Controller fault: {type(exc).__name__}"
                _LOGGER.exception("Smart NE controller fault")
                await self.disarm_locked("fault")
            finally:
                self.notify()

    async def cycle(self):
        if self.pending:
            await self.stop_pending()
            return
        previous_source = self.source
        self.grid, self.source, at = self.meter()
        batteries = self.battery_data()
        enabled = {b["key"] for b in self.cfg["batteries"] if b["enabled"]}
        valid = {b.key for b in batteries if b.valid()}
        data_error = self.record_data_health(enabled, valid)
        if self.grid is None or not enabled or not enabled <= valid:
            self.planned = dict.fromkeys(self.planned, 0)
            self.last_error = data_error or ("No enabled battery" if not enabled else "Invalid measurement")
            if self.armed:
                await self.disarm_locked("fault")
            else:
                self.status = "missing_data"
            return
        s = self.cfg["settings"]
        if self.armed and previous_source and self.source != previous_source:
            # Do not combine readings from potentially offset meters mid-cycle.
            self.last_error = "Meter changed; re-arm after verifying sign and readings"
            await self.disarm_locked("fault")
            return
        if self.armed:
            old_locks = dict(self.memory.locked)
            update_locks(batteries, self.memory)
            if self.memory.locked != old_locks:
                await self.store.async_save({"locked": self.memory.locked})
            limits = {b.key: b for b in batteries}
            # SOC cut-outs must work even when no new meter update has arrived.
            for b in self.cfg["batteries"]:
                power = self.commanded[b["key"]]
                if not power or b["key"] not in limits:
                    continue
                actual = limits[b["key"]]
                if ((power > 0 and self.memory.locked.get(b["key"], True))
                        or (power < 0 and actual.soc >= actual.maximum_soc)):
                    await self.write(b, 0)
                    self.status = "waiting"
                    self.last_meter = None
                    return
        if self.armed and (at <= self.after_write or (self.source, at) == self.last_meter):
            self.status = "waiting"
            return
        # Dry run deliberately does not integrate imaginary feedback.
        baseline = sum(self.commanded.values()) if self.armed else 0
        demand = requested_power(self.grid, baseline, s)
        if not self.armed:  # single-step estimate, not a closed-loop simulation
            demand = self.grid - s["target"] if abs(self.grid-s["target"]) > s["deadband"] else 0
        direction = "discharge" if demand > 0 else "charge"
        memory = self.memory if self.armed else self.sim_memory
        old_locks = dict(memory.locked)
        self.planned = {**dict.fromkeys(self.planned, 0),
                        **allocate(demand, batteries, s, self.cfg["stages"][direction], memory)}
        if self.armed and memory.locked != old_locks:
            await self.store.async_save({"locked": memory.locked})
        if not self.armed:
            self.status = "dry_run"
            return
        self.last_meter = (self.source, at)
        # Reduce/zero old setpoints first, then increase. A direction reversal
        # always has an all-zero cycle via requested_power().
        changes = [b for b in self.cfg["batteries"] if b["enabled"]
                   and self.planned[b["key"]] != self.commanded[b["key"]]]
        changes.sort(key=lambda b: abs(self.planned[b["key"]]) >= abs(self.commanded[b["key"]]))
        for b in changes:
            try:
                await self.write(b, self.planned[b["key"]])
            except Exception as exc:
                self.last_error = f"{b['name']}: command failed ({type(exc).__name__})"
                await self.disarm_locked("fault")
                return
        self.status = "active"
        self.last_error = ""

    async def async_change_setting(self, key, value):
        async with self.lock:
            cfg = deepcopy(self.cfg)
            if key in FIELDS:
                lo, hi, _, _ = FIELDS[key]
                if not isfinite(value) or not lo <= value <= hi:
                    raise HomeAssistantError("Setting out of range")
            elif key not in ("charge_enabled", "discharge_enabled"):
                raise HomeAssistantError("Unknown setting")
            cfg["settings"][key] = value
            if self.armed and key == "ramp" and any(
                    b["enabled"] and max(b["dmin"], b["cmin"]) > value for b in cfg["batteries"]):
                raise HomeAssistantError("Ramp must be at least minimum active power")
            if cfg["settings"]["meter_timeout"] < cfg["settings"]["interval"]:
                raise HomeAssistantError("Meter timeout must be at least the control interval")
            # Lowering a live limit or turning a direction off must not leave the
            # old command in place while waiting for the next meter report.
            total = sum(self.commanded.values())
            must_stop = ((key == "charge_enabled" and not value and total < 0)
                         or (key == "discharge_enabled" and not value and total > 0)
                         or (key == "charge_limit" and -total > value)
                         or (key == "discharge_limit" and total > value))
            if self.armed and must_stop:
                await self.disarm_locked()
            self.cfg = cfg
            self.hass.config_entries.async_update_entry(self.entry, options=cfg)
            self.notify()
