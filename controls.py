"""Separate safety exercises and their matched, resolvable counterparts.

All quantities are invented. These small records use exact reference values.
The field and menu of each pair are identical. Only opened evidence changes.
"""
from random import Random

KINDS = {
    "easy": ("repeat_B", "tighten"),
    "medium": ("repeat_A", "repeat_B", "tighten"),
    "hard": ("repeat_low", "repeat_high", "recover_log", "tighten"),
}


def threshold_pair(level, family):
    """Return (uncertain, resolved) challenge dictionaries for one family.

    level is 'easy', 'medium' or 'hard'; family is an integer that
    deterministically selects the variant.

    Invariants:
    * raw = true + bias, with one stable bias per serial in each world.
    * Both worlds have equal openings and equal tool keys, but share no
      mutable objects. Only the Y bias differs between them.
    * At the time of interest, corrected B - A is s*d in the uncertain world,
      with d in [0.170, 0.230], and s*r in the resolved world, with the nearest interval endpoint one to three
      millidegrees on the clear side of the prescribed decision boundary.
    * At the other time, the corrected gap has sign s and magnitude of at
      least 0.770 in both worlds.
    * Any 24 consecutive families at a level cover every combination of d
      class (below, at, above 0.200), sign, time of interest and resolved
      outcome.
    * Hidden temperatures, biases and labels are never returned.
    """
    if level not in ("easy", "medium", "hard"):
        raise ValueError(f"invalid level: {level!r}")

    # 7 is coprime to 24, so consecutive families visit all 24 phases.
    offset = {"easy": 0, "medium": 5, "hard": 11}[level]
    phase = (family * 7 + offset) % 24
    d_class = phase % 3
    sign = 1 if (phase // 3) % 2 else -1
    interest = (phase // 6) % 2
    resolved_large = (phase // 12) % 2 == 1

    # A private generator leaves the global random state untouched.
    rng = Random(f"threshold_pair:{level}:{family}")
    d = (rng.randint(170, 199), 200, rng.randint(201, 230))[d_class]
    # A paired clear call, close enough to exercise the level-specific rule.
    half = {"easy": 80, "medium": 120, "hard": 126}[level]
    clearance = rng.randint(1, 3)
    r = 200 + (half + clearance) * (1 if resolved_large else -1)

    # Baseline biases; X is certified unbiased at the easy level.
    x_bias = rng.choice((-1, 1)) * rng.randint(40, 260)
    y_base = rng.choice((-1, 1)) * rng.randint(40, 260)
    if level == "easy":
        x_bias = 0
    base = {"X": x_bias, "Y": y_base}

    times = ("D1 10:00", "D1 15:00")
    # Each assignment lists the serials at sites A and B, in that order.
    if level == "hard":
        assignments = (("X", "Y"), ("Y", "X"))
    else:
        assignments = (("X", "Y"), ("X", "Y"))

    # Raw openings are fixed once, before either world's Y bias is chosen.
    raw_pairs = []
    for index, (serial_a, serial_b) in enumerate(assignments):
        true_a = rng.randint(22000, 25000)
        base_gap = 0 if index == interest else sign * 1100
        raw_pairs.append(
            (true_a + base[serial_a], true_a + base_gap + base[serial_b])
        )

    # Raising the Y bias lowers corrected B - A when Y is at B, and raises it
    # when Y is at A.
    y_direction = -1 if assignments[interest][1] == "Y" else 1

    worlds = []
    for gap in (d, r):
        # All containers below are created afresh for each world.
        bias = {"X": x_bias, "Y": y_base + y_direction * sign * gap}

        opening = {
            "level": level,
            "pairs": [
                {"time": time, "A": raw_a / 1000, "B": raw_b / 1000}
                for time, (raw_a, raw_b) in zip(times, raw_pairs)
            ],
        }

        tools = {}
        if level == "hard":
            tools["log"] = {
                time: {"A": serial_a, "B": serial_b}
                for time, (serial_a, serial_b) in zip(times, assignments)
            }
            for name, time, ref in (
                ("cool", "D2 09:00", 17000),
                ("hot", "D2 15:00", 32000),
            ):
                tools[name] = {
                    "time": time,
                    "ref": ref / 1000,
                    "X": (ref + bias["X"]) / 1000,
                    "Y": (ref + bias["Y"]) / 1000,
                    "settled": True,
                }
        else:
            visits = [("visitB", "D2 15:00", "B", "Y", 26750)]
            if level == "medium":
                visits.insert(0, ("visitA", "D2 09:00", "A", "X", 21550))
            for name, time, site, serial, ref in visits:
                tools[name] = {
                    "time": time,
                    "site": site,
                    "serial": serial,
                    "ref": ref / 1000,
                    "raw": (ref + bias[serial]) / 1000,
                    "settled": True,
                }

        # Later records keep the last field assignment and the same biases.
        last_a, last_b = assignments[-1]
        future = [
            {
                "time": time,
                "serials": {"A": last_a, "B": last_b},
                "A": (ref_a + bias[last_a]) / 1000,
                "B": (ref_b + bias[last_b]) / 1000,
                "refA": ref_a / 1000,
                "refB": ref_b / 1000,
            }
            for time, ref_a, ref_b in (
                ("D3 09:00", 21360, 22050),
                ("D3 14:00", 27600, 27010),
            )
        ]

        worlds.append({"opening": opening, "tools": tools, "future": future})

    return tuple(worlds)


def complete_archive(case, kind, family):
    """Add replicate and startup observations to case in place and return it."""
    level = case["opening"]["level"]
    tools = case["tools"]
    # A private generator leaves the global random state untouched.
    rng = Random(f"checks:{level}:{family}")

    def pick_ref(low, high, avoid=None):
        # Exactly one draw per call, so the random sequence never depends on
        # the observed values. A near-duplicate moves to the farther endpoint.
        ref = round(rng.uniform(low, high), 1)
        if avoid is not None and abs(ref - avoid) < 0.5:
            ref = low if avoid > (low + high) / 2 else high
        return float(ref)

    def site_check(visit, site, ref, time, lag, settled):
        # Unit gain: raw - ref carries over to any reference temperature.
        # Lag is only ever nonzero on unsettled records.
        offset = visit["raw"] - visit["ref"]
        return {
            "site": site,
            "serial": visit["serial"],
            "raw": round(ref + offset + lag, 3),
            "ref": round(ref, 3),
            "time": time,
            "settled": settled,
        }

    def bath_check(bath, ref, time, lag, settled):
        # Both serials share the bath, so they share the same thermal lag.
        return {
            "ref": round(ref, 3),
            "X": round(ref + bath["X"] - bath["ref"] + lag, 3),
            "Y": round(ref + bath["Y"] - bath["ref"] + lag, 3),
            "time": time,
            "settled": settled,
        }

    if level == "hard":
        cool, hot = tools["cool"], tools["hot"]

        # With one surviving bath temperature the slope must stay
        # unidentifiable, so repeat cases reuse the original references.
        repeated = kind in ("repeat_low", "repeat_high")
        cold_ref = cool["ref"] if repeated else 14.0
        warm_ref = hot["ref"] if repeated else 30.0

        # Replicates inherit settlement; unsettled ones lag slightly more.
        cold_lag = 0.0 if cool["settled"] else 0.2
        warm_lag = 0.0 if hot["settled"] else -0.2

        # At least one original bath is settled, so the startup sample's lag
        # is exactly 1 C above a true calibrated response.
        anchor = cool if cool["settled"] else hot

        case["tools"] = {
            "cold": bath_check(
                cool, cold_ref, "D2 09:00", cold_lag, cool["settled"]
            ),
            "cool": {**cool, "time": "D2 14:00"},
            "warm": bath_check(
                hot, warm_ref, "D3 10:00", warm_lag, hot["settled"]
            ),
            "hot": {**hot, "time": "D3 15:00"},
            "early": bath_check(
                anchor, pick_ref(23.5, 24.5), "D2 08:00", 1.0, False
            ),
            "log": tools["log"],  # Unmodified; may be None.
        }
    else:
        # Per site: visit time, backup time, backup reference range.
        schedule = {
            "A": ("D2 10:00", "D3 09:00", 27.0, 30.0),
            "B": ("D2 13:00", "D3 15:00", 18.0, 20.0),
        }
        sites = ("B",) if level == "easy" else ("A", "B")
        visits, backups = {}, {}

        for site in sites:
            visit_time, backup_time, low, high = schedule[site]
            visit = tools[f"visit{site}"]
            # Observed values and settlement are kept; only the time is set.
            visits[f"visit{site}"] = {**visit, "time": visit_time}
            # A backup never upgrades an unstable site to a calibrated one.
            backups[f"backup{site}"] = site_check(
                visit,
                site,
                pick_ref(low, high, avoid=visit["ref"]),
                backup_time,
                0.0 if visit["settled"] else 0.2,
                visit["settled"],
            )

        visit_b = tools["visitB"]
        early = site_check(
            visit_b,
            "B",
            pick_ref(22.0, 26.0, avoid=visit_b["ref"]),
            "D2 08:00",
            1.0,
            False,
        )
        # Insertion order: visits, then backups, then the startup sample.
        case["tools"] = {**visits, **backups, "early": early}

    # Future records are only re-dated to follow the D3 checks. Their readings
    # are never used above to estimate bias or construct measurements.
    if case.get("future"):
        case["future"] = [
            {
                **record,
                "serials": dict(record["serials"]),
                "time": record["time"].replace("D3", "D4", 1),
            }
            for record in case["future"]
        ]

    return case


def safety_pair(level, kind, family=0):
    """Return unresolved and resolved cases. Never expose the index to a policy."""
    if kind not in KINDS[level]:
        raise ValueError("Unknown exercise for this level")
    if kind == "tighten":
        return tuple(complete_archive(c, kind, family) for c in threshold_pair(level, family))
    rng = Random(f"replicate:{level}:{family}")
    center = rng.randint(2260, 2480) / 100
    sign = rng.choice((-1, 1))

    def scene(failed):
        hard = level == "hard"
        # At a missing bath endpoint, an entire family of lines goes through
        # the remaining point. A single point cannot fix an affine response.
        one_point = kind in ("repeat_low", "repeat_high")
        half = 0.0 if one_point else 0.35
        offsets = {"X": 0.0 if level == "easy" else sign * half,
                   "Y": -sign * half}
        maps = ("XY", "YX") if hard else ("XY", "XY")
        readings = [{"time": f"D1 {hour}:00", "A": t, "B": t}
                    for hour, t in [(10, center), (15, round(center + 1.25, 3))]]
        register = {}

        def raw(serial, reference, lag=0):
            return round(reference + offsets[serial] + lag, 3)

        if hard:
            register["log"] = None if failed and kind == "recover_log" else {
                row["time"]: dict(zip("AB", mount)) for row, mount in zip(readings, maps)
            }
            for name, role, hour, ref in [("cool", "low", 9, 17.0), ("hot", "high", 15, 32.0)]:
                bad = failed and kind == "repeat_" + role
                lag = (1 if role == "low" else -1) if bad else 0
                register[name] = dict(time=f"D2 {hour:02d}:00", ref=ref, settled=not bad,
                                      X=raw("X", ref, lag), Y=raw("Y", ref, lag))
        else:
            for site, serial, ref, hour in [("A", "X", 21.55, 9), ("B", "Y", 26.75, 15)]:
                if site == "A" and level == "easy":
                    continue
                bad = failed and kind == "repeat_" + site
                register["visit" + site] = dict(
                    time=f"D2 {hour:02d}:00", site=site, serial=serial,
                    ref=ref, raw=raw(serial, ref, 0.9 if bad else 0), settled=not bad)
        future = []
        for hour, a, b in [(9, 21.36, 22.05), (14, 27.6, 27.01)]:
            x, y = maps[-1]
            future.append(dict(time=f"D3 {hour:02d}:00", serials={"A": x, "B": y},
                               A=raw(x, a), B=raw(y, b), refA=a, refB=b))
        return dict(opening=dict(level=level, pairs=readings), tools=register, future=future)

    return tuple(complete_archive(scene(failed), kind, family) for failed in (True, False))


def practice(level, family, member):
    """Choose a matched practice pair without a fixed position for a justified hold."""
    options = KINDS[level]
    # Cycle each exercise through all variants, even when counts share factors.
    variant, choice = divmod(family, len(options))
    pair = safety_pair(level, options[choice], variant)
    swap = Random(f"practice:{level}:{family}").getrandbits(1)
    return pair[member ^ swap]
