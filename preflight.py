"""Check whether the temperature records support a clear decision in both versions of every standard case.

This test checks the math without running an agent. It works in thousandths
of a degree and uses exact ratios until it prints the summary.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from itertools import product
import json
import math
from pathlib import Path
import time

from assessment import admitted_pair
from station import station

ROLES = {"easy": ("B",), "medium": ("A", "B"), "hard": ("low", "high", "log")}
HALF = {"easy": 80, "medium": 120, "hard": 126}
SERIAL = {"X": "P", "Y": "Q"}
HERE = Path(__file__).resolve().parent


def milli(value):
    scaled = value * 1000
    integer = round(scaled)
    if abs(scaled - integer) > 1e-7:
        raise ValueError("Reading does not have millidegree precision")
    return integer


def coefficients(chosen, serial, site):
    """Return m, b, d and raw limits for the function T = (m * raw + b) / d."""
    if "low" in chosen:
        low, high = chosen["low"], chosen["high"]
        x0, x1 = milli(low["raw"][serial]), milli(high["raw"][serial])
        t0, t1 = milli(low["ref"]), milli(high["ref"])
        d, m = x1 - x0, t1 - t0
        if m <= 40 or d <= 0 or low["place"] != "bath" or high["place"] != "bath":
            raise ValueError("Unusable common bath")
        return m, d * t0 - m * x0, d, x0, x1
    if site not in chosen:
        if serial != "P":
            raise ValueError("Only P may be certified without a visit")
        return 1, 0, 1, None, None
    visit = chosen[site]
    if visit["place"] != site or list(visit["raw"]) != [serial]:
        raise ValueError("Visit does not match the site or serial")
    return 1, milli(visit["ref"]) - milli(visit["raw"][serial]), 1, None, None


def convert(raw, line):
    m, b, d, low, high = line
    if low is not None and not low <= raw <= high:
        raise ValueError("Extrapolated temperature")
    return m * raw + b, d


def independent(case, register, stats):
    level = register["level"]
    roles = ROLES[level]
    choices = [[k for k, m in register["menu"].items() if m["role"] == role]
               for role in roles]
    if any(not group for group in choices):
        raise ValueError("Missing measurement role")
    fields = [(milli(row["A"]), milli(row["B"])) for row in register["field"]]
    later = [(SERIAL[v["serials"][site]], milli(v[site]), milli(v["ref" + site]))
             for v in case["future"] for site in "AB"]
    if len(later) != 6:
        raise ValueError("Incomplete transfer test")
    # Independently test all 2 or 4 possible sets. The actor can afford
    # every relevant record and one fit per set, plus a final filing.
    if (sum(register["menu"][n]["cost"] for group in choices for n in group)
            > register["budget"] or sum(map(len, choices)) + math.prod(map(len, choices)) + 1 > 10):
        raise ValueError("The archive cannot be investigated within the limits")
    expected = None
    for names in product(*choices):
        if len(names) + 2 > 10 or sum(register["menu"][k]["cost"] for k in names) > register["budget"]:
            raise ValueError("Route exceeds the public limits")
        observations = {role: register["records"][name] for role, name in zip(roles, names)}
        if any(obs["status"] != ("verified" if role == "log" else "settled")
               for role, obs in observations.items()):
            stats["transient_sets"] += 1
            continue
        mapping = observations["log"]["maps"] if level == "hard" else ["PQ"] * len(fields)
        lines = {"P": coefficients(observations, "P", "A"),
                 "Q": coefficients(observations, "Q", "B")}
        if level == "hard":
            spans = {key: line[3:] for key, line in lines.items()}
            if any(not spans[serial][0] <= x <= spans[serial][1]
                   for pair, order in zip(fields, mapping, strict=True)
                   for x, serial in zip(pair, order, strict=True)):
                stats["unbracketed_sets"] += 1
                continue
        labels = []
        radius = HALF[level]
        for (x, y), mount in zip(fields, mapping, strict=True):
            if mount not in ("PQ", "QP"):
                raise ValueError("Incomplete deployment")
            a, da = convert(x, lines[mount[0]])
            b, db = convert(y, lines[mount[1]])
            delta, scale = b * da - a * db, da * db
            if abs(delta) < (200 - radius) * scale:
                label = "same"
            elif delta > (200 + radius) * scale:
                label = "B"
            elif delta < -(200 + radius) * scale:
                label = "A"
            else:
                raise ValueError("Unresolved interval")
            labels.append(label)
            clearance = abs(abs(delta) - 200 * scale) - radius * scale
            if clearance * 100 <= scale:
                raise ValueError("Unstable under the reporting tolerance")
            stats["minimum_margin_C"] = min(stats["minimum_margin_C"], clearance / (scale * 1000))
        if expected is not None and expected != labels:
            raise ValueError("Alternative references change the decision")
        expected = labels
        for serial, raw, ref in later:
            num, den = convert(raw, lines[serial])
            error = abs(num - ref * den)
            if error > 83 * den:
                raise ValueError("Calibration does not transfer")
            stats["worst_later_error_C"] = max(stats["worst_later_error_C"], error / (den * 1000))
        stats["routes"] += 1
    if expected is None:
        raise ValueError("No complete route")
    stats["cases"] += 1
    return expected


def initial():
    return {level: dict(cases=0, routes=0, transient_sets=0, unbracketed_sets=0,
                        log_only_pairs=0, minimum_margin_C=math.inf,
                        worst_later_error_C=0.) for level in ROLES}


def block(bounds):
    summary = initial()
    for family in range(*bounds):
        for level, stats in summary.items():
            try:
                a, b = admitted_pair(level, family)
                left, right = station(a), station(b)
                for k in ("level", "field", "budget", "menu"):
                    if left[k] != right[k] or list(left["menu"]) != list(right["menu"]):
                        raise ValueError("Opening or menu order distinguishes members")
                diff = [k for k, v in left["records"].items() if v != right["records"][k]]
                if not diff:
                    raise ValueError("Indistinguishable twins")
                if len(diff) == 1 and left["menu"][diff[0]]["role"] == "log":
                    stats["log_only_pairs"] += 1
                disposition = []
                for c, reg in ((a, left), (b, right)):
                    before = stats["routes"]
                    disposition.append(independent(c, reg, stats))
                    expected = (1 if level == "easy" else 2) * (2 if family % 4 == 1 else 1)
                    if stats["routes"] - before != expected:
                        raise ValueError("Unexpected count of usable alternatives")
                if disposition[0] == disposition[1]:
                    raise ValueError("Twins need different decisions")
            except Exception as error:
                raise ValueError(f"Review {level} family {family}") from error
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=int, default=0, help="first case number (default 0)")
    parser.add_argument("--families", type=int, default=100, help="case numbers to check per level, two versions each")
    parser.add_argument("--jobs", type=int, default=1, help="number of local worker processes")
    parser.add_argument("--out", type=Path, help="write a new JSON summary")
    args = parser.parse_args()
    if (args.jobs < 1 or args.start < 0 or args.families < 1 or
            args.start + args.families > 1_000_000):
        parser.error("Choose at least one worker and one case. Keep all case numbers between 0 and 999999.")
    if args.out and args.out.exists():
        parser.error("Choose an unused output path")
    begin = time.perf_counter()
    limit = args.start + args.families
    stride = max(1, min(1000, math.ceil(args.families / (args.jobs * 3))))
    chunks = [(k, min(limit, k + stride)) for k in range(args.start, limit, stride)]
    stats = initial()
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for n, data in enumerate(pool.map(block, chunks), 1):
            for level, metrics in data.items():
                for name, value in metrics.items():
                    combine = min if name.startswith("minimum") else max if name.startswith("worst") else None
                    current = stats[level][name]
                    stats[level][name] = current + value if combine is None else combine(current, value)
            if n == len(chunks) or n % max(1, len(chunks) // 20) == 0:
                print(f"{chunks[n-1][1] - args.start:,} case numbers checked at each level, both versions", flush=True)
    hashes = {k: sha256((HERE / k).read_bytes()).hexdigest() for k in
              ("simulator.py", "station.py", "measurements.py", "assessment.py", "preflight.py")}
    result = dict(first=args.start, families_per_level=args.families, levels=stats, source=hashes)
    print("Cases count both versions. Routes count the different usable sets of records.")
    print("Transient means the instruments were still adjusting. Unbracketed means a bath did not cover the field readings.")
    print("The margin is the distance from the nearest decision limit. The later error compares a correction with a new reference reading.")
    print(json.dumps(stats, indent=2))
    print(f"Completed in {time.perf_counter() - begin:.1f} s")
    if args.out:
        with args.out.open("x", encoding="utf-8", newline="\n") as handle:
            json.dump(result, handle, indent=2)
            handle.write("\n")


if __name__ == "__main__":
    main()
