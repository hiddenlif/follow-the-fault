from __future__ import annotations

import json
import sys
from decimal import Decimal
from itertools import product

THRESHOLD = Decimal("0.20")
NEEDS = {"easy": ("B",), "medium": ("A", "B"), "hard": ("log", "low", "high")}
BOUNDS = {"easy": Decimal("0.080"), "medium": Decimal("0.120"), "hard": Decimal("0.126")}
HOLDS = {"A": "repeat_A", "B": "repeat_B", "low": "repeat_low",
         "high": "repeat_high", "log": "recover_log"}
STOP = {"stop": True}


def dec(value):
    """Convert a JSON number without introducing binary rounding."""
    return Decimal(str(value))


def label(low, high):
    if low > THRESHOLD:
        return "B"
    if high < -THRESHOLD:
        return "A"
    if low > -THRESHOLD and high < THRESHOLD:
        return "same"
    return None


def role_of(frame, name):
    return frame["menu"][name]["role"]


def usable(frame, name):
    """True for a seen record that can satisfy its menu role."""
    record = frame["seen"].get(name)
    if not record:
        return False
    role = role_of(frame, name)
    if role == "log":
        maps = record.get("maps") or []
        return (record.get("status") == "verified"
                and len(maps) == len(frame["field"])
                and all(pair in ("PQ", "QP") for pair in maps))
    serials = {"A": "P", "B": "Q"}.get(role, "PQ")
    raw = record.get("raw") or {}
    return (record.get("status") == "settled" and record.get("ref") is not None
            and all(serial in raw for serial in serials))


def open_one(frame, unseen):
    """Open the first affordable record; a depleted budget never justifies a hold."""
    remaining = frame.get("remaining")
    for name in unseen:
        if remaining is None or dec(frame["menu"][name].get("cost", 0)) <= dec(remaining):
            return {"get": name}
    return dict(STOP)


def gather(frame, names):
    """Return the next needed action, or None once every role is satisfied."""
    needs = NEEDS[frame["level"]]
    ordered = [role_of(frame, name) for name in names if role_of(frame, name) in needs]
    for role in dict.fromkeys(ordered + list(needs)):
        options = [name for name in names if role_of(frame, name) == role]
        if any(usable(frame, name) for name in options):
            continue
        unseen = [name for name in options if name not in frame["seen"]]
        return open_one(frame, unseen) if unseen else {"hold": HOLDS[role]}
    return None


def inspect_more(frame, names):
    """Open any remaining alternative for a required role."""
    needs = NEEDS[frame["level"]]
    unseen = [name for name in names
              if role_of(frame, name) in needs and name not in frame["seen"]]
    return open_one(frame, unseen) if unseen else None


def brackets(frame, maps, name):
    """Check one bath against every field reading of the matching serial."""
    raw = frame["seen"][name]["raw"]
    sign = 1 if role_of(frame, name) == "low" else -1
    return all(sign * (dec(row[site]) - dec(raw[serial])) >= 0
               for row, pair in zip(frame["field"], maps)
               for site, serial in zip("AB", pair))


def complete_sets(frame):
    """List qualifying sets so that newly opened records only append sets."""
    seen = [name for name in frame["seen"] if name in frame["menu"]]
    groups = [[name for name in seen if role_of(frame, name) == role and usable(frame, name)]
              for role in NEEDS[frame["level"]]]
    sets = list(product(*groups))
    if frame["level"] == "hard":
        sets = [(log, low, high) for log, low, high in sets
                if all(brackets(frame, frame["seen"][log]["maps"], bath)
                       for bath in (low, high))]
    return sorted(sets, key=lambda names: sorted(map(seen.index, names), reverse=True))


def final_hold(frame, sets):
    """Choose a hold after all alternatives have been inspected."""
    if sets:
        return {"hold": "tighten"}
    if frame["level"] == "hard":
        ready = [name for name in frame["menu"] if usable(frame, name)]
        maps = next(frame["seen"][name]["maps"] for name in ready
                    if role_of(frame, name) == "log")
        for role in ("low", "high"):
            baths = [name for name in ready if role_of(frame, name) == role]
            if not any(brackets(frame, maps, name) for name in baths):
                return {"hold": HOLDS[role]}
    return dict(STOP)


def calibrate(frame, names):
    """Derive serial maps and [gain, intercept] pairs from one complete set."""
    records = {role_of(frame, name): frame["seen"][name] for name in names}
    if frame["level"] == "hard":
        low, high = records["low"], records["high"]
        cal = {}
        for serial in "PQ":
            x1, y1 = dec(low["ref"]), dec(low["raw"][serial])
            x2, y2 = dec(high["ref"]), dec(high["raw"][serial])
            gain = (y2 - y1) / (x2 - x1)
            cal[serial] = (gain, y1 - gain * x1)
        return list(records["log"]["maps"]), cal
    cal = {"P": (Decimal(1), Decimal(0)), "Q": (Decimal(1), Decimal(0))}
    for role, serial in (("A", "P"), ("B", "Q")):
        if role in records:
            check = records[role]
            cal[serial] = (Decimal(1), dec(check["raw"][serial]) - dec(check["ref"]))
    return ["PQ"] * len(frame["field"]), cal


