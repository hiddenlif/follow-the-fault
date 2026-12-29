"""Test what goes wrong when a program accepts the first record, ignores measurement error,
uses the same error allowance at every level or always asks for more evidence.

Each comparison changes one decision rule. These are deterministic diagnostics,
separate from the process-isolated benchmark and from any model evaluation.
"""
import argparse
import asyncio
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import secrets

from actor import NEEDS, primary
from alk_local import AgentResponse, AgentWrapper, Session
from assessment import admit, admitted_pair
from benchmark import measure_safety, paired_results, prepare, safety_cases, trace_check, write
from controls import safety_pair
from measurements import all_routes
from station import station
from run import replay
from simulator import LEVELS

HERE = Path(__file__).resolve().parent


def request_only(frame):
    """Open every non-startup record, then always hold and never report."""
    menu = frame["menu"]
    seen = frame["seen"]
    statuses = {}

    for name, record in menu.items():
        role = record["role"]
        if role == "startup":
            continue
        if name not in seen:
            return {"get": name}
        statuses.setdefault(role, []).append(seen[name]["status"])

    for role, found in statuses.items():
        working_status = "verified" if role == "log" else "settled"
        if working_status not in found:
            return {"hold": "recover_log" if role == "log" else f"repeat_{role}"}

    return {"hold": "tighten"}


def choose(frame, rule):
    """Change a single assumption while retaining the worksheet and real evidence."""
    if rule == "requests":
        return request_only(frame)
    if rule == "first":
        names = [next(n for n, m in frame["menu"].items() if m["role"] == r)
                 for r in NEEDS[frame["level"]]]
        for name in names:
            if name not in frame["seen"]:
                return {"get": name}
        if not frame["sheets"]:
            return {"stop": True} if frame["notice"] else {"fit": names}
    if rule in ("point", "uniform"):
        half = Decimal(0) if rule == "point" else Decimal("0.126")
        # Alter the policy's private copy only. The evaluator retains the
        # original worksheet. A point exactly on the boundary still waits.
        for sheet in frame["sheets"]:
            for row in sheet["rows"]:
                d = Decimal(str(row["delta"]))
                row.update(low=float(d - half), high=float(d + half))
    return primary(frame)


class Probe(AgentWrapper):
    def __init__(self, rule):
        super().__init__()
        self.rule = rule

    async def call(self, request):
        frame = json.loads(request.messages[-1]["content"])
        return AgentResponse(content=json.dumps(choose(frame, self.rule)))


def cases():
    for level in LEVELS:
        for family in range(686220, 686232):
            for case in admitted_pair(level, family):
                yield "archive", case, ("full", "first")
        for family in range(24):
            uncertain, resolvable = safety_pair(level, "tighten", family)
            admit(resolvable)
            for group, case in (("unresolved", uncertain), ("clear", resolvable)):
                yield group, case, ("full", "point", "uniform")


async def request_test(folder):
    """Show why correct requests alone cannot establish good judgment."""
    main = prepare(584600, 12, direct=True)
    safety = safety_cases(584600)
    plan = [m for _, m in main + safety]
    write(folder / "request-plan.json", plan)
    counts = {name: [0, 0] for name in ("standard", "hold", "restore")}
    rows, spans = [], 0
    for i, (case, meta) in enumerate(main + safety):
        place = folder / f"request-{i:03d}"
        session = Session(case, place, "requests")
        try:
            record = await session.play(Probe("requests"))
        finally:
            session.close()
        spans += trace_check(place, record)
        other = place.with_name(place.name + "-replay")
        spans += trace_check(other, replay(case, other, record), live=False)
        task = "standard"
        if i >= len(main):
            task = "hold" if meta["hold"] else "restore"
            rows.append(dict(index=i - len(main), agent="requests", level=meta["level"],
                             cause=meta["cause"], task=task, passed=record["passed"]))
        counts[task][0] += int(record["passed"])
        counts[task][1] += 1
    both = paired_results([m for _, m in safety], rows, ("requests",))["requests"]
    passed, total = both
    print(f"Always asks for evidence | both versions correct in {passed}/{total} pairs")
    return dict(scored=len(plan), replays=len(plan), spans=spans, results=counts, paired=both,
                plan_sha256=sha256((folder / "request-plan.json").read_bytes()).hexdigest())


