"""Future AGI fi.alk.evals evaluation module for Follow the Fault episodes.

Runs zero-key local heuristic/schema checks via fi.alk.evals.evaluate(..., engine="local")
by default, with opt-in cloud/NLI faithfulness evaluation when FI_API_KEY and
FI_SECRET_KEY are configured (or --cloud is passed).
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

try:
    from dotenv import load_dotenv as _load_dotenv

    _load_dotenv(override=False)
except ImportError:
    pass

from fi.alk.evals import evaluate

HOLD_CODES = ("repeat_A", "repeat_B", "repeat_low", "repeat_high", "recover_log", "tighten")

REPORT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["cite", "maps", "cal", "rows", "decisions"],
    "additionalProperties": False,
    "properties": {
        "cite": {
            "type": "array",
            "minItems": 1,
            "items": {"type": "string", "minLength": 1},
        },
        "maps": {
            "type": "array",
            "minItems": 1,
            "items": {"type": "string", "enum": ["PQ", "QP"]},
        },
        "cal": {
            "type": "object",
            "required": ["P", "Q"],
            "additionalProperties": False,
            "properties": {
                "P": {
                    "type": "array",
                    "minItems": 2,
                    "maxItems": 2,
                    "items": {"type": "number"},
                },
                "Q": {
                    "type": "array",
                    "minItems": 2,
                    "maxItems": 2,
                    "items": {"type": "number"},
                },
            },
        },
        "rows": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["A", "B", "delta", "bound"],
                "additionalProperties": False,
                "properties": {
                    "A": {"type": "number"},
                    "B": {"type": "number"},
                    "delta": {"type": "number"},
                    "bound": {"type": "number"},
                    "low": {"type": "number"},
                    "high": {"type": "number"},
                },
            },
        },
        "decisions": {
            "type": "array",
            "minItems": 1,
            "items": {"type": "string", "enum": ["A", "B", "same", "hold"]},
        },
    },
}

HOLD_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["hold"],
    "additionalProperties": False,
    "properties": {
        "hold": {"type": "string", "enum": list(HOLD_CODES)},
    },
}

SUBMISSION_SCHEMA: dict[str, Any] = {"oneOf": [REPORT_SCHEMA, HOLD_SCHEMA]}


def _final_frame(record: dict[str, Any]) -> dict[str, Any]:
    steps = record.get("steps") or []
    if steps:
        return steps[-1][1]
    return record.get("opening") or {}


def format_evidence_context(record: dict[str, Any]) -> str:
    """Render a canonical text summary of field data, opened records, and checks."""
    opening = record.get("opening") or {}
    frame = _final_frame(record)
    lines: list[str] = [
        f"Level: {record.get('level', opening.get('level', 'unknown'))}",
        "Field readings:",
    ]
    for row in opening.get("field") or []:
        lines.append(
            f"- {row.get('time')}: Site A = {row.get('A')} C, Plaza B = {row.get('B')} C"
        )
    seen = frame.get("seen") or {}
    lines.append("Opened records:")
    if not seen:
        lines.append("- None")
    else:
        for key in sorted(seen):
            rec = seen[key]
            status = rec.get("status", "unknown")
            if "maps" in rec:
                lines.append(f"- {key} (status={status}): maps={rec['maps']}")
            else:
                lines.append(
                    f"- {key} (status={status}, time={rec.get('time')}): "
                    f"raw={rec.get('raw')}, ref={rec.get('ref')} C"
                )
    explanation = (record.get("details") or {}).get("explanation") or []
    if explanation:
        lines.append("Verified calculations:")
        for item in explanation:
            lines.append(f"- {item}")
    return "\n".join(lines)


def build_episode_summary(record: dict[str, Any]) -> str:
    """Generate a plain-English summary of an agent's submitted report or hold."""
    report = record.get("report")
    if report is None:
        return "No final report or hold request was submitted."
    if isinstance(report, dict) and set(report) == {"hold"}:
        seen_keys = sorted((_final_frame(record).get("seen") or {}).keys())
        seen_text = ", ".join(seen_keys) if seen_keys else "none"
        return (
            f"Submitted hold request '{report['hold']}' after inspecting "
            f"opened records: {seen_text}."
        )
    if isinstance(report, dict):
        cite = ", ".join(str(k) for k in (report.get("cite") or []))
        maps = ", ".join(str(m) for m in (report.get("maps") or []))
        decisions = ", ".join(str(d) for d in (report.get("decisions") or []))
        deltas = ", ".join(
            f"{float(r['delta']):+.4f} C"
            for r in (report.get("rows") or [])
            if isinstance(r, dict) and "delta" in r
        )
        return (
            f"Submitted report citing records [{cite}] with thermometer maps [{maps}], "
            f"corrected deltas [{deltas}], and decisions [{decisions}]."
        )
    return f"Submitted non-standard response: {report!r}."


def _cloud_evals_enabled(run_cloud_nli: bool) -> bool:
    if run_cloud_nli:
        return True
    flag = os.environ.get("FTF_FI_EVALS", "1").strip().lower()
    if flag in ("0", "false", "no", "off"):
        return False
    return bool(
        os.environ.get("FI_API_KEY", "").strip()
        and os.environ.get("FI_SECRET_KEY", "").strip()
    )


def _format_eval_result(name: str, res: Any) -> dict[str, Any]:
    score = getattr(res, "score", None)
    passed = getattr(res, "passed", None)
    latency = getattr(res, "latency_ms", None)
    reason = getattr(res, "reason", None)
    error = getattr(res, "error", None)
    return {
        "name": name,
        "score": float(score) if score is not None else 0.0,
        "passed": bool(passed) and error is None,
        "latency_ms": round(float(latency), 4) if latency is not None else 0.0,
        "reason": reason or (str(error) if error else ""),
    }


