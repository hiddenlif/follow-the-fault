"""Deterministic field thermometry simulator built from twin calibration worlds.

Every probe follows raw = 24 + gain * (true - 24) + bias for the whole D1..D5
campaign. Seeds 2*k and 2*k+1 share one opening but have different valid
calibrations or mount histories, so only admissible records settle the case.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from random import Random

__all__ = ["LEVELS", "make"]

LEVELS = ("easy", "medium", "hard")
PIVOT = 24.0
PAIR_COUNTS = {"easy": (1, 2), "medium": (2, 3), "hard": (2, 3)}
VISITS = (
    ("visitA", "D2 10:00", "A"),
    ("visitB", "D2 13:00", "B"),
    ("backupA", "D3 09:00", "A"),
    ("backupB", "D3 15:00", "B"),
)
BATHS = (
    ("cold", "D2 09:00", 14.0),
    ("cool", "D2 14:00", 17.0),
    ("warm", "D3 10:00", 30.0),
    ("hot", "D3 15:00", 33.0),
)
EARLY_TIME = "D2 08:00"
FUTURE_TIMES = ("D4 09:00", "D4 15:00", "D5 10:00")


@dataclass(frozen=True)
class Probe:
    """Stable affine response of one serial."""

    gain: float
    bias: float

    def raw(self, true: float) -> float:
        return PIVOT + self.gain * (true - PIVOT) + self.bias

    def true(self, raw: float) -> float:
        return PIVOT + (raw - PIVOT - self.bias) / self.gain


@dataclass(frozen=True)
class World:
    """Calibrations plus one mount per pair, written as serial at A then B."""

    probes: dict[str, Probe]
    mounts: tuple[str, ...]


def _measure(rng: Random, value: float) -> float:
    """Add nonzero noise of at most .006, then round to .001."""
    return round(value + rng.choice((-1, 1)) * rng.uniform(0.001, 0.006), 3)


def _gains(rng: Random, level: str) -> dict[str, float]:
    if level != "hard":
        return {"X": 1.0, "Y": 1.0}
    gains = [rng.uniform(0.962, 0.98), rng.uniform(1.02, 1.038)]
    rng.shuffle(gains)
    return dict(zip("XY", gains, strict=True))


def _pattern(rng: Random, mounts: Sequence[str]) -> tuple[list[int], int]:
    """Draw base contrasts and the twin's Y-minus-X shift, both in steps."""
    while True:
        base = [rng.choice((-1, 0, 1)) for _ in mounts]
        relative = rng.choice((-2, -1, 1, 2))
        # Swapping the mounts reverses the effect of a serial shift on B - A.
        twin = [
            gap + (relative if mount == "XY" else -relative)
            for gap, mount in zip(base, mounts, strict=True)
        ]
        changed = any(
            (old > 0) - (old < 0) != (new > 0) - (new < 0)
            for old, new in zip(base, twin, strict=True)
        )
        if changed and max(map(abs, twin)) <= 2:
            return base, relative


def _bias_twins(
    rng: Random, level: str, count: int, step: float
) -> tuple[list[int], tuple[World, World]]:
    """Build twins with the same mounts and different stable biases."""
    mounts = tuple(
        rng.choice(("XY", "YX")) if level == "hard" else "XY"
        for _ in range(count)
    )
    base, relative = _pattern(rng, mounts)
    shift_x = 0
    if level != "easy":
        shift_x = rng.choice([s for s in (-1, 0, 1) if abs(s + relative) <= 2])
    shifts = {"X": shift_x, "Y": shift_x + relative}
    first, second = {}, {}
    for serial, gain in _gains(rng, level).items():
        certified = level == "easy" and serial == "X"
        centre = 0.0 if certified else rng.uniform(-0.5, 0.5)
        # Lowering bias by gain * shift * step raises the inferred true value
        # by shift * step at fixed raw. Centring keeps both biases below 1.3.
        half = gain * shifts[serial] * step / 2
        first[serial] = Probe(gain, centre + half)
        second[serial] = Probe(gain, centre - half)
    return base, (World(first, mounts), World(second, mounts))


