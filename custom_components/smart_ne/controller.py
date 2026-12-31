"""Pure, deterministic Smart NE allocation and control, independent of HA."""
from dataclasses import dataclass, field
from math import isfinite

ACTION_LIMIT = 2400

DEFAULTS = {
    "target": 5, "deadband": 10, "interval": 5, "meter_timeout": 20,
    "soc_timeout": 120, "gain": 0.6, "ramp": 250,
    "discharge_limit": 800, "charge_limit": 800,
    "discharge_enabled": True, "charge_enabled": False,
    "rotation": 5, "weight": 100,
}
# Bounds for UI and persistence. 0 W is a separate idle state.
FIELDS = {
    "target": (-30, 30, 1, "W"),
    "deadband": (0, 100, 1, "W"),
    "interval": (1, 60, 1, "s"),
    "meter_timeout": (5, 300, 1, "s"),
    "soc_timeout": (10, 600, 1, "s"),
    "gain": (0.1, 1, 0.1, None),
    "ramp": (1, 10000, 1, "W"),
    "discharge_limit": (0, 50000, 1, "W"),
    "charge_limit": (0, 50000, 1, "W"),
    "rotation": (1, 30, 1, "%"),
    "weight": (0, 100, 1, "%"),
}

@dataclass(frozen=True)
class Battery:
    key: str
    soc: float
    capacity: float
    minimum_soc: int
    release: int
    maximum_soc: int
    discharge_min: int
    discharge_max: int
    charge_min: int
    charge_max: int
    discharge_enabled: bool = True
    charge_enabled: bool = True

    def limits(self, direction):
        if direction == 1:
            return self.discharge_min, self.discharge_max
        return self.charge_min, self.charge_max

    def valid(self):
        return (all(isfinite(v) for v in (self.soc, self.capacity, self.minimum_soc,
                self.release, self.maximum_soc, self.discharge_min,
                self.discharge_max, self.charge_min, self.charge_max))
                and 0 <= self.soc <= 100 and self.capacity > 0
                and 0 <= self.minimum_soc < self.maximum_soc <= 100
                and 0 <= self.release <= self.maximum_soc-self.minimum_soc
                and 0 <= self.discharge_min <= self.discharge_max
                and 0 <= self.charge_min <= self.charge_max)

@dataclass
class Memory:
    locked: dict = field(default_factory=dict)
    active: list = field(default_factory=list)
    direction: int = 0


def default_stages(count):
    return [{"on": 700 * i, "off": 500 * i} for i in range(1, count)]


def validate_stages(stages):
    last_on = last_off = -1
    for stage in stages:
        on, off = stage["on"], stage["off"]
        if not (0 <= off < on <= 50000 and on > last_on and off > last_off):
            return False
        last_on, last_off = on, off
    return True


def update_locks(batteries, mem):
    for b in batteries:
        if not b.valid():
            mem.locked[b.key] = True
        elif b.soc <= b.minimum_soc:
            mem.locked[b.key] = True
        elif b.soc >= b.minimum_soc + b.release:
            mem.locked[b.key] = False
        else:
            mem.locked.setdefault(b.key, True)  # safe on first start inside band


def allocate(demand, batteries, settings, stages, mem):
    """Signed integer output. Never exceeds demand magnitude or device limits."""
    result = {b.key: 0 for b in batteries}
    update_locks(batteries, mem)
    if not isfinite(demand):
        demand = 0
    direction = (demand > 0) - (demand < 0)
    if not direction or not settings["discharge_enabled" if direction > 0 else "charge_enabled"]:
        mem.active, mem.direction = [], 0
        return result
    power = int(min(abs(demand), settings["discharge_limit" if direction > 0 else "charge_limit"]))
    eligible = [b for b in batteries if b.valid() and b.limits(direction)[1] > 0
                and b.limits(direction)[0] <= power
                and ((b.discharge_enabled and not mem.locked[b.key]) if direction > 0
                     else (b.charge_enabled and b.soc < b.maximum_soc))]
    if not eligible or power <= 0:
        mem.active, mem.direction = [], 0
        return result
    # Stable leader(s): switch only when alternative is ahead by the SOC hysteresis.
    score = lambda b: direction * b.soc
    ranked = sorted(eligible, key=lambda b: (-score(b), b.key))
    by_key = {b.key: b for b in ranked}
    selected = [by_key[k] for k in mem.active if k in by_key] if mem.direction == direction else []
    count = max(1, min(len(selected), len(eligible)))
    while count < len(eligible) and count <= len(stages) and power >= stages[count-1]["on"]:
        count += 1
    while count > 1 and (count-2 >= len(stages) or power <= stages[count-2]["off"]):
        count -= 1
    selected = sorted(selected, key=score, reverse=True)[:count]
    for b in ranked:
        if len(selected) >= count:
            break
        if b not in selected:
            selected.append(b)
    while selected:
        other = next((b for b in ranked if b not in selected), None)
        worst = min(selected, key=score)
        if other is None or score(other) - score(worst) < settings["rotation"]:
            break
        selected[selected.index(worst)] = other
    # Minimum operating powers may make an additional unit infeasible.
    selected.sort(key=lambda b: (b.key not in mem.active, -score(b), b.key))
    while len(selected) > 1 and sum(b.limits(direction)[0] for b in selected) > power:
        selected.pop()
    assigned = {b.key: float(b.limits(direction)[0]) for b in selected}
    left = min(power, sum(b.limits(direction)[1] for b in selected)) - sum(assigned.values())
    margin = {b.key: max(0.01, b.soc-b.minimum_soc if direction > 0 else b.maximum_soc-b.soc)
              for b in selected}
    peak = max(margin.values())
    strength = settings["weight"] / 100
    weights = {b.key: b.capacity * ((1-strength) + strength * margin[b.key]/peak) for b in selected}
    # Capped weighted water filling: redistribute after a device hits its ceiling.
    while left > 1e-7:
        open_units = [b for b in selected if assigned[b.key] < b.limits(direction)[1]-1e-7]
        if not open_units:
            break
        total = sum(weights[b.key] for b in open_units)
        increment = 0.0
        for b in open_units:
            amount = min(left*weights[b.key]/total, b.limits(direction)[1]-assigned[b.key])
            assigned[b.key] += amount
            increment += amount
        if increment < 1e-7:
            break
        left -= increment
    for b in selected:
        result[b.key] = direction * int(assigned[b.key]+1e-8)
    # Distribute rounding remainder, without exceeding maxima.
    remainder = min(power, sum(b.limits(direction)[1] for b in selected)) - sum(map(abs, result.values()))
    for b in sorted(selected, key=lambda b: assigned[b.key]-abs(result[b.key]), reverse=True):
        if remainder <= 0:
            break
        if abs(result[b.key]) < b.limits(direction)[1]:
            result[b.key] += direction
            remainder -= 1
    mem.active = [b.key for b in selected if result[b.key]]
    mem.direction = direction
    return result


def requested_power(grid, previous, settings):
    """Feedback on grid error; signed + discharge, - charge.

    The caller must wait for a fresh meter report after each actual write.
    """
    if not isfinite(grid) or not isfinite(previous):
        return 0
    error = grid - settings["target"]
    if abs(error) <= settings["deadband"]:
        desired = previous
    else:
        step = max(-settings["ramp"], min(settings["ramp"], error*settings["gain"]))
        desired = previous + step
    if previous * desired < 0:
        return 0  # one neutral cycle before reversing direction
    lo = -settings["charge_limit"] if settings["charge_enabled"] else 0
    hi = settings["discharge_limit"] if settings["discharge_enabled"] else 0
    return max(lo, min(hi, desired))
