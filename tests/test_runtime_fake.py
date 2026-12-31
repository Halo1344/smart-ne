"""Adapter orchestration smoke tests using minimal local fakes, NOT Home Assistant."""
import importlib
import json
import sys
import types
from pathlib import Path
from datetime import datetime, timezone, timedelta
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

root = Path(__file__).parents[1] / "custom_components" / "smart_ne"
def mod(name, **kwargs):
    m = types.ModuleType(name)
    m.__dict__.update(kwargs)
    return m

class Store:
    def __init__(self, *args): self.data = {}
    async def async_load(self): return self.data
    async def async_save(self, data): self.data = data

class Failure(Exception): pass
class FakeSensorEntity: pass
class FakeSmartEntity:
    def __init__(self,runtime,key,battery=None):
        self.runtime, self.key, self.battery = runtime, key, battery

package = mod("smart_ne_fake", __path__=[str(root)])
fakes = {
    "smart_ne_fake": package,
    "homeassistant": mod("homeassistant", __path__=[]),
    "homeassistant.const": mod("homeassistant.const", EVENT_HOMEASSISTANT_STOP="stop"),
    "homeassistant.core": mod("homeassistant.core", callback=lambda f:f),
    "homeassistant.exceptions": mod("homeassistant.exceptions", HomeAssistantError=Failure),
    "homeassistant.helpers": mod("homeassistant.helpers", __path__=[]),
    "homeassistant.helpers.device_registry": mod("homeassistant.helpers.device_registry"),
    "homeassistant.helpers.entity_registry": mod("homeassistant.helpers.entity_registry"),
    "homeassistant.helpers.dispatcher": mod("homeassistant.helpers.dispatcher", async_dispatcher_send=lambda *a:None),
    "homeassistant.helpers.event": mod("homeassistant.helpers.event", async_track_time_interval=lambda *a:lambda:None),
    "homeassistant.helpers.storage": mod("homeassistant.helpers.storage", Store=Store),
    "homeassistant.components": mod("homeassistant.components", __path__=[]),
    "homeassistant.components.sensor": mod("homeassistant.components.sensor",
        SensorEntity=FakeSensorEntity,
        SensorDeviceClass=types.SimpleNamespace(POWER="power", BATTERY="battery", ENUM="enum"),
        SensorStateClass=types.SimpleNamespace(MEASUREMENT="measurement")),
    "smart_ne_fake.entity": mod("smart_ne_fake.entity", SmartEntity=FakeSmartEntity),
}
with patch.dict(sys.modules, fakes):
    rtmod = importlib.import_module("smart_ne_fake.runtime")
    diagmod = importlib.import_module("smart_ne_fake.diagnostics")
    sensormod = importlib.import_module("smart_ne_fake.sensor")

class State:
    def __init__(self, value, unit="W", age=0, **extra):
        self.state = str(value)
        self.attributes = {"unit_of_measurement":unit, **extra}
        self.last_updated = self.last_reported = datetime.now(timezone.utc)-timedelta(seconds=age)
class Services:
    def __init__(self):
        self.calls = []
        self.fail = False
    def has_service(self,*args): return True
    async def async_call(self,domain,action,data,blocking):
        self.calls.append((domain,action,data.copy()))
        if self.fail: raise Failure("failed")
class Hass:
    def __init__(self):
        self.states = {"sensor.grid":State(400), "sensor.soc":State(80,"%"),
                       "number.control":State(0, min=-800,max=800,step=1)}
        self.services = Services()

class RuntimeTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.hass = Hass()
        entry = types.SimpleNamespace(entry_id="test",options={},data={
          "name":"Test","meter":"sensor.grid","meter_reverse":False,
          "settings":{},"stages":{"charge":[],"discharge":[]},
          "batteries":[{"key":"a","name":"A","adapter":"signed_number","control":"number.control",
            "reverse":False,"soc":"sensor.soc","capacity":5600,"min_soc":10,"release":5,"max_soc":100,
            "dmin":0,"dmax":800,"cmin":0,"cmax":800,"enabled":True,"charge_enabled":True,"discharge_enabled":True}]
        })
        self.rt = rtmod.Runtime(self.hass,entry)

    async def test_dry_run_never_writes(self):
        await self.rt.cycle()
        self.assertEqual(self.hass.services.calls,[])
        self.assertGreater(self.rt.planned["a"],0)
        await self.rt.async_disarm()
        self.assertEqual(self.hass.services.calls,[])

    async def test_arm_and_fresh_sample(self):
        await self.rt.async_arm()
        self.assertEqual(self.hass.services.calls[-1][2]["value"],0)
        await self.rt.cycle()
        self.assertEqual(len(self.hass.services.calls),1)
        self.hass.states["sensor.grid"] = State(400)
        await self.rt.cycle()
        self.assertGreater(self.hass.services.calls[-1][2]["value"],0)
        await self.rt.cycle()
        self.assertEqual(len(self.hass.services.calls),2)
        await self.rt.async_disarm()
        self.assertEqual(self.hass.services.calls[-1][2]["value"],0)
        self.assertFalse(self.rt.armed)

    async def test_stale_grid_disarms(self):
        await self.rt.async_arm()
        self.hass.states["sensor.grid"] = State(400,age=100)
        await self.rt.cycle()
        self.assertFalse(self.rt.armed)
        self.assertEqual(self.hass.services.calls[-1][2]["value"],0)
        self.assertIn("Grid primary: stale", self.rt.last_error)
        self.assertEqual(self.rt.meter_readings["meter"].status, "stale")
        self.assertGreaterEqual(self.rt.meter_readings["meter"].age, 100)

    async def test_stale_soc_disarms_and_recovery_does_not_arm(self):
        await self.rt.async_arm()
        self.hass.states["sensor.grid"] = State(400)
        await self.rt.cycle()
        self.assertGreater(self.rt.commanded["a"],0)
        self.hass.states["sensor.soc"] = State(80,"%",age=121)
        self.hass.states["sensor.grid"] = State(400)
        await self.rt.cycle()
        self.assertFalse(self.rt.armed)
        self.assertEqual(self.rt.commanded["a"],0)
        self.assertIn("Battery 1 SOC: stale",self.rt.last_error)
        original_fault = self.rt.last_data_fault
        self.assertEqual(self.rt.data_fault_count,1)
        self.hass.states["sensor.soc"] = State(80,"%")
        self.hass.states["sensor.grid"] = State(400)
        calls = len(self.hass.services.calls)
        await self.rt.cycle()
        self.assertEqual(self.rt.status,"dry_run")
        self.assertFalse(self.rt.armed)
        self.assertEqual(len(self.hass.services.calls),calls)
        self.assertEqual(self.rt.last_data_fault,original_fault)
        self.assertEqual(self.rt.data_events[-1]["event"],"recovered")

    async def test_dry_run_fault_transitions_and_diagnostics(self):
        self.hass.states["sensor.grid"] = State("unavailable")
        self.hass.states["sensor.soc"] = State(80,"%",age=130)
        with self.assertLogs(rtmod._LOGGER.name, level="WARNING") as logs:
            await self.rt.cycle()
            await self.rt.cycle()
        self.assertEqual(len(logs.output),1)
        self.assertEqual(self.rt.data_fault_count,1)
        self.assertEqual(self.rt.status,"missing_data")
        self.assertEqual(self.hass.services.calls,[])
        self.assertIn("Grid primary: unavailable",self.rt.last_error)
        self.assertIn("Battery 1 SOC: stale",self.rt.last_error)
        self.hass.data = {"smart_ne":{"test":self.rt}}
        data = await diagmod.async_get_config_entry_diagnostics(self.hass,self.rt.entry)
        self.assertEqual(data["data_health"]["grid"]["meter"]["status"],"unavailable")
        self.assertEqual(data["batteries"][0]["soc_reading"]["status"],"stale")
        self.assertTrue(data["data_health"]["events"][0]["blocks_control"])
        self.assertNotIn("sensor.grid",str(data))
        self.assertNotIn("sensor.soc",str(data))

    async def test_healthy_backup_does_not_cause_missing_data_in_dry_run(self):
        self.rt.cfg["backup"] = "sensor.backup"
        self.hass.states["sensor.backup"] = State(250)
        self.hass.states["sensor.grid"] = State(400,age=100)
        await self.rt.cycle()
        self.assertEqual(self.rt.grid,250)
        self.assertEqual(self.rt.source,"sensor.backup")
        self.assertEqual(self.rt.status,"dry_run")
        self.assertFalse(self.rt.data_events[-1]["blocks_control"])
        self.assertEqual(self.hass.services.calls,[])

    async def test_meter_switch_still_disarms(self):
        self.rt.cfg["backup"] = "sensor.backup"
        self.hass.states["sensor.backup"] = State(250)
        await self.rt.async_arm()
        self.hass.states["sensor.grid"] = State(400,age=100)
        self.hass.states["sensor.backup"] = State(250)
        await self.rt.cycle()
        self.assertFalse(self.rt.armed)
        self.assertIn("Meter changed",self.rt.last_error)
        self.assertEqual(self.hass.services.calls[-1][2]["value"],0)

    async def test_disabled_soc_and_optional_backup_dont_block(self):
        self.rt.cfg["batteries"].append({**self.rt.cfg["batteries"][0],
            "key":"disabled","soc":"sensor.missing_soc","enabled":False})
        self.rt.cfg["backup"] = "sensor.missing_backup"
        await self.rt.cycle()
        self.assertEqual(self.rt.soc_readings["disabled"].status,"missing")
        self.assertEqual(self.rt.meter_readings["backup"].status,"missing")
        self.assertEqual(self.rt.status,"dry_run")
        self.assertFalse(self.rt.data_events[-1]["blocks_control"])
        self.assertNotIn("Battery 2",self.rt.last_data_fault)

    async def test_measurement_reason_and_report_timestamp(self):
        for value, unit, age, kind, expected in (
            ("unknown","W",0,"power","unknown"),
            ("NaN","W",0,"power","invalid_value"),
            (100,"Wh",0,"power","invalid_unit"),
            (101,"%",0,"soc","invalid_value"),
            (100,"W",-20,"power","future_timestamp"),
            (100,"W",31,"power","stale"),
        ):
            self.hass.states["sensor.grid"] = State(value,unit,age)
            report = rtmod.inspect_number(self.hass,"sensor.grid",30,kind)
            self.assertEqual(report.status,expected)
            self.assertIsNone(report.value)
        state = State(0.25,"kW")
        state.last_updated -= timedelta(minutes=10)
        self.hass.states["sensor.grid"] = state
        report = rtmod.inspect_number(self.hass,"sensor.grid",30,"power")
        self.assertEqual(report.status,"ok")
        self.assertEqual(report.value,250)
        self.assertLess(report.age,1)
        self.assertEqual(rtmod.inspect_number(self.hass,None,30,"power").status,"not_configured")
        self.assertEqual(rtmod.inspect_number(self.hass,"sensor.missing",30,"power").status,"missing")

    async def test_diagnostic_entities_and_translations(self):
        self.hass.data = {"smart_ne":{"test":self.rt}}
        entities = []
        await sensormod.async_setup_entry(self.hass,self.rt.entry,entities.extend)
        self.assertEqual(len(entities),19)
        by_key = {e.key:e for e in entities if e.key not in ("planned_power","commanded_power")}
        self.hass.states["sensor.soc"] = State(80,"%",age=150)
        await self.rt.cycle()
        self.assertEqual(by_key["soc_health"].native_value,"stale")
        self.assertGreaterEqual(by_key["soc_age"].native_value,150)
        self.assertEqual(by_key["soc_age"].extra_state_attributes["limit_s"],120)
        self.assertEqual(by_key["meter_health"].native_value,"ok")
        self.assertEqual(by_key["backup_health"].native_value,"not_configured")
        self.assertIn("Battery 1 SOC",by_key["last_data_fault"].native_value)
        self.assertEqual(by_key["data_fault_count"].native_value,1)
        for filename in ("strings.json","translations/de.json","translations/en.json"):
            translations = json.loads((root/filename).read_text())["entity"]["sensor"]
            for entity in entities:
                self.assertIn(entity.key, translations)
            for key in ("meter_health","backup_health","soc_health"):
                self.assertEqual(set(translations[key]["state"]),set(sensormod.READING_STATUSES))

    async def test_soc_safety_even_without_new_grid(self):
        await self.rt.async_arm()
        self.hass.states["sensor.grid"] = State(400)
        await self.rt.cycle()
        self.assertGreater(self.rt.commanded["a"],0)
        self.hass.states["sensor.soc"] = State(10,"%")
        await self.rt.cycle()
        self.assertEqual(self.rt.commanded["a"],0)
        self.assertTrue(self.rt.memory.locked["a"])

    async def test_stop_retry(self):
        await self.rt.async_arm()
        self.hass.services.fail = True
        with self.assertRaises(Failure):
            await self.rt.async_disarm()
        self.assertEqual(self.rt.pending,{"a"})
        self.assertEqual(self.rt.status,"stop_failed")
        self.hass.services.fail = False
        await self.rt.cycle()
        self.assertEqual(self.rt.pending,set())
        self.assertEqual(self.hass.services.calls[-1][2]["value"],0)

    async def test_indevolt_action_shape(self):
        b = self.rt.cfg["batteries"][0]
        b.update(adapter="indevolt", device="device-test")
        with patch.object(rtmod, "indevolt_device_ok", return_value=True):
            await self.rt.write(b,400)
            self.assertEqual(self.hass.services.calls[-1],("indevolt","discharge",
                {"device_id":"device-test","power":400,"target_soc":10}))
            await self.rt.write(b,-300)
            self.assertEqual(self.hass.services.calls[-1],("indevolt","charge",
                {"device_id":"device-test","power":300,"target_soc":100}))
            await self.rt.write(b,0)
            self.assertEqual(self.hass.services.calls[-1][2]["power"],0)
            with self.assertRaises(Failure):
                await self.rt.write(b,3000)
