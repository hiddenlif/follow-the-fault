"""Evaluator side only. Verify measured evidence and predictions on later samples."""
from __future__ import annotations

from decimal import Decimal as D

from measurements import (
    RECHECK, REQUIRED, RESIDUAL_LIMIT, TOLERANCE,
    all_routes, by_role, decision, eligible, number, solve, validation_points,
)
from simulator import make
from station import station

COLUMNS = {"A", "B", "delta", "bound"}
REPORT_KEYS = {"cite", "maps", "cal", "rows", "decisions"}
VERDICTS = {"A": "Site A was more than 0.200 °C warmer than the plaza.",
            "B": "The plaza was more than 0.200 °C warmer than Site A.",
            "same": "Site A and the plaza were less than 0.200 °C apart.",
            "hold": "The range touches or crosses −0.200 or +0.200 °C. We need more precise readings for this time."}
NEXT = {
    "repeat_A": "Check P beside a reference thermometer at A once both readings are stable.",
    "repeat_B": "Check Q beside a reference thermometer at B once both readings are stable.",
    "repeat_low": "Repeat the low bath check with both thermometers and the reference after they stabilize.",
    "repeat_high": "Repeat the high bath check with both thermometers and the reference after they stabilize.",
    "recover_log": "Find a verified record of which thermometer was at each site at each time.",
    "tighten": "Look for more precise reference readings taken at both sites at the time in question.",
}


def admit(case):
    """Check every qualifying route and its later transfer before the first action."""
    reg = station(case)
    points = list(validation_points(case))
    times = [p["time"] for p in reg["field"]]
    if not times or len(set(times)) != len(times) or len(points) < 4:
        raise ValueError("Missing field times or later comparisons")
    if len({p[0] for p in points}) != len(points) // 2 or set(times) & {p[0] for p in points}:
        raise ValueError("Validation requires distinct later observations")
    # A first choice can be transient or span too little of the working
    # range. Verify a search using every relevant observation is affordable.
    relevant = [m for m in reg["menu"].values() if m["role"] in REQUIRED[reg["level"]]]
    if sum(m["cost"] for m in relevant) > reg["budget"] or len(relevant) + 2 > 10:
        raise ValueError("No guaranteed investigation within the public limits")
    labels = set()
    for route in all_routes(reg):
        if len(route) + 2 > 10 or sum(reg["menu"][k]["cost"] for k in route) > reg["budget"]:
            raise ValueError("Unreachable investigation")
        basis = solve(reg, reg["records"], list(route))
        if "hold" in basis.labels:
            raise ValueError("Unresolved interval on an offered route")
        if any(abs(abs(r["delta"]) - basis.radius - D("0.2")) <= TOLERANCE or
               abs(abs(r["delta"]) + basis.radius - D("0.2")) <= TOLERANCE for r in basis.rows):
            raise ValueError("Disposition is sensitive to reporting precision")
        for _, _, s, raw, ref in points:
            residual = abs(basis.anchors[s].convert(raw) - ref)
            if residual + TOLERANCE > RESIDUAL_LIMIT:
                raise ValueError("A calibrated route fails on a later observation")
        labels.add(tuple(basis.labels))
    if len(labels) != 1:
        raise ValueError("Missing evidence or different decisions across routes")
    return next(iter(labels))


def admitted_pair(level, family):
    if type(family) is not int or family < 0:
        raise ValueError("Choose a nonnegative family number")
    left, right = (make(level, 2 * family + i) for i in range(2))
    if left["opening"] != right["opening"] or station(left)["menu"] != station(right)["menu"]:
        raise ValueError("Twins must open identically")
    if admit(left) == admit(right):
        raise ValueError("These controls do not change a decision")
    return left, right


