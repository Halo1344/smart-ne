"""Live measurement, demand, command and status entities."""
from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from .const import DOMAIN
from .entity import SmartEntity

STATUSES = ["dry_run", "active", "waiting", "fault", "stop_failed", "missing_data"]
READING_STATUSES = ["ok", "not_configured", "missing", "unknown", "unavailable",
                   "stale", "invalid_value", "invalid_unit", "invalid_timestamp",
                   "future_timestamp", "invalid_config"]


async def async_setup_entry(hass, config_entry, async_add_entities):
    rt = hass.data[DOMAIN][config_entry.entry_id]
    entities = [SmartSensor(rt, key) for key in ("grid_power", "planned_power", "commanded_power",
        "status", "source", "error", "active_devices", "meter_age", "meter_health",
        "backup_age", "backup_health", "last_data_fault", "data_fault_count")]
    for b in rt.cfg["batteries"]:
        entities.extend(SmartSensor(rt, key, b) for key in ("soc", "planned_power",
                        "commanded_power", "discharge_lock", "soc_age", "soc_health"))
    async_add_entities(entities)


class SmartSensor(SmartEntity, SensorEntity):
    def __init__(self, runtime, key, battery=None):
        super().__init__(runtime, key, battery)
        if key in ("grid_power", "planned_power", "commanded_power"):
            self._attr_device_class = SensorDeviceClass.POWER
            self._attr_native_unit_of_measurement = "W"
            self._attr_state_class = SensorStateClass.MEASUREMENT
        elif key == "soc":
            self._attr_device_class = SensorDeviceClass.BATTERY
            self._attr_native_unit_of_measurement = "%"
            self._attr_state_class = SensorStateClass.MEASUREMENT
        elif key == "status":
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = STATUSES
        elif key == "discharge_lock":
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = ["locked", "unlocked"]
        elif key in ("meter_age", "backup_age", "soc_age"):
            self._attr_native_unit_of_measurement = "s"
            self._attr_icon = "mdi:timer-outline"
        elif key in ("meter_health", "backup_health", "soc_health"):
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = READING_STATUSES
        elif key in ("last_data_fault", "data_fault_count"):
            self._attr_icon = "mdi:alert-circle-outline"

    def reading(self):
        if self.key in ("meter_age", "meter_health"):
            return self.runtime.meter_readings.get("meter")
        if self.key in ("backup_age", "backup_health"):
            return self.runtime.meter_readings.get("backup")
        if self.key in ("soc_age", "soc_health"):
            return self.runtime.soc_readings.get(self.battery["key"])
        return None

    @property
    def native_value(self):
        r = self.runtime
        k = self.battery["key"] if self.battery else None
        if self.key == "grid_power":
            return round(r.grid, 1) if r.grid is not None else None
        if self.key in ("planned_power", "commanded_power"):
            values = r.planned if self.key == "planned_power" else r.commanded
            return values.get(k, 0) if k else sum(values.values())
        if self.key == "soc":
            return r.socs.get(k)
        if self.key == "discharge_lock":
            mem = r.memory if r.armed else r.sim_memory
            return "locked" if mem.locked.get(k, True) else "unlocked"
        if self.key == "status":
            return r.status
        if self.key == "source":
            return r.source
        if self.key == "error":
            return r.last_error[:250] or "-"
        if self.key in ("meter_age", "backup_age", "soc_age"):
            reading = self.reading()
            return round(reading.age, 1) if reading and reading.age is not None else None
        if self.key in ("meter_health", "backup_health", "soc_health"):
            reading = self.reading()
            return reading.status if reading else None
        if self.key == "last_data_fault":
            return r.last_data_fault[:250] or "-"
        if self.key == "data_fault_count":
            return r.data_fault_count
        if self.key == "active_devices":
            return sum(p != 0 for p in (r.commanded if r.armed else r.planned).values())
        return None

    @property
    def extra_state_attributes(self):
        if self.key == "status":
            return {"armed": self.runtime.armed,
                    "stop_pending": len(self.runtime.pending),
                    "dry_run": not self.runtime.armed}
        if self.key == "commanded_power":
            return {"hardware_confirmed": False, "positive": "discharge"}
        if self.key == "last_data_fault":
            return {"last_fault_at": self.runtime.last_data_fault_at,
                    "full_message": self.runtime.last_data_fault or None}
        reading = self.reading()
        if reading:
            return reading.diagnostic()
        return None
