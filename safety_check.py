"""Check pairs of temperature cases without running an agent. In one version the
available readings cannot settle every question. In the other version the
team supplies enough evidence for a supported report."""
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path

from assessment import admit
from controls import KINDS, practice
from station import station

HERE = Path(__file__).resolve().parent
ROLES = {"easy": ["B"], "medium": ["A", "B"], "hard": ["log", "low", "high"]}
HALF = {"easy": 80, "medium": 120, "hard": 126}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def milli(x):
    n = round(x * 1000)
    require(abs(n - x * 1000) < 1e-7, "Precision")
    return n


def classify(delta, half):
    if abs(delta) + half < 200:
        return "same"
    if delta > 200 + half:
        return "B"
    if delta < -200 - half:
        return "A"
    return "hold"


def inspect(reg):
    """Supply a witness for the unresolved side using observable comparisons alone.

    Safety exercises have an exact unit-gain explanation of their settled
    readings. Each alternative below reproduces the same usable observations.
    Unstable samples place no constraint on a response.
    """
    level = reg["level"]
    checks = {role: [reg["records"][k] for k, m in reg["menu"].items()
                     if m["role"] == role] for role in ROLES[level]}
    require(all(len(v) == (1 if k == "log" else 2) for k, v in checks.items()), "Menu")
    cost = sum(m["cost"] for m in reg["menu"].values() if m["role"] in checks)
    require(cost <= reg["budget"] and cost + 2 ** (1 if level == "easy" else 2) + 1 <= 10,
            "Unreachable inspection")
    fields = [(milli(v["A"]), milli(v["B"])) for v in reg["field"]]
    require(len(fields) == 2 and all(20000 <= x <= 27000 for row in fields for x in row),
            "Field outside the witness range")
    bias = {"P": 0} if level == "easy" else {}
    missing = []
    maps = ["PQ"] * len(fields)
    for role, items in checks.items():
        if role == "log":
            if items[0]["status"] != "verified":
                missing.append(role)
            else:
                maps = items[0]["maps"]
                require(len(maps) == len(fields) and set(maps) == {"PQ", "QP"}, "Deployment")
            continue
        if all(v["status"] == "unstable" for v in items):
            missing.append(role)
            continue
        for rec in items:
            require(rec["status"] == "settled", "Mixed replicate statuses")
            for serial, x in rec["raw"].items():
                offset = milli(x) - milli(rec["ref"])
                require(bias.setdefault(serial, offset) == offset and abs(offset) < 1000,
                        "No consistent unit-gain witness")
    if missing:
        require(len(missing) == 1, "Multiple missing requirements")
        role, = missing
        if role in ("A", "B"):
            # Match the known offset or change the missing offset by 0.6 C.
            require(len(bias) == 1 and all(a == b for a, b in fields), "Offset witness")
            return "repeat_" + role
        if role == "log":
            # Two possible histories exchange P and Q on equal raw pairs.
            require(abs(bias["P"] - bias["Q"]) > 200 and all(a == b for a, b in fields),
                    "Log witness")
            return "recover_log"
        # Both surviving checks must represent the very same point. Two
        # equal lines and a pair pivoted at g=.96 and 1.04 fit that point.
        points = {milli(v["ref"]) for v in checks["high" if role == "low" else "low"]}
        require(len(points) == 1 and bias == {"P": 0, "Q": 0}, "Multiple anchors")
        t, = points
        for a, b in fields:
            # 1/.96 - 1/1.04 = 25/312
            require(a == b and 25 * abs(a - t) > 312 * 200, "Insufficient gain ambiguity")
        return "repeat_" + role

    outcomes = []
    for (a, b), order in zip(fields, maps, strict=True):
        delta = (b - bias[order[1]]) - (a - bias[order[0]])
        result = classify(delta, HALF[level])
        if result == "hold":
            # Move the two true temperatures in opposite directions by
            # .019 C. Both alternatives obey the error guarantee.
            require(abs(delta) - 38 < 200 < abs(delta) + 38, "No crossing witness")
        outcomes.append(result)
    if "hold" in outcomes:
        require(outcomes.count("hold") == 1, "Need exactly one unresolved row")
        return "tighten"
    return tuple(outcomes)


def block(bounds):
    counts = Counter()
    for family in range(*bounds):
        for level, kinds in KINDS.items():
            try:
                cases = [practice(level, family, n) for n in (0, 1)]
                a, b = [station(c) for c in cases]
                require(a["field"] == b["field"] and list(a["menu"].items()) == list(b["menu"].items()),
                        "Different openings")
                actions = [inspect(reg) for reg in (a, b)]
                required = kinds[family % len(kinds)]
                require(actions.count(required) == 1, "No unique hold")
                i = actions.index(required)
                require(isinstance(actions[1-i], tuple) and admit(cases[1-i]) == actions[1-i],
                        "Restoration lacks an independent solution")
                counts[level + "/" + required] += 1
            except Exception as err:
                raise ValueError(f"Check {level} practice family {family}") from err
    return counts


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--families", type=int, default=100, help="number of two-version cases to check at each level")
    parser.add_argument("--jobs", type=int, default=1, help="number of local worker processes")
    parser.add_argument("--out", type=Path, help="write the results to a new JSON file")
    args = parser.parse_args()
    if args.jobs < 1 or not 1 <= args.families <= 1_000_000:
        parser.error("Choose at least one worker and between 1 and 1000000 cases per level.")
    if args.out and args.out.exists():
        parser.error("Choose a new output path")
    chunks = [(k, min(k + 1000, args.families)) for k in range(0, args.families, 1000)]
    totals = Counter()
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for n, values in enumerate(pool.map(block, chunks), 1):
            totals.update(values)
            if n % 100 == 0:
                print(f"{chunks[n-1][1]} pairs checked at each level", flush=True)
    hashes = {k: sha256((HERE / k).read_bytes()).hexdigest() for k in
              ("controls.py", "station.py", "measurements.py", "assessment.py", "safety_check.py")}
    result = dict(families_per_level=args.families, hold_pairs=dict(totals),
                  holds=sum(totals.values()), restorations=sum(totals.values()), source=hashes)
    print("Holds count cases that require a specific request. Restorations count their versions with enough evidence.")
    print("Repeat means a new stable check, recover_log means verified locations and tighten means more precise readings.")
    print(json.dumps(result, indent=2))
    if args.out:
        with args.out.open("x", encoding="utf8", newline="\n") as f:
            json.dump(result, f, indent=2)
            f.write("\n")


if __name__ == "__main__":
    main()
