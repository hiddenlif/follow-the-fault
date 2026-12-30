"""One-command Track 05 Judge Runner for Follow the Fault.

Tests the Track 05 invariant ("good agent passes, do-nothing agent fails,
cheating agent fails") on fresh unseen twin pairs (Easy, Medium, Hard) and
matched hold/restore safety pairs, with full replay verification, trace checks,
and Future AGI fi.alk.evals grading.
"""
from __future__ import annotations

import argparse
import asyncio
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
    _print_scoreboard(summary)
    return 0 if gate_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
