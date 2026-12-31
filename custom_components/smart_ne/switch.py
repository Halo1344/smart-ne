"""Explicit hardware control and independent charge/discharge requests."""
from homeassistant.components.switch import SwitchEntity
from .const import DOMAIN
from .entity import SmartEntity


async def async_setup_entry(hass, config_entry, async_add_entities):
    runtime = hass.data[DOMAIN][config_entry.entry_id]
    async_add_entities(SmartSwitch(runtime, key) for key in
                       ("armed", "charge_enabled", "discharge_enabled"))


class SmartSwitch(SmartEntity, SwitchEntity):
    @property
    def is_on(self):
        return self.runtime.armed if self.key == "armed" else self.runtime.cfg["settings"][self.key]

    async def async_turn_on(self, **kwargs):
        if self.key == "armed":
            await self.runtime.async_arm()
        else:
            await self.runtime.async_change_setting(self.key, True)

    async def async_turn_off(self, **kwargs):
        if self.key == "armed":
            await self.runtime.async_disarm()
        else:
            await self.runtime.async_change_setting(self.key, False)
