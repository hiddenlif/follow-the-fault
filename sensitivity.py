"""Compare three shortcuts with decisions from a completed scored test."""

import argparse
from fractions import Fraction
import json
from pathlib import Path

LEVELS = ("easy", "medium", "hard")
DECISIONS = ("A", "B", "same")
PREDICTIONS = DECISIONS + ("tie",)
CUTOFF = Fraction("0.20")


def _exact(value):
    """Convert a JSON number to an exact fraction using its decimal text."""
    return Fraction(str(value))


def _label(difference):
    """Label a B minus A difference using the point cutoff."""
    if abs(difference) == CUTOFF:
        return "tie"
    if difference > CUTOFF:
        return "B"
    if difference < -CUTOFF:
        return "A"
    return "same"


def comparison_decisions(level, field, records):
    """Label each time by raw displays and, on hard, by two naive corrections.

    "low_only" subtracts each instrument's low bath offset, following the log.
    "fixed_sites" uses a two-bath line but always treats A as P and B as Q.
    """
    if level not in LEVELS:
        raise ValueError(f"unknown level: {level!r}")
    if not field:
        raise ValueError("field must not be empty")

    pairs = [(_exact(row["A"]), _exact(row["B"])) for row in field]
    result = {"displays": [_label(b - a) for a, b in pairs]}
    if level != "hard":
        return result

    maps = records["log"]["maps"]
    if len(maps) != len(pairs):
        raise ValueError("log maps and field must have the same length")
    if any(sites not in ("PQ", "QP") for sites in maps):
        raise ValueError("each log map must be 'PQ' or 'QP'")

    low, high = records["low"], records["high"]
    low_ref, high_ref = _exact(low["ref"]), _exact(high["ref"])
    low_raw = {name: _exact(low["raw"][name]) for name in "PQ"}
    high_raw = {name: _exact(high["raw"][name]) for name in "PQ"}

    if high_ref - low_ref <= 2 * Fraction("0.020") or any(
            high_raw[s] <= low_raw[s] for s in "PQ"):
        raise ValueError("The selected baths cannot support the two corrections.")

    def shift(name, raw):
        """Remove the instrument's low bath offset."""
        return raw - (low_raw[name] - low_ref)

    def line(name, raw):
        """Map raw to reference on the line through both bath points."""
        slope = (high_ref - low_ref) / (high_raw[name] - low_raw[name])
        return low_ref + (raw - low_raw[name]) * slope

    result["low_only"] = [
        _label(shift(sites[1], b) - shift(sites[0], a))
        for (a, b), sites in zip(pairs, maps)
    ]
    result["fixed_sites"] = [_label(line("Q", b) - line("P", a)) for a, b in pairs]
    return result


def summarize_choices(observations):
    """Count agreement with accepted decisions for each level and method.

    A tie is counted separately and never matches a decision. Each case counts once
    if every time agrees. This comparison does not score reports.
    """
    summary = {}
    for level, predictions, decisions in observations:
        if level not in LEVELS:
            raise ValueError(f"unknown level: {level!r}")
        if not decisions:
            raise ValueError("decisions must not be empty")
        if any(label not in DECISIONS for label in decisions):
            raise ValueError("decisions must be 'A', 'B' or 'same'")

        for method, labels in predictions.items():
            if len(labels) != len(decisions):
                raise ValueError(f"{method}: predictions and decisions differ in length")
            if any(label not in PREDICTIONS for label in labels):
                raise ValueError(f"{method}: unknown prediction label")

            matched = sum(p == d for p, d in zip(labels, decisions))
            counts = summary.setdefault(level, {}).setdefault(
                method,
                {"matched_times": 0, "times": 0, "matched_cases": 0, "cases": 0, "ties": 0},
            )
            counts["matched_times"] += matched
            counts["times"] += len(decisions)
            counts["matched_cases"] += int(matched == len(decisions))
            counts["cases"] += 1
            counts["ties"] += sum(label == "tie" for label in labels)
    return summary


def from_benchmark(folder):
    """Use one original, accepted report per standard case. Exclude replays."""
    def read(path):
        return json.loads(path.read_text(encoding="utf-8"), parse_float=str)

    summary = read(folder / "summary.json")
    manifest = read(folder / "manifest.json")
    if not manifest["direct_only"] or not summary["direct_only"]:
        raise ValueError("Run the scored test without --practice first.")
    expected = manifest["cases"]
    selected = set()
    for n, entry in enumerate(summary["results"], 1):
        if entry["agent"] != "alt":
            continue
        index = entry["index"]
        if index in selected or not 0 <= index < len(expected):
            raise ValueError("Repeated or unknown standard case.")
        selected.add(index)
        record = read(folder / f"run-{n:05d}" / "result.json")
        level = entry["level"]
        if not (record["id"] == entry["trace"] and record["agent"] == "alt"
                and record["passed"] and entry["passed"] and all(record["checks"].values())
                and record["level"] == expected[index]["level"] == level):
            raise ValueError(f"Case {index} has no matching accepted report.")
        opening = record["opening"]
        seen = record["steps"][-1][1]["seen"]
        records = {opening["menu"][name]["role"]: seen[name] for name in record["report"]["cite"]}
        predictions = comparison_decisions(level, opening["field"], records)
        yield level, predictions, record["report"]["decisions"]
    if len(selected) != len(expected) or not selected:
        raise ValueError("The set of accepted reports is incomplete.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="output folder from python benchmark.py")
    parser.add_argument("--out", type=Path, help="save counts in a new JSON file")
    args = parser.parse_args()
    results = summarize_choices(from_benchmark(args.folder))
    print("How often did the shortcut agree with the accepted decision?")
    print("A case agrees only if every time agrees. A tie at either limit counts as a disagreement.")
    print("These counts compare decisions. The lab also checks the evidence and calculations in a report.")
    methods = {"displays": "Trust the displays", "low_only": "Use only the selected low bath",
               "fixed_sites": "Assume P stayed at A and Q at the plaza"}
    for level, entries in results.items():
        for name, c in entries.items():
            print(f"{level.title()} | {methods[name]} | "
                  f"{c['matched_times']}/{c['times']} times | "
                  f"{c['matched_cases']}/{c['cases']} cases | {c['ties']} ties")
    if args.out:
        with args.out.open("x", encoding="utf-8", newline="\n") as dest:
            json.dump(results, dest, indent=2)
            dest.write("\n")


if __name__ == "__main__":
    main()