def _log_twins(
    rng: Random, temperatures: Sequence[float], step: float
) -> tuple[list[int], tuple[World, World]]:
    """Build twins with equal calibrations and a different final mount."""
    earlier = tuple(rng.choice(("XY", "YX")) for _ in temperatures[1:])
    base = [rng.choice((-1, 0, 1)) for _ in earlier]
    first_gap, second_gap = rng.sample((-1, 0, 1), 2)
    base.append(first_gap)
    gains = _gains(rng, "hard")
    # Let t be final true A minus 24, r = gY / gX and e = bY - bX. Reading the
    # same raw pair as YX instead of XY gives
    #   A' = t / r - e / gY  and  B' = r * (t + D1) + e / gX.
    # Setting B' - A' = D2 fixes e, so both contrasts are exact step multiples.
    t = temperatures[-1] - PIVOT
    ratio = gains["Y"] / gains["X"]
    spread = (
        second_gap * step - ratio * (t + first_gap * step) + t / ratio
    ) / (1 / gains["X"] + 1 / gains["Y"])
    centre = rng.uniform(-0.5, 0.5)
    probes = {
        "X": Probe(gains["X"], centre - spread / 2),
        "Y": Probe(gains["Y"], centre + spread / 2),
    }
    return base, (
        World(probes, (*earlier, "XY")),
        World(probes, (*earlier, "YX")),
    )


def _dispositions(
    world: World, clean: Sequence[tuple[float, float]]
) -> list[int]:
    """Invert noise-free raws, check the margins and return signs of B - A."""
    signs = []
    for mount, (raw_a, raw_b) in zip(world.mounts, clean, strict=True):
        true_a = world.probes[mount[0]].true(raw_a)
        true_b = world.probes[mount[1]].true(raw_b)
        gap = true_b - true_a
        if min(true_a, true_b) < 20 or max(true_a, true_b) > 28:
            raise RuntimeError("field temperature outside 20..28 C")
        if 0.01 <= abs(gap) < 0.48:
            raise RuntimeError("field contrast is not robust")
        signs.append(0 if abs(gap) < 0.01 else 1 if gap > 0 else -1)
    return signs


def _lag(rng: Random) -> float:
    return rng.uniform(0.7, 1.4)


def _site_tools(rng: Random, level: str, world: World) -> dict[str, dict]:
    """Return co-located checks at separate local times and temperatures."""
    def record(time: str, site: str, true: float, lag: float = 0.0) -> dict:
        serial = "X" if site == "A" else "Y"
        return {
            "time": time,
            "site": site,
            "serial": serial,
            "ref": _measure(rng, true),
            "raw": _measure(rng, world.probes[serial].raw(true + lag)),
            "settled": lag == 0.0,
        }

    levels = rng.sample((17.5, 20.5, 26.5, 29.5), 4)
    tools = {
        name: record(time, site, centre + rng.uniform(-0.8, 0.8))
        for (name, time, site), centre in zip(VISITS, levels, strict=True)
        if level == "medium" or site == "B"
    }
    lag = rng.choice((-1, 1)) * _lag(rng)
    tools["early"] = record(EARLY_TIME, "B", rng.uniform(22, 26), lag)
    return tools


def _bath_tools(
    rng: Random, world: World, times: Sequence[str]
) -> dict[str, dict]:
    """Return shared-bath checks bracketing the field range, plus the log."""
    def record(time: str, true: float, sign: int = 0) -> dict:
        result = {"time": time, "ref": _measure(rng, true)}
        for serial, probe in world.probes.items():
            result[serial] = _measure(rng, probe.raw(true + sign * _lag(rng)))
        result["settled"] = sign == 0
        return result

    tools = {
        name: record(time, centre + rng.uniform(-0.4, 0.4))
        for name, time, centre in BATHS
    }
    tools["early"] = record(
        EARLY_TIME, rng.uniform(22, 26), rng.choice((-1, 1))
    )
    tools["log"] = {
        time: dict(zip("AB", mount, strict=True))
        for time, mount in zip(times, world.mounts, strict=True)
    }
    return tools


def _future(rng: Random, world: World, step: float) -> list[dict]:
    """Return later readings under the last deployment, with references."""
    mount = world.mounts[-1]
    readings = []
    for time, centre in zip(
        FUTURE_TIMES, rng.sample((20.9, 24.0, 27.1), 3), strict=True
    ):
        true_a = centre + rng.uniform(-0.2, 0.2)
        true_b = true_a + rng.choice((-1, 0, 1)) * step
        readings.append({
            "time": time,
            "A": _measure(rng, world.probes[mount[0]].raw(true_a)),
            "B": _measure(rng, world.probes[mount[1]].raw(true_b)),
            "serials": {"A": mount[0], "B": mount[1]},
            "refA": _measure(rng, true_a),
            "refB": _measure(rng, true_b),
        })
    return readings


