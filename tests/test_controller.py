"""Pure unit and randomized invariant tests; no HA or real device required."""
import importlib.util
from pathlib import Path
import random
import sys
import unittest

path = Path(__file__).parents[1] / "custom_components" / "smart_ne" / "controller.py"
spec = importlib.util.spec_from_file_location("smart_ne_controller", path)
c = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = c
spec.loader.exec_module(c)


def battery(key, soc, capacity=5600, dmin=0, dmax=800, cmin=0, cmax=800):
    return c.Battery(key, soc, capacity, 10, 5, 95, dmin, dmax, cmin, cmax)


class ControlTest(unittest.TestCase):
    def setUp(self):
        self.s = dict(c.DEFAULTS, charge_enabled=True, charge_limit=3000, discharge_limit=3000)
        self.st = c.default_stages(3)
        self.m = c.Memory()

    def allocate(self, demand, *b):
        return c.allocate(demand, list(b), self.s, self.st, self.m)

    def test_equal_soc_rotation(self):
        self.assertEqual(self.allocate(400, battery("a",80), battery("b",80)), {"a":400,"b":0})
        self.assertEqual(self.allocate(400, battery("a",76), battery("b",80)), {"a":400,"b":0})
        self.assertEqual(self.allocate(400, battery("a",75), battery("b",80)), {"a":0,"b":400})
        self.assertEqual(self.allocate(400, battery("a",75), battery("b",70)), {"a":400,"b":0})

    def test_initial_higher_soc(self):
        self.assertEqual(self.allocate(400, battery("a",50),battery("b",51)), {"a":0,"b":400})

    def test_hysteresis_threshold(self):
        b = [battery("a",80),battery("b",70)]
        self.assertEqual(sum(v>0 for v in self.allocate(699,*b).values()),1)
        self.assertEqual(sum(v>0 for v in self.allocate(700,*b).values()),2)
        self.assertEqual(sum(v>0 for v in self.allocate(600,*b).values()),2)
        self.assertEqual(sum(v>0 for v in self.allocate(500,*b).values()),1)

    def test_three_devices(self):
        b = [battery("a",80),battery("b",70),battery("c",60)]
        self.assertEqual(sum(v>0 for v in self.allocate(1400,*b).values()),3)
        self.assertEqual(sum(v>0 for v in self.allocate(1000,*b).values()),2)

    def test_soc_weighting(self):
        p = self.allocate(1000,battery("a",80),battery("b",60))
        self.assertGreater(p["a"],p["b"])
        self.assertEqual(sum(p.values()),1000)

    def test_capacity_normalized_rate(self):
        p = self.allocate(1000,battery("a",80,4000),battery("b",80,6000))
        self.assertAlmostEqual(p["a"]/4000,p["b"]/6000,places=3)

    def test_lock_and_release(self):
        for soc in (10,11,14,14.9):
            self.assertEqual(self.allocate(300,battery("a",soc))["a"],0)
        self.assertEqual(self.allocate(300,battery("a",15))["a"],300)
        self.assertEqual(self.allocate(300,battery("a",13))["a"],300)
        self.assertEqual(self.allocate(300,battery("a",10))["a"],0)

    def test_restart_inside_band(self):
        self.assertEqual(self.allocate(300,battery("a",13))["a"],0)
        self.m.locked["a"] = False
        self.assertEqual(self.allocate(300,battery("a",13))["a"],300)

    def test_charge_priority_and_max_soc(self):
        self.assertEqual(self.allocate(-300,battery("a",50),battery("b",40)),{"a":0,"b":-300})
        self.assertEqual(self.allocate(-300,battery("a",95),battery("b",97)),{"a":0,"b":0})
        p = self.allocate(-1000,battery("a",60),battery("b",40))
        self.assertLess(p["b"],p["a"])

    def test_minimum_and_cap(self):
        self.assertEqual(self.allocate(49,battery("a",80,dmin=50))["a"],0)
        self.assertEqual(self.allocate(1000,battery("a",80,dmax=300))["a"],300)
        p = self.allocate(700,battery("a",80,dmax=300),battery("b",80,dmax=800))
        self.assertEqual(p,{"a":300,"b":400})

    def test_total_limits(self):
        self.s["discharge_limit"] = 350
        self.assertEqual(sum(self.allocate(2000,battery("a",80),battery("b",80)).values()),350)
        self.s["charge_enabled"] = False
        self.assertEqual(self.allocate(-1000,battery("a",30))["a"],0)

    def test_feedback(self):
        self.assertEqual(c.requested_power(5,300,self.s),300)
        self.assertEqual(c.requested_power(1000,0,self.s),250)
        self.assertEqual(c.requested_power(-500,100,self.s),0)
        self.assertLess(c.requested_power(-500,0,self.s),0)
        self.assertEqual(c.requested_power(float("nan"),500,self.s),0)

    def test_invalid_stages(self):
        self.assertTrue(c.validate_stages(self.st))
        self.assertFalse(c.validate_stages([{"on":100,"off":100}]))
        self.assertFalse(c.validate_stages([{"on":500,"off":300},{"on":700,"off":299}]))

    def test_random_invariants(self):
        rng = random.Random(13)
        for _ in range(2000):
            b = [battery(str(i),rng.random()*100,rng.randint(1000,8000),
                         rng.randint(0,100),rng.randint(150,900),
                         rng.randint(0,100),rng.randint(150,900)) for i in range(4)]
            demand = rng.randint(-3500,3500)
            p = c.allocate(demand,b,self.s,c.default_stages(4),self.m)
            self.assertLessEqual(sum(map(abs,p.values())),min(abs(demand),3000))
            for x in b:
                v = p[x.key]
                if v > 0:
                    self.assertGreater(demand,0)
                    self.assertGreater(x.soc,x.minimum_soc)
                    self.assertFalse(self.m.locked[x.key])
                    self.assertTrue(x.discharge_min <= v <= x.discharge_max)
                if v < 0:
                    self.assertLess(demand,0)
                    self.assertLess(x.soc,x.maximum_soc)
                    self.assertTrue(x.charge_min <= -v <= x.charge_max)


if __name__ == "__main__":
    unittest.main()
