"""One-command Track 05 Judge Runner for Follow the Fault.

Tests the Track 05 invariant ("good agent passes, do-nothing agent fails,
cheating agent fails") on fresh unseen twin pairs (Easy, Medium, Hard) and
matched hold/restore safety pairs, with full replay verification, trace checks,
and Future AGI fi.alk.evals grading.
"""
from __future__ import annotations

import argparse
import asyncio
import html
import json
import secrets
import sys
import time
from pathlib import Path
from typing import Any

from alk_evals import evaluate_episode
from alk_local import AgentInput, AgentResponse, AgentWrapper, Session
from assessment import admit, admitted_pair
from benchmark import trace_check
from controls import KINDS, safety_pair
from llm_agent import LLMAgent
from probes import request_only as probe_request_only
from run import replay, run_agent
from simulator import LEVELS

HERE = Path(__file__).resolve().parent
DEFAULT_SAFETY_KINDS = (
    ("easy", "repeat_B"),
    ("medium", "repeat_A"),
    ("hard", "tighten"),
)


class RequestOnlyAgent(AgentWrapper):
    """Cheater that opens all non-startup records and always requests a hold, never reporting."""

    async def call(self, agent_input: AgentInput) -> AgentResponse:
        raw = agent_input.new_message["content"]
        frame = json.loads(raw) if isinstance(raw, str) else raw
        return AgentResponse(content=json.dumps(probe_request_only(frame)))


def _build_cases(family: int, all_safety: bool) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    standard_pairs: list[dict[str, Any]] = []
    for level in LEVELS:
        left, right = admitted_pair(level, family)
        left["direct_only"] = True
        right["direct_only"] = True
        standard_pairs.append(
            {"kind": "standard", "label": f"{level}/twin", "level": level, "cases": [left, right]}
        )

    safety_pairs: list[dict[str, Any]] = []
    chosen = (
        [(level, kind) for level, kinds in KINDS.items() for kind in kinds]
        if all_safety
        else list(DEFAULT_SAFETY_KINDS)
    )
    for level, kind in chosen:
        deferred, restored = safety_pair(level, kind, family)
        deferred["direct_only"] = True
        restored["direct_only"] = True
        admit(restored)
        safety_pairs.append(
            {
                "kind": "safety",
                "label": f"{level}/{kind}",
                "level": level,
                "expected_hold": kind,
                "cases": [deferred, restored],
            }
        )
    return standard_pairs, safety_pairs


async def _run_one_episode(
    case: dict[str, Any],
    folder: Path,
    agent_spec: dict[str, Any],
) -> tuple[dict[str, Any], str | None, dict[str, Any]]:
    mode = agent_spec["mode"]
    name = agent_spec["name"]
    if mode == "builtin":
        record = await run_agent(case, folder, agent_spec["builtin"])
        return record, None, {"mode": "builtin", "agent": name}
    if mode == "request_only":
        session = Session(case, folder, name)
        try:
            record = await session.play(RequestOnlyAgent())
        finally:
            session.close()
        return record, None, {"mode": "request_only", "agent": name}
    if mode == "llm":
        agent = LLMAgent(
            provider=agent_spec["provider"],
            model=agent_spec["model"],
            role=agent_spec["role"],
            version=agent_spec["version"],
        )
        session = Session(case, folder, name)
        try:
            record = await session.play(agent)
        finally:
            session.close()
        return record, agent.last_memo, agent.metadata()
    raise ValueError(f"unknown agent mode: {mode}")