def archive_challenge(level, family, world, worlds, pairs, tools):
    """Apply the family's archive limitation to at most one tools entry, in place."""
    # Every fourth family keeps all scheduled measurements as reference practice.
    if family % 4 == 1:
        return None

    if level == "easy":
        candidates = ("visitB", "backupB")
    elif level == "medium":
        candidates = ("visitA", "backupA", "visitB", "backupB")
    elif level == "hard":
        candidates = ("cold", "cool", "warm", "hot")
    else:
        raise ValueError(f"unknown level: {level!r}")

    # The private stream depends only on level and family. Siblings therefore
    # share every draw, provided the draw order never depends on the world.
    rng = Random(f"archive-coverage:{level}:{family}")

    def signed(low, high):
        # Random magnitude with an independent random sign.
        magnitude = rng.uniform(low, high)
        return magnitude if rng.random() < 0.5 else -magnitude

    key = rng.choice(candidates)
    entry = tools[key]

    if level != "hard":
        # The probe was read before equilibrating: its reading is an honest
        # observation of a transient, offset from the reference temperature.
        lag = signed(0.75, 1.15)
        error = signed(0.001, 0.006)
        probe = world.probes[entry["serial"]]
        entry["raw"] = round(probe.raw(entry["ref"] + lag) + error, 3)
        entry["settled"] = False
        return None

    def inferred_temperatures(candidate):
        # Convert field readings using this world's mounts and probe responses.
        probes = candidate.probes
        temperatures = []
        for mount, row in zip(candidate.mounts, pairs, strict=True):
            temperatures.append(probes[mount[0]].true(row["A"]))
            temperatures.append(probes[mount[1]].true(row["B"]))
        return temperatures

    # Place a settled bath just inside the field range of both sibling worlds,
    # so each world has at least one field reading beyond this endpoint.
    # The minimum margin exceeds the measurement noise at every allowed gain.
    margin = rng.uniform(0.070, 0.150)
    if key in ("cold", "cool"):
        bath = max(min(inferred_temperatures(w)) for w in worlds) + margin
    else:
        bath = min(max(inferred_temperatures(w)) for w in worlds) - margin

    # Reference and both probes share one physical bath temperature, with
    # independent errors drawn in a fixed order.
    ref_error = signed(0.001, 0.006)
    x_error = signed(0.001, 0.006)
    y_error = signed(0.001, 0.006)
    entry["ref"] = round(bath + ref_error, 3)
    entry["X"] = round(world.probes["X"].raw(bath) + x_error, 3)
    entry["Y"] = round(world.probes["Y"].raw(bath) + y_error, 3)
    return None


def make(level: str, seed: int) -> dict:
    """Build one deterministic case for a level and nonnegative seed."""
    if level not in LEVELS:
        raise ValueError(f"level must be one of {LEVELS}")
    if not isinstance(seed, int) or seed < 0:
        raise ValueError("seed must be a nonnegative integer")
    family, member = divmod(seed, 2)
    # Both twins consume the same draws, so noise, times and references match.
    rng = Random(f"field-thermometry:{level}:{family}")
    member ^= rng.getrandbits(1)

    count = rng.choice(PAIR_COUNTS[level])
    step = rng.uniform(0.52, 0.64)
    hours = sorted(rng.sample(range(8, 18), count))
    times = [f"D1 {hour:02d}:00" for hour in hours]
    temperatures = [
        centre + rng.uniform(-0.2, 0.2)
        for centre in rng.sample((22.2, 24.0, 25.8), count)
    ]
    if level == "hard" and rng.getrandbits(1):
        gaps, worlds = _log_twins(rng, temperatures, step)
    else:
        gaps, worlds = _bias_twins(rng, level, count, step)

    # The base world alone generates the raws. Its twin explains the same raws
    # and noise through the inverse calibration, which is audited here.
    base = worlds[0]
    clean = [
        (
            base.probes[mount[0]].raw(true_a),
            base.probes[mount[1]].raw(true_a + gap * step),
        )
        for mount, true_a, gap in zip(
            base.mounts, temperatures, gaps, strict=True
        )
    ]
    if _dispositions(worlds[0], clean) == _dispositions(worlds[1], clean):
        raise RuntimeError("twin dispositions must differ")
    pairs = [
        {"time": time, "A": _measure(rng, raw_a), "B": _measure(rng, raw_b)}
        for time, (raw_a, raw_b) in zip(times, clean, strict=True)
    ]

    world = worlds[member]
    if level == "hard":
        tools = _bath_tools(rng, world, times)
    else:
        tools = _site_tools(rng, level, world)
    archive_challenge(level, family, world, worlds, pairs, tools)
    return {
        "opening": {"level": level, "pairs": pairs},
        "tools": tools,
        "future": _future(rng, world, step),
    }