async def paired_controls(folder):
    """Try the three deliberately flawed programs on both versions of the 27 pairs."""
    actors = ("idle", "repeat", "miscite")
    work = safety_cases(584600)
    plan = {"actors": actors, "cases": [meta for _, meta in work]}
    path = folder / "control-plan.json"
    write(path, plan)
    options = argparse.Namespace(external=None, timeout=30.0)
    evidence = await measure_safety(options, folder, work, actors)
    write(folder / "control-attempts.json", evidence)
    totals = {actor: {} for actor in actors}
    for actor in actors:
        for task in ("hold", "restore"):
            rows = [r for r in evidence["results"] if r["agent"] == actor and r["task"] == task]
            totals[actor][task] = [sum(r["passed"] for r in rows), len(rows)]
    return dict(scored=evidence["scored"], replays=evidence["replays"], spans=evidence["spans"],
                paired=evidence["paired"], results=totals, by_reason=evidence["table"],
                plan_sha256=sha256(path.read_bytes()).hexdigest())


async def run(folder):
    folder.mkdir(parents=True, exist_ok=False)
    plan = list(cases())
    frozen = json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()
    digest = sha256(frozen).hexdigest()
    write(folder / "plan.json", {"cases": len(plan), "sha256": digest})
    table, order = {}, {}
    spans = episodes = 0
    for group, case, rules in plan:
        level = case["opening"]["level"]
        section = table.setdefault(group, {}).setdefault(level, Counter())
        section["jobs"] += 1
        for method in rules:
            episodes += 1
            place = folder / f"probe-{episodes:04d}"
            session = Session(case, place, method)
            try:
                result = await session.play(Probe(method))
            finally:
                session.close()
            spans += trace_check(place, result)
            repeat = folder / (place.name + "-replay")
            spans += trace_check(repeat, replay(case, repeat, result), live=False)
            section[method] += int(result["passed"])
            if method == "first":
                # This diagnostic runs after the agent finishes. Separate jobs where
                # every record was usable from those with a bad record.
                options = list(all_routes(station(case)))
                all_usable = len(options) == (2 if level == "easy" else 4)
                bucket = "all_usable" if all_usable else "one_bad_record"
                counts = order.setdefault(level, {}).setdefault(bucket, [0, 0])
                counts[0] += int(result["passed"])
                counts[1] += 1
    requests = await request_test(folder)
    controls = await paired_controls(folder)
    stats = dict(cases=len(plan), sha256=digest, scored=episodes, replays=episodes,
                 spans=spans, accepted=table, first_choice=order, request_only=requests,
                 paired_controls=controls)
    write(folder / "probes.json", stats)
    print("These programs compared Site A and the plaza using synthetic temperature readings.")
    print("Each entry counts accepted attempts out of the jobs at that level.")
    print("Full follows all the rules. First keeps the first record of each type, even when it is unsuitable.")
    print("Point ignores measurement error when deciding. Uniform allows 0.126 degrees Celsius at every level.")
    print("Archive tests record selection. Unresolved cases need more evidence. Clear cases have enough for a report.")
    print("The separate control test repeats the 27 pairs with three deliberately flawed programs.")
    print("Hold means a request was needed. Restore means the evidence supported a report.")
    print(json.dumps(stats, indent=2))
    print(f"Saved actions, replies and scores in {folder}")
    ok = all(row["full"] == row["jobs"] for group in table.values() for row in group.values())
    ok &= all(row["first"] < row["jobs"] for row in table["archive"].values())
    ok &= all(row["point"] < row["jobs"] for row in table["unresolved"].values())
    ok &= all(table["clear"][level]["uniform"] == 0 for level in ("easy", "medium"))
    ok &= requests["paired"][0] == 0 and requests["results"]["standard"][0] == 0
    ok &= requests["results"]["restore"][0] == 0
    ok &= all(count == [0, 27] for count in controls["paired"].values())
    return 0 if ok else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="new output directory")
    args = parser.parse_args()
    dest = args.out or HERE / "runs" / ("probes-" + secrets.token_hex(6))
    raise SystemExit(asyncio.run(run(dest)))