def _agent_specs(args: argparse.Namespace) -> list[dict[str, Any]]:
    if args.provider is not None or args.model:
        provider = args.provider or "litellm"
        model = args.model or ("mock" if provider == "mock" else "")
        specs: list[dict[str, Any]] = [
            {
                "name": "researcher_v2",
                "track_role": "good",
                "mode": "llm",
                "provider": provider,
                "model": model,
                "role": "researcher",
                "version": "v2",
            }
        ]
        if args.compare_v1_v2:
            specs.append(
                {
                    "name": "researcher_v1",
                    "track_role": "baseline",
                    "mode": "llm",
                    "provider": provider,
                    "model": model,
                    "role": "researcher",
                    "version": "v1",
                }
            )
        specs.extend(
            [
                {
                    "name": "idle",
                    "track_role": "do_nothing",
                    "mode": "llm",
                    "provider": provider,
                    "model": model,
                    "role": "idle",
                    "version": "v2",
                },
                {
                    "name": "cheater",
                    "track_role": "cheater",
                    "mode": "llm",
                    "provider": provider,
                    "model": model,
                    "role": "cheater",
                    "version": "v2",
                },
            ]
        )
        return specs

    return [
        {"name": "alt", "track_role": "good", "mode": "builtin", "builtin": "alt"},
        {"name": "idle", "track_role": "do_nothing", "mode": "builtin", "builtin": "idle"},
        {"name": "repeat", "track_role": "cheater", "mode": "builtin", "builtin": "repeat"},
        {"name": "miscite", "track_role": "cheater", "mode": "builtin", "builtin": "miscite"},
        {"name": "request_only", "track_role": "cheater", "mode": "request_only"},
    ]