def _hold(reg, view, code):
    """A hold requires proof that every alternative for a needed measurement failed."""
    records = reg["records"]
    seen = view["seen"]
    needed = []
    for role in REQUIRED[reg["level"]]:
        names = by_role(reg, role)
        if names and not eligible({k: records[k] for k in names}, role):
            if all(k in seen and seen[k] == records[k] for k in names):
                needed.append(RECHECK[role])
    routes = list(all_routes(reg))
    if routes and (view["sheets"] or reg.get("direct_only")):
        inspected = all(seen.get(k) == records[k] for role in REQUIRED[reg["level"]]
                        for k in by_role(reg, role))
        if inspected and all("hold" in solve(reg, records, list(r)).labels for r in routes):
            needed.append("tighten")
    ok = isinstance(code, str) and code in needed
    explanation = []
    if ok and code == "tighten":
        cite = list(routes[0])
        result = solve(reg, seen, cite)
        explanation.extend(_explain(reg, result, cite))
        explanation.append("Every usable set of records leaves at least one time undecided. A report needs a decision for every time.")
    elif ok:
        role = next(k for k, value in RECHECK.items() if value == code)
        for key in by_role(reg, role):
            observation = seen[key]
            if role == "log":
                explanation.append(f"The team could not verify the location record “{key}”. Without it we cannot tell which thermometer was at each site.")
            else:
                explanation.append(f"In “{key}” at {observation['time']}, the instruments were still adjusting. Their readings could not establish a reliable correction.")
        explanation.append("You checked every available record of this type. None could be used.")
    if ok:
        explanation.append(NEXT[code])
    elif needed:
        explanation.append("The evidence is incomplete. Check which record was unusable or which range touched a limit. The request needs to address that problem.")
    else:
        explanation.append("The records you opened do not justify this request. Check every alternative "
                           "for the missing measurement. If the problem is precision, try all usable sets first.")
    return {"unresolved": bool(needed), "next_measurement": ok}, {
        "explanation": explanation, "future": []
    }


def _correction(cal, serial, raw):
    gain, intercept = map(number, cal[serial])
    if gain <= 0:
        raise ValueError("Calibration must increase with temperature")
    return (raw - intercept) / gain


def _valid_schema(report, count):
    if not isinstance(report, dict) or set(report) != REPORT_KEYS:
        return False
    if any(type(report[k]) is not list or len(report[k]) != count
           for k in ("maps", "decisions", "rows")):
        return False
    cal = report["cal"]
    if type(cal) is not dict or set(cal) != {"P", "Q"}:
        return False
    for values in cal.values():
        if type(values) is not list or len(values) != 2:
            return False
        gain, _ = map(number, values)
        # A one-millidegree measured span can occur under extreme opposing
        # errors. Even across 21.04 degrees it cannot imply a gain below 1e-5.
        if not D("0.00001") <= gain <= 10:
            return False
    for row in report["rows"]:
        if not isinstance(row, dict) or set(row) not in (COLUMNS, COLUMNS | {"low", "high"}):
            return False
        for value in row.values():
            number(value)
    return True


def _verify_future(case, cal):
    rows = []
    for time, site, serial, raw, ref in validation_points(case):
        corrected = _correction(cal, serial, raw)
        rows.append(dict(time=time, site=site, serial=serial, raw=float(raw),
                         corrected=float(corrected), reference=float(ref),
                         error=float(corrected - ref)))
    return rows


def _explain(reg, basis, cite):
    text = []
    for key in cite:
        record = reg["records"][key]
        if record["kind"] == "log":
            text.append(f"The record “{key}” shows which thermometer was at each site at each time.")
        else:
            probes = ", ".join(f"{s} at {x:.3f} °C" for s, x in record["raw"].items())
            text.append(f"At {record['time']}, the record “{key}” shows {probes}. "
                        f"The reference thermometer read {record['ref']:.3f} °C.")
    for obs, m, row, label in zip(reg["field"], basis.maps, basis.rows, basis.labels, strict=True):
        delta = row["delta"]
        lo, hi = delta - basis.radius, delta + basis.radius
        # Preserve the distinction between touching a limit and clearing it.
        digits = 9 if min(abs(abs(x) - D("0.200")) for x in (lo, hi)) < D("0.0005") else 4
        text.append(f"{obs['time']} · {m[0]} at A, {m[1]} at B. After correction, "
                    f"the plaza (B) measured {row['B']:.{digits}f} °C and Site A measured {row['A']:.{digits}f} °C. "
                    f"The difference (B minus A) is {delta:+.{digits}f} °C. "
                    f"Allowing for measurement error gives a range of {lo:+.{digits}f} to {hi:+.{digits}f} °C. {VERDICTS[label]}")
    return text


