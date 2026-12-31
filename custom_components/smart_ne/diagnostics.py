"""Privacy-conscious diagnostics: no meter IDs, device IDs or names."""
from .const import DOMAIN


async def async_get_config_entry_diagnostics(hass, entry):
    rt = hass.data[DOMAIN][entry.entry_id]
    return {"status": rt.status, "armed": rt.armed, "grid_w": rt.grid,
            "settings": rt.cfg["settings"], "stages": rt.cfg["stages"],
            "data_health": {
                "grid": {key: reading.diagnostic() for key, reading in rt.meter_readings.items()},
                "last_fault": rt.last_data_fault or None,
                "last_fault_at": rt.last_data_fault_at,
                "fault_events_since_load": rt.data_fault_count,
                "events": list(rt.data_events),
            },
            "batteries": [{"adapter": b["adapter"], "capacity_wh": b["capacity"],
                           "soc": rt.socs.get(b["key"]), "planned_w": rt.planned.get(b["key"]),
                           "soc_reading": rt.soc_readings[b["key"]].diagnostic()
                              if b["key"] in rt.soc_readings else None,
                           "last_sent_w": rt.commanded.get(b["key"]),
                           "min_soc": b["min_soc"], "release": b["release"],
                           "max_soc": b["max_soc"], "discharge_max_w": b["dmax"],
                           "charge_max_w": b["cmax"], "stop_pending": b["key"] in rt.pending}
                          for b in rt.cfg["batteries"]]}
