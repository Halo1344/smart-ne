"""Persistent, live control parameters."""
from homeassistant.components.number import NumberEntity, NumberMode
from .const import DOMAIN
from .controller import FIELDS
from .entity import SmartEntity


async def async_setup_entry(hass, config_entry, async_add_entities):
    runtime = hass.data[DOMAIN][config_entry.entry_id]
    async_add_entities(SmartNumber(runtime, key) for key in FIELDS)


class SmartNumber(SmartEntity, NumberEntity):
    _attr_mode = NumberMode.BOX

    def __init__(self, runtime, key):
        super().__init__(runtime, key)
        lo, hi, step, unit = FIELDS[key]
        self._attr_native_min_value = lo
        self._attr_native_max_value = hi
        self._attr_native_step = step
        self._attr_native_unit_of_measurement = unit

    @property
    def native_value(self):
        return self.runtime.cfg["settings"][self.key]

    async def async_set_native_value(self, value):
        await self.runtime.async_change_setting(self.key, float(value) if self.key == "gain" else int(value))