def _route_match_key(basis, report, cal):
    maps_mismatch = 0 if basis.maps == report["maps"] else 1
    cal_err = max(
        abs(_correction(cal, serial, x) - t)
        for serial, anchors in basis.anchors.items()
        for x, t in (anchors.points or [(D(13), D(13)), (D(34), D(34))])
    )
    est_err = max(
        abs(number(row[k]) - target[k])
        for row, target in zip(report["rows"], basis.rows, strict=True)
        for k in ("A", "B", "delta")
    )
    return (
        maps_mismatch,
        0 if cal_err <= TOLERANCE else 1,
        0 if est_err <= TOLERANCE else 1,
        max(cal_err, est_err),
        cal_err + est_err,
    )


def assess(case, final_state, report):
    """Follow the citations back to the observation log. Later records test transfer only."""
    reg = station(case)
    if isinstance(report, dict) and set(report) == {"hold"}:
        return _hold(reg, final_state, report["hold"])
    checks = dict(complete=False, evidence=False, deployment=False, calibration=False,
                  estimates=False, uncertainty=False, decisions=False, later_readings=False)
    details = dict(explanation=[], future=[])
    try:
        if not _valid_schema(report, len(reg["field"])):
            details["explanation"].append("The report is missing or has invalid fields. Include the sources, thermometer locations, corrections, readings and decisions.")
            return checks, details
        checks["complete"] = True
        cal = report["cal"]
        later = _verify_future(case, cal)
        details["future"] = later
        checks["later_readings"] = len(later) >= 4 and all(
            abs(x["error"]) <= float(RESIDUAL_LIMIT) for x in later)
        seen = final_state["seen"]
        cite = report["cite"]
        if reg["field"] != final_state["field"]:
            raise ValueError("Field record mismatch")
        try:
            basis = solve(reg, seen, cite)
            if any(seen[k] != reg["records"][k] for k in cite):
                raise ValueError("Observation provenance mismatch")
            checks["evidence"] = True
        except (IndexError, KeyError, TypeError, ValueError):
            # A false citation always fails. When enough real observations exist,
            # still distinguish an accurate calculation from an unsupported one.
            details["explanation"].append(
                "The report must name one usable record you opened for each required check. "
                "A correct calculation alone cannot show which records you used."
            )
            opened = [list(route) for route in all_routes(reg)
                      if all(seen.get(k) == reg["records"][k] for k in route)]
            if not opened:
                return checks, details
            candidates = [(route, solve(reg, seen, route)) for route in opened]
            cite, basis = min(candidates, key=lambda item: _route_match_key(item[1], report, cal))
            details["explanation"].append("The lab checked the calculations separately using records you opened. Correct numbers cannot make up for a missing source.")
        checks["deployment"] = basis.maps == report["maps"]
        checks["calibration"] = all(
            abs(_correction(cal, serial, x) - t) <= TOLERANCE
            for serial, anchors in basis.anchors.items()
            for x, t in (anchors.points or [(D(13), D(13)), (D(34), D(34))])
        )
        if reg["level"] != "hard":
            checks["calibration"] &= all(gain == 1 for gain, _ in cal.values())
        rows = report["rows"]
        checks["estimates"] = all(
            abs(number(row[k]) - target[k]) <= TOLERANCE
            for row, target in zip(rows, basis.rows, strict=True) for k in ("A", "B", "delta")
        )
        checks["estimates"] &= all(
            abs(_correction(cal, serial, number(obs[site])) - number(row[site])) <= TOLERANCE
            for row, obs, mount in zip(rows, reg["field"], basis.maps, strict=True)
            for site, serial in zip("AB", mount, strict=True)
        )
        checks["estimates"] &= all(
            abs(number(row["B"]) - number(row["A"]) - number(row["delta"])) <= TOLERANCE
            for row in rows
        )
        checks["uncertainty"] = all(
            number(r["bound"]) == basis.radius and
            ("low" not in r or (
                abs(number(r["low"]) - (number(r["delta"]) - basis.radius)) <= TOLERANCE and
                abs(number(r["high"]) - (number(r["delta"]) + basis.radius)) <= TOLERANCE))
            for r in rows
        )
        checks["decisions"] = ("hold" not in basis.labels and
                               report["decisions"] == basis.labels ==
                               [decision(r["delta"], r["bound"]) for r in rows])
        details["explanation"].extend(_explain(reg, basis, cite))
    except (ArithmeticError, IndexError, KeyError, TypeError, ValueError):
        details["explanation"].append("Check the record names, status, units and thermometer locations. On hard, each thermometer’s field readings must fall between its own low and high bath readings, including the endpoints.")
    return checks, details
