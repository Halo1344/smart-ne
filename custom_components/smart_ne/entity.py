"""Shared HA entity bindings."""
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from .const import DOMAIN, VERSION


class SmartEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, runtime, key, battery=None):
        self.runtime = runtime
        self.key = key
        self.battery = battery
        suffix = f"{battery['key']}_{key}" if battery else key
        self._attr_unique_id = f"{runtime.entry.entry_id}_{suffix}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{runtime.entry.entry_id}_{battery['key']}" if battery
                          else runtime.entry.entry_id)},
            name=battery["name"] + " (Smart NE)" if battery else runtime.cfg["name"],
            manufacturer="Smart NE", model="Regelkanal" if battery else "Multi Battery Control",
            sw_version=VERSION,
            **({"via_device": (DOMAIN, runtime.entry.entry_id)} if battery else {}),
        )

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(
            self.hass, self.runtime.signal, self.async_write_ha_state))