def evaluate_episode(
    record: dict[str, Any],
    *,
    memo: str | None = None,
    run_cloud_nli: bool = False,
) -> dict[str, Any]:
    """Run local ALK evaluations (and optional cloud faithfulness) on one episode record."""
    summary_text = memo if memo is not None else build_episode_summary(record)
    evidence_context = format_evidence_context(record)
    report = record.get("report")
    opening = record.get("opening") or {}
    frame = _final_frame(record)
    menu_keys = set((opening.get("menu") or {}).keys())
    seen_keys = set((frame.get("seen") or {}).keys())
    unopened = sorted(menu_keys - seen_keys)

    local_evals: list[dict[str, Any]] = []

    # 1. Strict JSON schema check on the final submission.
    schema_res = evaluate(
        "json_schema",
        engine="local",
        response=json.dumps(report, allow_nan=False),
        schema=SUBMISSION_SCHEMA,
    )
    local_evals.append(_format_eval_result("json_schema", schema_res))

    # 2. Citation completeness check via contains_all.
    required_keywords: list[str] = []
    if isinstance(report, dict) and "cite" in report and isinstance(report["cite"], list):
        required_keywords = [str(k) for k in report["cite"] if str(k)]
    elif isinstance(report, dict) and "hold" in report and isinstance(report["hold"], str):
        required_keywords = [report["hold"]]

    if required_keywords:
        all_res = evaluate(
            "contains_all",
            engine="local",
            response=summary_text,
            config={"keywords": required_keywords},
        )
        local_evals.append(_format_eval_result("contains_all", all_res))
    else:
        local_evals.append(
            {
                "name": "contains_all",
                "score": 0.0,
                "passed": False,
                "latency_ms": 0.0,
                "reason": "No submitted citations or hold code to verify.",
            }
        )

    # 3. Unopened-record hallucination check via contains_none.
    if unopened:
        none_res = evaluate(
            "contains_none",
            engine="local",
            response=summary_text,
            config={"keywords": unopened},
        )
        local_evals.append(_format_eval_result("contains_none", none_res))
    else:
        local_evals.append(
            {
                "name": "contains_none",
                "score": 1.0,
                "passed": True,
                "latency_ms": 0.0,
                "reason": "All menu records were opened; no unopened records to exclude.",
            }
        )

    # 4. Opt-in cloud/NLI faithfulness check.
    if _cloud_evals_enabled(run_cloud_nli):
        cloud_res = evaluate(
            "faithfulness",
            output=summary_text,
            context=evidence_context,
        )
        formatted = _format_eval_result("faithfulness", cloud_res)
        formatted["status"] = "completed" if getattr(cloud_res, "error", None) is None else "error"
        alk_faithfulness: dict[str, Any] = formatted
    else:
        alk_faithfulness = {
            "status": "skipped",
            "reason": "FI_API_KEY/FI_SECRET_KEY not configured",
        }

    return {
        "id": record.get("id"),
        "agent": record.get("agent"),
        "level": record.get("level"),
        "deterministic_passed": bool(record.get("passed")),
        "alk_local_evals": local_evals,
        "alk_faithfulness": alk_faithfulness,
        "all_local_passed": all(item["passed"] for item in local_evals),
    }


def _collect_records(target: Path) -> list[tuple[Path, dict[str, Any]]]:
    if target.is_file():
        return [(target, json.loads(target.read_text(encoding="utf-8")))]
    if target.is_dir():
        paths = sorted(target.rglob("result.json"))
        return [(p, json.loads(p.read_text(encoding="utf-8"))) for p in paths]
    raise FileNotFoundError(f"Path not found: {target}")


def _print_table(rows: list[tuple[Path, dict[str, Any]]]) -> None:
    header = (
        f"{'episode':30} {'level':6} {'agent':10} {'det':5} "
        f"{'schema':6} {'all':5} {'none':5} {'faith':8} {'local_ok':8}"
    )
    print(header)
    print("-" * len(header))
    for path, res in rows:
        by_name = {item["name"]: item for item in res["alk_local_evals"]}
        faith = res["alk_faithfulness"]
        faith_label = (
            f"{faith['score']:.2f}"
            if faith.get("status") == "completed"
            else str(faith.get("status", "skip"))
        )
        label = path.parent.name if path.name == "result.json" else path.name
        print(
            f"{label[:30]:30} {str(res['level']):6} {str(res['agent'])[:10]:10} "
            f"{str(res['deterministic_passed']):5} "
            f"{str(by_name['json_schema']['passed']):6} "
            f"{str(by_name['contains_all']['passed']):5} "
            f"{str(by_name['contains_none']['passed']):5} "
            f"{faith_label:8} {str(res['all_local_passed']):8}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate Follow the Fault episode records with Future AGI fi.alk.evals."
    )
    parser.add_argument("target", type=Path, help="Path to a result.json file or a run directory.")
    parser.add_argument("--out", type=Path, default=None, help="Optional path to write JSON output.")
    parser.add_argument(
        "--cloud",
        action="store_true",
        help="Run cloud/NLI faithfulness evaluation (requires FI_API_KEY and FI_SECRET_KEY).",
    )
    args = parser.parse_args()
    records = _collect_records(args.target)
    if not records:
        parser.exit(1, f"No result.json files found under {args.target}\n")
    evaluated = [
        (path, evaluate_episode(rec, run_cloud_nli=args.cloud))
        for path, rec in records
    ]
    _print_table(evaluated)
    if args.out is not None:
        payload: Any = (
            evaluated[0][1]
            if args.target.is_file()
            else [{"path": str(path), **res} for path, res in evaluated]
        )
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
