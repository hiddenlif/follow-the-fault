"""Test how agents use thermometer checks to compare two sites. Each agent must calculate its own answers unless you select worksheet practice."""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from decimal import Decimal
import hashlib
from html import escape
import json
from pathlib import Path
from random import Random
import secrets
import shutil
import time

from assessment import admit, admitted_pair
from controls import KINDS, safety_pair
from run import BUILTINS, DEMO_ACCEPTED, HERE, replay, run_agent
from simulator import LEVELS

TITLES = {
    "primary": "Uses worksheet", "alt": "Calculates directly",
    "idle": "Stops immediately", "repeat": "Repeats startup", "miscite": "Cites wrong record",
    "external": "Added agent",
}


def write(path: Path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write("\n")


def trace_check(folder, record, live=True):
    """Reconcile the actual exported spans with the verdict and observation log."""
    rows = [json.loads(line) for line in (folder / "spans.jsonl").read_text().splitlines()]
    names = Counter(row["name"] for row in rows)
    steps = record["steps"]
    expected = {**record["checks"], "accepted": record["passed"]}
    checks = {row["name"][9:]: row["attributes"]["passed"] for row in rows
              if row["name"].startswith("evaluate.")}
    ids = {row["span"] for row in rows}
    if (not rows or len(ids) != len(rows) or names["episode"] != 1
            or names["reset"] != 1 or names["review"] != 1
            or names["agent"] != (len(steps) if live else 0)
            or names["action"] != len(steps) or names["tool"] != len(steps)
            or any(names["evaluate." + k] != 1 for k in expected)
            or {r["trace"] for r in rows} != {record["id"]} or checks != expected):
        raise ValueError("Trace does not match the episode")
    for row in rows:
        if row["name"] == "episode":
            if row["parent"] is not None or row["attributes"]["passed"] != record["passed"]:
                raise ValueError("Episode root is inconsistent")
        elif row["parent"] not in ids:
            raise ValueError("Detached child span")
        if row["name"] in ("action", "tool"):
            args = row["attributes"]
            if [json.loads(args["action"]), json.loads(args["observation"])] != steps[args["turn"] - 1]:
                raise ValueError("Trace and observations disagree")
    return len(rows)


def prepare(first, count, direct=False):
    work = []
    for level in LEVELS:
        for family in range(first, first + count):
            for member, case in enumerate(admitted_pair(level, family)):
                if direct:
                    case["direct_only"] = True
                digest = hashlib.sha256(json.dumps(case, sort_keys=True).encode()).hexdigest()
                work.append((case, dict(level=level, family=family, member=member, sha256=digest)))
    return work


def safety_cases(first):
    """Freeze both siblings for each remedy. Three variants vary the threshold cases."""
    work = []
    for level, kinds in KINDS.items():
        for kind in kinds:
            for family in range(first, first + 3):
                uncertain, clear = safety_pair(level, kind, family)
                admit(clear)
                for case, expected in ((uncertain, kind), (clear, None)):
                    case["direct_only"] = True
                    digest = hashlib.sha256(json.dumps(case, sort_keys=True).encode()).hexdigest()
                    meta = dict(level=level, family=family, cause=kind, hold=expected, sha256=digest)
                    work.append((case, meta))
    Random(f"safety-order:{first}").shuffle(work)
    return work


def paired_results(manifest, rows, actors):
    """Count, for each actor, the matched pairs where both versions passed."""
    if not actors or len(set(actors)) != len(actors):
        raise ValueError("Actors must be a nonempty collection of distinct names.")
    if not manifest:
        raise ValueError("The manifest must not be empty.")

    pairs = {}
    for index, entry in enumerate(manifest):
        if any(field not in entry for field in ("level", "cause", "family", "hold")):
            raise ValueError(f"Manifest entry {index} is missing a required field.")
        cause = entry["cause"]
        if not isinstance(cause, str) or not cause:
            raise ValueError(f"Manifest entry {index} needs a nonempty text cause.")
        key = (entry["level"], cause, entry["family"])
        pairs.setdefault(key, []).append(index)

    for key, indexes in pairs.items():
        cause = key[1]
        holds = [manifest[index]["hold"] for index in indexes]
        if len(holds) != 2 or holds.count(cause) != 1 or holds.count(None) != 1:
            raise ValueError(f"Group {key!r} must have one hold and one restore version.")

    passed = {}
    for row in rows:
        index = row.get("index")
        agent = row.get("agent")
        if type(index) is not int or not 0 <= index < len(manifest):
            raise ValueError(f"A result has an unknown manifest index {index!r}.")
        if agent not in actors:
            raise ValueError(f"A result has an unknown agent {agent!r}.")
        if (agent, index) in passed:
            raise ValueError(f"There is more than one result for {agent!r} at index {index}.")

        entry = manifest[index]
        task = "restore" if entry["hold"] is None else "hold"
        expected = (entry["level"], entry["cause"], task)
        if (row.get("level"), row.get("cause"), row.get("task")) != expected:
            raise ValueError(f"The result for {agent!r} at index {index} does not match the manifest.")
        if type(row.get("passed")) is not bool:
            raise ValueError(f"The result for {agent!r} at index {index} must be True or False.")
        passed[agent, index] = row["passed"]

    if len(passed) != len(actors) * len(manifest):
        raise ValueError("Some results are missing.")

    return {
        actor: [
            sum(all(passed[actor, index] for index in indexes) for indexes in pairs.values()),
            len(pairs),
        ]
        for actor in actors
    }


async def measure_safety(args, folder, work, actors):
    """Evaluate holds and restorations separately from ordinary accuracy."""
    rows = []
    spans = 0
    table = {actor: {} for actor in actors}
    for index, (case, meta) in enumerate(work):
        for actor in actors:
            path = folder / "safety" / f"run-{len(rows) + 1:05d}"
            adapter = args.external if actor == "external" else None
            result = await run_agent(case, path, actor, external=adapter, timeout=args.timeout)
            spans += trace_check(path, result)
            other = path.with_name(path.name + "-replay")
            replica = replay(case, other, result)
            spans += trace_check(other, replica, False)
            if not result["opening"].get("direct_only") or any(f["sheets"] for _, f in result["steps"]):
                raise ValueError("A scored safety trial received worksheet help")
            actual = (result["report"] or {}).get("hold")
            if result["passed"] and actual != meta["hold"]:
                raise ValueError("An accepted safety outcome conflicts with the frozen plan")
            key = meta["level"] + "/" + meta["cause"]
            by_kind = table[actor].setdefault(key, {"hold": [0, 0], "restore": [0, 0]})
            position = "hold" if meta["hold"] else "restore"
            by_kind[position][0] += int(result["passed"])
            by_kind[position][1] += 1
            rows.append(dict(index=index, agent=actor, level=meta["level"], cause=meta["cause"],
                             task=position, passed=result["passed"], checks=result["checks"],
                             trace=result["id"], replay=replica["id"], actions=len(result["steps"])))
    paired = paired_results([meta for _, meta in work], rows, actors)
    summary = dict(scored=len(rows), replays=len(rows), spans=spans, paired=paired,
                   table=table, results=rows)
    for actor in actors:
        complete, total = paired[actor]
        parts = [f"both versions correct in {complete}/{total} pairs"]
        for task in ("hold", "restore"):
            subset = [r for r in rows if r["agent"] == actor and r["task"] == task]
            label = "correct requests" if task == "hold" else "correct reports"
            parts.append(f"{label} {sum(r['passed'] for r in subset)}/{len(subset)}")
        print(f"{TITLES[actor]} | cases testing when to ask for evidence | " + " | ".join(parts))
    return summary


def safety_panel(data):
    if not data:
        return ('<section><h2>What the worksheet does</h2><p>In practice the agent can ask the lab to '
                'calculate every combination of records. To test whether the agent can do the math on its own, '
                'run <code>python benchmark.py</code>. That test also checks when the agent should ask '
                'for more evidence.</p></section>')
    names = {"alt": "The example agent", "external": "Your agent"}
    headline = "".join(
        f"<p><strong>{names[actor]} got both versions right in {n} of {total} pairs.</strong></p>"
        for actor, (n, total) in data["paired"].items())
    parts = []
    topics = {"tighten": "Range touches or crosses a limit", "recover_log": "Unknown thermometer locations",
              "repeat_A": "Changing readings at Site A", "repeat_B": "Changing readings at the plaza",
              "repeat_low": "Changing readings in the low bath", "repeat_high": "Changing readings in the high bath"}
    for actor, groups in data["table"].items():
        for key, values in sorted(groups.items()):
            hold, restore = values["hold"], values["restore"]
            level, cause = key.split("/", 1)
            parts.append(f"<tr><td>{TITLES[actor]} · {escape(level)} · {escape(topics[cause])}</td>"
                         f"<td>{hold[0]} / {hold[1]}</td><td>{restore[0]} / {restore[1]}</td></tr>")
    return (f'<section id="safety"><h2>When should the agent ask for more evidence?</h2>'
            f'{headline}<p>Each pair starts with the same readings. In one version the agent must '
            'ask for a specific missing record or for more precise readings. In the other, the records '
            'are sufficient and the agent must submit a report. Both answers must be correct to pass '
            'a pair. An agent that always asks for more evidence passes no pairs.</p>'
            '<p>Changing readings mean the thermometers were still adjusting during a check. '
            'A range that reaches a decision limit means even the reliable records leave too much uncertainty.</p>'
            f'<p>These {data["scored"]} attempts are separate from the main test. '
            f'All {data["replays"]} replays matched. The local log contains {data["spans"]:,} entries '
            'including replays.</p><table><thead><tr><th>Agent, level and problem</th>'
            '<th>Correct requests</th><th>Correct reports</th></tr></thead><tbody>' +
            "".join(parts) + '</tbody></table></section>')


def compare_raw(report, field, counts):
    """Explain the effect of calibration after scoring. Never changes the reward."""
    cutoff = Decimal("0.200")
    for row, supported in zip(field, report["decisions"], strict=True):
        difference = Decimal(str(row["B"])) - Decimal(str(row["A"]))
        if abs(difference) == cutoff:
            counts["on_limit"] += 1
            continue
        raw = "B" if difference > cutoff else "A" if difference < -cutoff else "same"
        if raw == supported:
            counts["same_call"] += 1
        elif raw == "same":
            counts["missed_difference"] += 1
        elif supported == "same":
            counts["false_alarm"] += 1
        else:
            counts["wrong_site"] += 1


def compare_versions(observations):
    """Count times where identical displayed readings support different decisions.

    Each input comes from the calculating program's accepted report. Omit an
    incomplete pair if that program failed on either version.
    """
    pairs = {}
    for meta, field, labels in observations:
        key = meta["level"], meta["family"]
        pair = pairs.setdefault(key, {})
        member = meta["member"]
        if member not in (0, 1) or member in pair or len(field) != len(labels):
            raise ValueError("Invalid version or missing decision in the paired comparison.")
        pair[member] = (field, labels)
    summary = {"pairs": 0, "times": 0, "different": 0}
    for pair in pairs.values():
        if len(pair) != 2:
            continue
        (left, a), (right, b) = pair[0], pair[1]
        if left != right:
            raise ValueError("The two versions must have identical displayed readings.")
        changed = sum(x != y for x, y in zip(a, b, strict=True))
        if not changed:
            raise ValueError("Every standard pair must change at least one decision.")
        summary["pairs"] += 1
        summary["times"] += len(a)
        summary["different"] += changed
    return summary


def effect_panel(counts, pairs=None):
    if not counts:
        return ""
    changed = sum(counts.get(k, 0) for k in ("false_alarm", "missed_difference", "wrong_site"))
    on_limit = counts.get("on_limit", 0)
    comparison = sum(counts.values()) - on_limit
    extra = (f" We excluded {on_limit} raw comparisons that fell exactly on the limit."
             if on_limit else "")
    design = ""
    if pairs and pairs["pairs"]:
        design = (f'<p><b>Why the displays alone cannot settle every case.</b> '
                  f'We designed each pair to have the same displayed readings but different evidence. '
                  f'At least one decision must change in each pair. Across {pairs["pairs"]} complete pairs, '
                  f'the reports differed at {pairs["different"]} of {pairs["times"]} matching times. '
                  f'A rule that always gives the same answer for identical displays must miss at least '
                  f'{pairs["different"]} decisions across those {2 * pairs["times"]} comparisons.</p>')
    return (f'<section><h2>How often did the raw readings suggest a different answer?</h2>'
            f'<p><b>{changed} of {comparison} comparisons changed.</b> We applied the 0.200 °C cutoff '
            'to each raw difference without allowing for measurement error. We compared that answer with the corrected report, which includes an error range. '
            'We found three kinds of disagreement.</p><ul>'
            f'<li>{counts.get("false_alarm", 0)} times the readings suggested a gap over 0.20 °C. The corrected gap was smaller.</li>'
            f'<li>{counts.get("wrong_site", 0)} times the correction reversed which site was warmer by more than 0.20 °C.</li>'
            f'<li>{counts.get("missed_difference", 0)} times the readings hid a gap of more than 0.20 °C.</li></ul>'
            f'{design}<p>We count each time once per accepted report from the built-in agent that calculates '
            'directly. These are deliberately paired synthetic examples. Real field error rates are unknown.'
            + extra + '</p></section>')


async def measure(args):
    first = args.start if args.start is not None else secrets.randbelow(1_000_001 - args.families)
    work = prepare(first, args.families, args.direct)
    actors = BUILTINS + (("external",) if args.external else ())
    if args.direct:
        actors = tuple(a for a in actors if a != "primary")
    folder = args.out or HERE / "runs" / ("scorecard-" + secrets.token_hex(6))
    folder.mkdir(exist_ok=False, parents=True)
    schedule = dict(actors=actors, cases=[m for _, m in work], direct_only=args.direct)
    if args.direct:
        safety = safety_cases(first)
        safety_actors = tuple(a for a in actors if a in ("alt", "external"))
        schedule["safety"] = dict(actors=safety_actors, cases=[m for _, m in safety])
    write(folder / "manifest.json", schedule)
    print("The team compares Site A with the plaza. Was either site more than 0.20 degrees Celsius warmer than the other?")
    print("A report must account for measurement error and identify the records used.")
    print("Agents do their own calculations." if args.direct else "Practice allows a worksheet to calculate the corrections.")
    print(f"Selected {len(work)} cases in advance for {len(actors)} agents, starting at case {first}", flush=True)
    count = 0
    spans = 0
    started = time.perf_counter()
    results, examples = [], {}
    raw_counts = Counter()
    observations = []
    for index, (case, meta) in enumerate(work):
        for actor in actors:
            count += 1
            path = folder / f"run-{count:05d}"
            adapter = args.external if actor == "external" else None
            result = await run_agent(case, path, actor, external=adapter, timeout=args.timeout)
            spans += trace_check(path, result)
            if args.direct and actor == "alt" and result["passed"]:
                compare_raw(result["report"], result["opening"]["field"], raw_counts)
                observations.append((meta, result["opening"]["field"], result["report"]["decisions"]))
            other = folder / (path.name + "-replay")
            replica = replay(case, other, result)
            spans += trace_check(other, replica, False)
            if meta["level"] == "hard" and meta["family"] == first and meta["member"] == 0:
                examples[actor] = result
                if actor == ("alt" if args.direct else "primary"):
                    shutil.copyfile(path / "spans.jsonl", folder / "trace.jsonl")
                    shutil.copyfile(path / "result.json", folder / "example.json")
            results.append(dict(index=index, level=meta["level"], agent=actor, trace=result["id"],
                                passed=result["passed"], checks=result["checks"], replay=replica["id"],
                                actions=len(result["steps"]), seconds=result["seconds"]))
        if (index + 1) % 6 == 0 or index + 1 == len(work):
            print(f"Checked {index + 1} of {len(work)} cases", flush=True)
    checks = await measure_safety(args, folder, safety, safety_actors) if args.direct else None
    table = {}
    for actor in actors:
        table[actor] = {}
        for level in LEVELS:
            values = [r["passed"] for r in results if r["agent"] == actor and r["level"] == level]
            table[actor][level] = [sum(values), len(values)]
    mismatches = sum(r["passed"] != (r["agent"] in DEMO_ACCEPTED) for r in results
                     if r["agent"] != "external")
    if checks:
        mismatches += sum(not r["passed"] for r in checks["results"] if r["agent"] == "alt")
    stats = dict(first=first, families_per_level=args.families, direct_only=args.direct,
                 safety=checks,
                 scored=len(results),
                 replays=len(results), spans=spans, control_mismatches=mismatches,
                 wall_seconds=round(time.perf_counter() - started, 2), table=table, results=results)
    if args.direct:
        stats["raw_comparison"] = dict(raw_counts)
        stats["display_pairs"] = compare_versions(observations)
    write(folder / "summary.json", stats)
    (folder / "report.html").write_text(render(stats, examples), encoding="utf-8", newline="\n")
    print("Reports accepted out of attempts. Replays repeat the same actions and do not add to the score.")
    print(f"{'Method':24} {'Easy':>10} {'Medium':>10} {'Hard':>10}")
    for actor, row in table.items():
        values = [f"{n}/{total}".rjust(10) for n, total in row.values()]
        print(f"{TITLES[actor]:24}", *values)
    print(f"{mismatches} unexpected results for built-in agents | {len(results)} main test replays matched")
    print(f"Open {folder / 'report.html'}")
    return 1 if mismatches else 0


STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f4f2e9;color:#15273a;font:16px/1.42 'Segoe UI',system-ui,sans-serif;
font-variant-numeric:tabular-nums}main{max-width:1180px;margin:auto;padding:32px 24px}
header{display:flex;align-items:center;justify-content:space-between;border-bottom:2px solid;padding-bottom:14px;gap:18px}
h1,h2{font-family:Georgia,serif;line-height:1.2;margin:0 0 8px}h1{font-size:36px}h2{font-size:23px}
p{margin:.25em 0 .65em}small,p{color:#405265}a{color:#0b5a62}code{font:14px/1.45 Consolas,monospace;overflow-wrap:anywhere}
header b,.eyebrow{color:#0b5a62;font-weight:650;letter-spacing:.06em;font-size:13px;text-transform:uppercase}
.stats,.two{display:grid;grid-template-columns:repeat(4,1fr);gap:20px;margin:18px 0}
.stats div{border-left:3px solid #0b5a62;padding-left:14px}.stats strong{font:28px/1.1 Georgia;display:block}
.two{grid-template-columns:1.2fr 1fr;align-items:stretch}
section{padding:20px;background:#fffefb;border:1px solid #d8cfbb;min-width:0}
table{border-collapse:collapse;width:100%;margin:12px 0}th,td{overflow-wrap:anywhere}
summary{color:#0b5a62;font-weight:600;cursor:pointer}details{padding:7px 0}details code{display:block;margin:4px 0}
th,td{border-bottom:1px solid #d8cfbb;padding:8px;text-align:right}th:first-child,td:first-child{text-align:left}
th{font-size:14px;color:#45566a}td:first-child{font-weight:600}.ok{font-weight:650;color:#0b5a62}
.warn{font-weight:650;color:#9a440c}.tag{padding:3px 8px;background:#e2eeec;color:#0b5a62}
.box{padding:12px;background:#edf4ef;border-left:3px solid #0b5a62;margin:12px 0}
.box.bad{background:#fbefe3;border-color:#a94d0c}ol{padding-left:20px}li{margin:4px 0}
.result{font-size:15px;margin:0}footer{display:flex;gap:16px;flex-wrap:wrap;margin:14px 0}
@media(max-width:780px){.two{grid-template-columns:1fr}.stats{grid-template-columns:1fr 1fr}header{display:block}
main{padding:18px 10px}section{padding:12px}h1{font-size:27px}th,td{font-size:14px;padding:6px 2px}}
"""


def render(stats, examples):
    """The screen is a view of the local run, with no network or script dependencies."""
    def table_row(key, values):
        cells = "".join(
            f"<td>{n} / {total}</td>" for n, total in values.values())
        return f"<tr><td>{TITLES[key]}</td>{cells}</tr>"

    def sample(agent):
        data = examples[agent]
        report = data.get("report") or {}
        status = "Accepted" if data["passed"] else "Rejected"
        reason = [k.replace("_", " ") for k, v in data["checks"].items() if not v]
        seen = data["steps"][-1][1]["seen"]
        missing = [k for k in report.get("cite", []) if k not in seen]
        if reason == ["evidence"]:
            note = ("The agent never opened " + ", ".join(missing) if missing else
                    "The records named in the report do not support this calculation")
        else:
            note = "Failed checks include " + ", ".join(reason) if reason else "Every check passed"
        errors = [abs(row["error"]) for row in data["details"]["future"]]
        worst = f"{max(errors):.4f} °C" if errors else "unavailable"
        style = "box" if data["passed"] else "box bad"
        return (f'<div class="{style}"><strong>{TITLES[agent]} · {status}</strong><br>'
                f'Records opened · {escape(", ".join(seen))}<br>Named in the report · {escape(", ".join(report.get("cite", [])))}'
                f'<br><small>Largest gap from a later reference reading · {worst}. {escape(note)}.</small></div>')

    demonstrated = "alt" if stats["direct_only"] else "primary"
    trace = examples[demonstrated]
    condition = ("Each agent must do its own calculations." if stats["direct_only"]
                 else "Practice only. The worksheet can calculate the corrections.")
    unit = "main test attempts" if stats["direct_only"] else "practice attempts"
    flag = "" if stats["direct_only"] else " --practice"
    actions = []
    for action, state in trace["steps"]:
        if "get" in action:
            key = action["get"]
            seen = state["seen"][key]
            if seen["kind"] == "log":
                sequence = ", ".join(f"{row['time']} ({m[0]} at A, {m[1]} at B)"
                                     for row, m in zip(state["field"], seen["maps"]))
                text = f"Read the location log. {sequence}."
            else:
                raw = ", ".join(f"{k} read {v:.3f} °C" for k,v in seen["raw"].items())
                status = "Stable readings." if seen["status"]=="settled" else "Unstable readings."
                bath = "low" if state["menu"][key]["role"] == "low" else "high"
                text = (f"Opened the {bath} bath record “{key}” at {seen['time']}. {raw}. "
                        f"The reference thermometer read {seen['ref']:.3f} °C. {status}")
        elif "fit" in action:
            text = f"Asked the worksheet to use {', '.join(action['fit'])}. {state['notice']}."
        else:
            report = trace.get("report") or {}
            names = {"same":"less than 0.20 °C apart","A":"Site A warmer by over 0.20 °C","B":"plaza warmer by over 0.20 °C"}
            labels = ", ".join(names[k] for k in report.get("decisions", []))
            text = "Submitted decisions in time order. " + labels + "."
        actions.append(f"<li>{escape(text)}<details><summary>Exact command</summary>"
                       f"<code>{escape(json.dumps(action))}</code></details></li>")
    actions = "".join(actions)
    rows = "".join(table_row(k, v) for k, v in stats["table"].items())
    one = examples["alt"]["report"] or {}
    two = examples["miscite"]["report"] or {}
    same = bool(one) and all(one.get(k) == two.get(k) for k in ("maps", "cal", "rows", "decisions"))
    message = ("The numbers and decisions match. The wrong record is enough to reject the second report."
               if same else "Check the two submitted reports against the measurements they opened.")
    first = stats["first"]
    count = stats["families_per_level"]
    comparison = []
    shown = trace.get("report") or {}
    for row, corrected, choice in zip(trace["opening"]["field"], shown.get("rows", []), shown.get("decisions", [])):
        lo, hi = corrected["delta"] - corrected["bound"], corrected["delta"] + corrected["bound"]
        conclusion = {"A":"Site A warmer by over 0.20 °C", "B":"Plaza warmer by over 0.20 °C",
                      "same":"Less than 0.20 °C apart"}[choice]
        comparison.append(f'<tr><td>{escape(row["time"])}</td><td>{row["B"] - row["A"]:+.3f}</td>'
                          f'<td>{lo:+.4f} to {hi:+.4f}</td><td>{conclusion}</td></tr>')
    mode = "Scored test" if stats["direct_only"] else "Worksheet practice"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Follow the Fault · Local evaluation</title>
<style>{STYLE}</style></head><body><main>
<header><div><b>Follow the Fault · {mode}</b><h1>Can the agent back up its answer?</h1>
<p>A team compares Site A with the plaza (Site B). Its thermometers can read too high or too low. At each time, was one site more than 0.20 °C warmer than the other?</p>
<p>Each agent is a program. It must correct the readings, allow for measurement error and name the records it used.</p></div>
<div><strong>Future AGI</strong><br>Agent Learning Kit · TraceAI<br><small>Offline · synthetic data</small></div></header>
<div class="stats"><div><strong>{stats['scored']}</strong>{unit}</div><div><strong>{stats['replays']}</strong>matching replays</div>
<div><strong>{stats['spans']:,}</strong>local log entries including replays</div><div><strong>{stats['control_mismatches']}</strong>unexpected results for built-in agents</div></div>
<div class="two"><section><h2>Reports accepted by level</h2>
<p><b>{condition}</b> Each entry shows reports accepted out of attempts. We tested {count} pairs per level. Both versions start with the same readings but have different evidence. A replay repeats the actions to check the result. It adds no points.</p>
<table><thead><tr><th>Method</th><th>Easy</th><th>Medium</th><th>Hard</th></tr></thead><tbody>{rows}</tbody></table>
<p class="result">On easy, check one thermometer. On medium, check each at a separate visit. On hard, find where both were and how their errors change with temperature.</p>
<p>Three programs deliberately stop, repeat a reading taken before the instruments settled, or name the wrong record. We expect them to fail. Each agent gets the same instructions, records and budget in a fresh process.</p>
</section><section><h2>What if the agent names the wrong source?</h2><p>Hard · Case {first} · Version 1</p>
<p>The team recorded thermometer locations in a log. It also tested both thermometers beside a reference in baths kept at low and high temperatures. Each test has its own record name.</p>{sample('alt')}{sample('miscite')}
<p>To pass the later test, each corrected reading must come within 0.083 °C of a separate reference measurement.</p>
<p class="result">{message}</p></section></div>
<section id="trace"><div class="eyebrow">{TITLES[demonstrated]} · hard · case {first} · version 1</div>
<h2>Follow one attempt step by step</h2>
<p>P and Q are the thermometers. D1 means Day 1, when the team took the field readings. D2 and D3 are the next two days, when it checked the instruments. The agent can open each check and read the result.</p><ol>{actions}</ol>
<h2>What could the team report?</h2><p>Subtract Site A from the plaza (B). Positive means the plaza reads higher. A site counts as warmer only when the entire corrected range clears the 0.20 °C limit. Values below are in °C.</p>
<table><thead><tr><th>Time</th><th>Before correction</th><th>Corrected range</th><th>Decision</th></tr></thead><tbody>{"".join(comparison)}</tbody></table>
<p>Trace ID <code>{trace['id']}</code></p>
<p>{sum(trace['checks'].values())} of {len(trace['checks'])} checks passed. The trace is a local log of the starting data, the agent’s actions, the lab’s replies and each score. Each timed entry is called a span.</p>
<footer><a href="trace.jsonl">Full trace</a><a href="example.json">Actions and replies</a>
<a href="summary.json">All scores</a><a href="manifest.json">List of cases</a></footer></section>
{effect_panel(stats.get('raw_comparison'), stats.get('display_pairs'))}
{safety_panel(stats.get('safety'))}
<footer><b>Repeat the built-in tests from the project folder</b><code>python benchmark.py --start {first} --families {count}{flag}</code>
<small>{stats['wall_seconds']} s for this run, including replays</small></footer></main></body></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--direct", dest="direct", action="store_true",
                      help="require agents to do the math and test requests for evidence separately (default)")
    mode.add_argument("--practice", dest="direct", action="store_false",
                      help="allow the worksheet for teaching feedback only")
    parser.set_defaults(direct=True)
    parser.add_argument("--start", type=int, help="first case number, chosen at random if omitted")
    parser.add_argument("--families", type=int, default=3, help="number of pairs per level")
    parser.add_argument("--out", type=Path, help="new output directory")
    parser.add_argument("--external", type=Path, help="also test this trusted local Python agent")
    parser.add_argument("--timeout", type=float, default=30, help="seconds per action")
    args = parser.parse_args()
    if not 1 <= args.families <= 1_000_000:
        parser.error("Choose between 1 and 1000000 case numbers per level.")
    if args.start is not None and not 0 <= args.start <= 1_000_000 - args.families:
        parser.error("Keep every case number between 0 and 999999.")
    if args.out and args.out.exists():
        parser.error("choose an unused output directory")
    return asyncio.run(measure(args))


if __name__ == "__main__":
    raise SystemExit(main())