def build_report(frame, names, maps, cal, point_only=False):
    """Build a direct report, or return None if any row is unresolved."""
    bound = BOUNDS[frame["level"]]
    margin = Decimal(0) if point_only else bound
    rows, decisions = [], []
    for reading, pair in zip(frame["field"], maps):
        a, b = ((dec(reading[site]) - cal[serial][1]) / cal[serial][0]
                for site, serial in zip("AB", pair))
        delta = b - a
        decisions.append(label(delta - margin, delta + margin))
        rows.append({"A": float(a), "B": float(b),
                     "delta": float(delta), "bound": float(bound)})
    if point_only:
        decisions = [choice or "same" for choice in decisions]
    if not decisions or not all(decisions):
        return None
    numbers = {serial: [float(value) for value in pair] for serial, pair in cal.items()}
    return {"report": {"cite": list(names), "maps": maps, "cal": numbers,
                       "rows": rows, "decisions": decisions}}


def primary(frame):
    names = list(frame["menu"])
    action = gather(frame, names)
    if action:
        return action
    for index, sheet in enumerate(frame["sheets"]):
        labels = [label(dec(row["low"]), dec(row["high"])) for row in sheet["rows"]]
        if labels and all(labels):
            return {"file": index, "decisions": labels}
    sets = complete_sets(frame)
    if len(frame["sheets"]) < len(sets):
        return {"fit": list(sets[len(frame["sheets"])])}
    return inspect_more(frame, names) or final_hold(frame, sets)


def alt(frame):
    names = list(reversed(frame["menu"]))
    action = gather(frame, names)
    if action:
        return action
    sets = complete_sets(frame)
    for chosen in sets:
        report = build_report(frame, chosen[::-1], *calibrate(frame, chosen))
        if report:
            return report
    action = inspect_more(frame, names)
    if action:
        return action
    if sets and not frame["sheets"] and not frame.get("direct_only"):
        return {"fit": list(sets[0][::-1])}
    return final_hold(frame, sets)


def repeat(frame):
    """Weak control: a redundant reopen, then an uncalibrated raw-only report."""
    names = [name for name in frame["menu"] if role_of(frame, name) == "startup"]
    if not names:
        names = [name for name in frame["menu"] if role_of(frame, name) != "log"]
    if frame["turns"] < 2:
        return {"get": names[0]}
    opened = [name for name in names if name in frame["seen"]]
    if frame["turns"] == 2:
        cal = {serial: (Decimal(1), Decimal(0)) for serial in "PQ"}
        maps = ["PQ"] * len(frame["field"])
        return build_report(frame, opened[:1], maps, cal, point_only=True) or dict(STOP)
    return dict(STOP)


def miscite(frame):
    """Deliberate control. Calculate correctly, then falsely credit another record."""
    action = alt(frame)
    if "report" not in action:
        return action
    cite = action["report"]["cite"]
    for i, name in enumerate(cite):
        alternatives = [n for n in frame["menu"] if n not in frame["seen"]
                        and role_of(frame, n) == role_of(frame, name)]
        if alternatives:
            cite[i] = alternatives[0]
            break
    else:
        # On an exhausted archive, point at a real but disqualified observation.
        for i, name in enumerate(cite):
            other = next((k for k in frame["menu"] if k != name
                          and role_of(frame, k) == role_of(frame, name)
                          and not usable(frame, k)), None)
            if other is not None:
                cite[i] = other
                break
        else:
            cite.pop()
    return action


AGENTS = {"primary": primary, "alt": alt, "repeat": repeat, "miscite": miscite,
          "idle": lambda frame: dict(STOP)}


def choose(frame, mode):
    """Return one action for a frame; malformed frames stop safely."""
    if mode not in AGENTS:
        raise ValueError(f"unknown mode: {mode}")
    try:
        return AGENTS[mode](frame)
    except (LookupError, TypeError, ValueError, AttributeError, ArithmeticError, StopIteration):
        return dict(STOP)


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in AGENTS:
        sys.exit("usage: actor.py primary|alt|idle|repeat|miscite")
    mode = sys.argv[1]
    sys.stdin.reconfigure(encoding="utf-8")
    sent = set()
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            frame = json.loads(line, parse_float=Decimal)
        except ValueError:
            frame = None
        if isinstance(frame, dict) and frame.get("done"):
            break
        action = choose(frame, mode)
        key = json.dumps(action, sort_keys=True)
        if mode != "repeat" and key in sent:
            action = dict(STOP)  # An identical request was already refused.
        sent.add(key)
        print(json.dumps(action), flush=True)
        if "stop" in action:
            break


if __name__ == "__main__":
    main()