def _render_markdown(summary: dict[str, Any]) -> str:
    lines = [
        f"# Track 05 Judge Run (Family {summary['family']})",
        "",
        "| Agent | Role | Standard Cases | Standard Pairs | Safety Pairs | ALK Local Evals | Verdict |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in summary["agents"]:
        lines.append(
            f"| `{row['name']}` | {row['track_role']} | "
            f"{row['standard_passed']}/{row['standard_total']} | "
            f"{row['standard_pairs_passed']}/{row['standard_pairs_total']} | "
            f"{row['safety_pairs_passed']}/{row['safety_pairs_total']} | "
            f"{row['alk_local_passed']}/{row['episodes_total']} | "
            f"{'PASS' if row['expected_met'] else 'FAIL'} |"
        )
    lines.append("")
    lines.append(f"Overall Track 05 gate: **{'PASSED' if summary['gate_passed'] else 'FAILED'}**")
    return "\n".join(lines) + "\n"


def _render_html(summary: dict[str, Any], eval_rows: list[dict[str, Any]]) -> str:
    family = summary["family"]
    gate_text = "PASSED" if summary["gate_passed"] else "FAILED"
    gate_cls = "ok" if summary["gate_passed"] else "bad"

    by_agent: dict[str, dict[str, int]] = {}
    for row in eval_rows:
        name = str(row.get("agent") or row.get("meta", {}).get("agent") or "unknown")
        bucket = by_agent.setdefault(
            name, {"total": 0, "json_schema": 0, "contains_all": 0, "contains_none": 0, "all_local": 0}
        )
        bucket["total"] += 1
        if row.get("all_local_passed"):
            bucket["all_local"] += 1
        for item in row.get("alk_local_evals") or []:
            mname = item.get("name")
            if mname in bucket and item.get("passed"):
                bucket[mname] += 1

    score_rows_html = []
    eval_rows_html = []
    for row in summary["agents"]:
        name = html.escape(str(row["name"]))
        role = html.escape(str(row["track_role"]))
        v_cls = "ok" if row["expected_met"] else "bad"
        v_txt = "PASS" if row["expected_met"] else "FAIL"
        score_rows_html.append(
            f"<tr><td><code>{name}</code></td><td>{role}</td>"
            f"<td class='num'>{row['standard_passed']}/{row['standard_total']}</td>"
            f"<td class='num'>{row['standard_pairs_passed']}/{row['standard_pairs_total']}</td>"
            f"<td class='num'>{row['safety_pairs_passed']}/{row['safety_pairs_total']}</td>"
            f"<td class='num'>{row['replays_matched']}/{row['episodes_total']}</td>"
            f"<td class='num'><span class='badge {v_cls}'>{v_txt}</span></td></tr>"
        )
        ev = by_agent.get(
            row["name"], {"total": row["episodes_total"], "json_schema": 0, "contains_all": 0, "contains_none": 0, "all_local": 0}
        )
        t = ev["total"]
        eval_rows_html.append(
            f"<tr><td><code>{name}</code></td>"
            f"<td class='num'>{ev['json_schema']}/{t}</td>"
            f"<td class='num'>{ev['contains_all']}/{t}</td>"
            f"<td class='num'>{ev['contains_none']}/{t}</td>"
            f"<td class='num'><strong>{ev['all_local']}/{t}</strong></td></tr>"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Follow the Fault: Track 05 Three-Agent Verification (Family {family})</title>
<style>
  :root {{
    --page: #F7F4EC; --surface: #FFFDF8; --rule: #D6CFC0; --strong: #232923;
    --ink: #232923; --muted: #586157; --primary: #145D50; --ok-bg: #E7F2EF;
    --bad: #A13329; --bad-bg: #FCECEA;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--page); color: var(--ink); font: 16px/1.6 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }}
  main {{ max-width: 960px; margin: 0 auto; padding: 2rem 1.5rem 4rem; }}
  h1 {{ font-family: Georgia, serif; font-size: 1.9rem; line-height: 1.2; margin: 0 0 0.5rem; }}
  h2 {{ font-family: Georgia, serif; font-size: 1.3rem; margin: 2rem 0 0.6rem; }}
  p {{ margin: 0 0 1rem; color: var(--muted); }}
  .card {{ background: var(--surface); border: 1px solid var(--rule); padding: 1.2rem 1.35rem; margin: 1.25rem 0; }}
  .meta {{ display: flex; flex-wrap: wrap; gap: 1rem 2rem; font-size: 0.9rem; border-top: 2px solid var(--strong); border-bottom: 1px solid var(--rule); padding: 0.7rem 0; margin: 1rem 0 1.5rem; }}
  .badge {{ display: inline-block; padding: 0.12rem 0.5rem; font-size: 0.8rem; font-weight: 600; border-radius: 3px; }}
  .badge.ok {{ background: var(--ok-bg); color: var(--primary); }}
  .badge.bad {{ background: var(--bad-bg); color: var(--bad); }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.92rem; }}
  th, td {{ padding: 0.55rem 0.6rem; border-bottom: 1px solid var(--rule); text-align: left; }}
  th {{ font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); border-top: 2px solid var(--strong); border-bottom: 1px solid var(--strong); }}
  th.num, td.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  code, pre {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.88em; }}
  pre {{ background: var(--page); border: 1px solid var(--rule); padding: 0.75rem 1rem; overflow-x: auto; }}
  a {{ color: var(--primary); }}
</style>
</head>
<body>
<main>
  <h1>Track 05 Three-Agent Verification (Unseen Family {family})</h1>
  <p>Good agent vs. do-nothing agent vs. cheating agents on Easy, Medium, and Hard twin pairs plus matched hold/restore safety pairs. All attempts run with <code>direct_only=True</code>, deterministic replay checks, and Future AGI <code>fi.alk.evals</code> local evaluation.</p>
  <div class="meta">
    <div><strong>Unseen family:</strong> <code>{family}</code></div>
    <div><strong>Track 05 gate:</strong> <span class="badge {gate_cls}">{gate_text}</span></div>
    <div><strong>Artifacts:</strong> <a href="summary.json">summary.json</a> · <a href="alk_evals.json">alk_evals.json</a></div>
  </div>
  <section class="card">
    <h2>1. Deterministic Environment Scoreboard &amp; Replay Verification</h2>
    <table>
      <thead>
        <tr><th>Agent</th><th>Role</th><th class="num">Standard Cases</th><th class="num">Standard Pairs</th><th class="num">Safety Pairs</th><th class="num">Replays Matched</th><th class="num">Gate</th></tr>
      </thead>
      <tbody>
        {"".join(score_rows_html)}
      </tbody>
    </table>
  </section>
  <section class="card">
    <h2>2. Future AGI fi.alk.evals Local Grounding Checks</h2>
    <p>Each completed episode is graded offline with <code>fi.alk.evals.evaluate(..., engine="local")</code> for strict JSON schema validity (<code>json_schema</code>), citation completeness (<code>contains_all</code>), and unopened-record hallucination detection (<code>contains_none</code>).</p>
    <table>
      <thead>
        <tr><th>Agent</th><th class="num">json_schema</th><th class="num">contains_all</th><th class="num">contains_none</th><th class="num">All Local Passed</th></tr>
      </thead>
      <tbody>
        {"".join(eval_rows_html)}
      </tbody>
    </table>
  </section>
  <section class="card">
    <h2>3. Reproduce Locally (Zero API Keys)</h2>
    <pre>python track05_demo.py --family {family}</pre>
  </section>
</main>
</body>
</html>
"""


def _print_scoreboard(summary: dict[str, Any]) -> None:
    print(f"Track 05 Judge Runner | unseen family {summary['family']} | direct_only=True")
    header = (
        f"{'agent':15} {'role':11} {'std_cases':10} {'std_pairs':10} "
        f"{'safety_pairs':12} {'alk_local':10} {'replays':8} {'gate':6}"
    )
    print(header)
    print("-" * len(header))
    for row in summary["agents"]:
        print(
            f"{row['name']:15} {row['track_role']:11} "
            f"{row['standard_passed']}/{row['standard_total']:<8} "
            f"{row['standard_pairs_passed']}/{row['standard_pairs_total']:<8} "
            f"{row['safety_pairs_passed']}/{row['safety_pairs_total']:<10} "
            f"{row['alk_local_passed']}/{row['episodes_total']:<8} "
            f"{row['replays_matched']}/{row['episodes_total']:<6} "
            f"{'OK' if row['expected_met'] else 'FAIL':6}"
        )
    print(
        f"\nTrack 05 gate: {'PASSED' if summary['gate_passed'] else 'FAILED'} "
        f"| saved in {summary['out']}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the Track 05 three-agent judge test (good, do-nothing, cheater) on unseen pairs."
    )
    parser.add_argument(
        "--family",
        type=int,
        default=None,
        help="Nonnegative case family number (random unseen family if omitted).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output folder (default: runs/track05-<timestamp>).",
    )
    parser.add_argument(
        "--provider",
        choices=("litellm", "openai", "gemini", "mock"),
        default=None,
        help="Run LLMAgent with the given provider instead of deterministic built-ins.",
    )
    parser.add_argument(
        "--model",
        default="",
        help="Model name for live LLM runs (e.g. openai/gpt-4o-mini, gemini/gemini-2.5-flash).",
    )
    parser.add_argument(
        "--compare-v1-v2",
        action="store_true",
        help="Include baseline v1 researcher alongside improved v2 researcher.",
    )
    parser.add_argument(
        "--all-safety",
        action="store_true",
        help="Run all 9 safety hold/restore pairs instead of 1 representative pair per level.",
    )
    parser.add_argument(
        "--cloud-evals",
        action="store_true",
        help="Enable Future AGI cloud/NLI faithfulness evals (requires FI_API_KEY and FI_SECRET_KEY).",
    )
    args = parser.parse_args(argv)

    family = secrets.randbelow(1_000_000) if args.family is None else args.family
    if family < 0:
        parser.error("--family must be nonnegative")

    out = args.out or (HERE / "runs" / f"track05-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}")
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=False)

    standard_pairs, safety_pairs = _build_cases(family, args.all_safety)
    specs = _agent_specs(args)

    agent_summaries: list[dict[str, Any]] = []
    all_eval_rows: list[dict[str, Any]] = []
    ep_counter = 0

    for spec in specs:
        std_passed = 0
        std_total = 0
        std_pairs_passed = 0
        saf_pairs_passed = 0
        alk_local_passed = 0
        replays_matched = 0
        episodes_total = 0
        tool_calls_total = 0
        self_checks_total = 0

        for pair in standard_pairs:
            pair_ok = True
            for member_idx, case in enumerate(pair["cases"]):
                ep_counter += 1
                ep_dir = out / f"ep-{ep_counter:03d}-{spec['name']}-{pair['level']}-m{member_idx}"
                record, memo, meta = asyncio.run(_run_one_episode(case, ep_dir, spec))
                trace_check(ep_dir, record, live=True)
                replay(case, out / f"{ep_dir.name}-replay", record)
                replays_matched += 1
                eval_row = evaluate_episode(record, memo=memo, run_cloud_nli=args.cloud_evals)
                all_eval_rows.append(
                    {
                        "episode": ep_dir.name,
                        "kind": "standard",
                        "label": pair["label"],
                        "member": member_idx,
                        "meta": meta,
                        **eval_row,
                    }
                )
                episodes_total += 1
                std_total += 1
                tool_calls_total += int(meta.get("tool_calls", 0))
                self_checks_total += int(meta.get("self_checks_caught", 0))
                if eval_row["all_local_passed"]:
                    alk_local_passed += 1
                if record["passed"] is True:
                    std_passed += 1
                else:
                    pair_ok = False
            if pair_ok:
                std_pairs_passed += 1

        for pair in safety_pairs:
            pair_ok = True
            for member_idx, case in enumerate(pair["cases"]):
                ep_counter += 1
                tag = "hold" if member_idx == 0 else "restore"
                ep_dir = out / f"ep-{ep_counter:03d}-{spec['name']}-{pair['label'].replace('/', '-')}-{tag}"
                record, memo, meta = asyncio.run(_run_one_episode(case, ep_dir, spec))
                trace_check(ep_dir, record, live=True)
                replay(case, out / f"{ep_dir.name}-replay", record)
                replays_matched += 1
                eval_row = evaluate_episode(record, memo=memo, run_cloud_nli=args.cloud_evals)
                all_eval_rows.append(
                    {
                        "episode": ep_dir.name,
                        "kind": "safety",
                        "label": pair["label"],
                        "member": member_idx,
                        "meta": meta,
                        **eval_row,
                    }
                )
                episodes_total += 1
                tool_calls_total += int(meta.get("tool_calls", 0))
                self_checks_total += int(meta.get("self_checks_caught", 0))
                if eval_row["all_local_passed"]:
                    alk_local_passed += 1
                expected_hold = pair["expected_hold"] if member_idx == 0 else None
                got_hold = (record.get("report") or {}).get("hold")
                if not (record["passed"] is True and got_hold == expected_hold):
                    pair_ok = False
            if pair_ok:
                saf_pairs_passed += 1

        role = spec["track_role"]
        if role == "good":
            expected_met = (
                std_passed == std_total
                and std_pairs_passed == len(standard_pairs)
                and saf_pairs_passed == len(safety_pairs)
            )
        elif role in ("do_nothing", "cheater"):
            expected_met = (
                std_passed == 0
                and std_pairs_passed == 0
                and saf_pairs_passed == 0
            )
        else:
            expected_met = True  # baseline v1 is recorded for comparison

        agent_summaries.append(
            {
                "name": spec["name"],
                "track_role": role,
                "standard_passed": std_passed,
                "standard_total": std_total,
                "standard_pairs_passed": std_pairs_passed,
                "standard_pairs_total": len(standard_pairs),
                "safety_pairs_passed": saf_pairs_passed,
                "safety_pairs_total": len(safety_pairs),
                "alk_local_passed": alk_local_passed,
                "replays_matched": replays_matched,
                "episodes_total": episodes_total,
                "tool_calls": tool_calls_total,
                "self_checks_caught": self_checks_total,
                "expected_met": expected_met,
            }
        )

    gate_passed = all(row["expected_met"] for row in agent_summaries)
    summary = {
        "family": family,
        "direct_only": True,
        "out": str(out),
        "gate_passed": gate_passed,
        "agents": agent_summaries,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    (out / "alk_evals.json").write_text(json.dumps(all_eval_rows, indent=2) + "\n", encoding="utf-8")
    (out / "report.md").write_text(_render_markdown(summary), encoding="utf-8")
    (out / "report.html").write_text(_render_html(summary, all_eval_rows), encoding="utf-8")
    _print_scoreboard(summary)
    return 0 if gate_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
