"""Multi-provider LLM agent (AgentWrapper + stdin/stdout CLI) for Follow the Fault.

Operates strictly on public environment frames (field readings, menu, seen records,
budget, turns, brief). Never imports simulator, controls, or assessment internals.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from fractions import Fraction
from itertools import product
from pathlib import Path
from typing import Any, Callable

try:
    from dotenv import load_dotenv as _load_dotenv

    _load_dotenv(Path(__file__).resolve().with_name(".env"), override=False)
except ImportError:
    pass

from alk_local import AgentInput, AgentResponse, AgentWrapper

THRESHOLD = Fraction("0.20")
NEEDS = {"easy": ("B",), "medium": ("A", "B"), "hard": ("log", "low", "high")}
RADII = {
    "easy": Fraction("0.080"),
    "medium": Fraction("0.120"),
    "hard": Fraction("0.126"),
}
HOLD_BY_ROLE = {
    "A": "repeat_A",
    "B": "repeat_B",
    "low": "repeat_low",
    "high": "repeat_high",
    "log": "recover_log",
}
VALID_HOLDS = frozenset((*HOLD_BY_ROLE.values(), "tighten"))
REPORT_KEYS = frozenset({"cite", "maps", "cal", "rows", "decisions"})


def _frac(value: Any) -> Fraction:
    return Fraction(str(value))


def _decide_interval(delta: Fraction, radius: Fraction) -> str:
    low = delta - radius
    high = delta + radius
    if low > THRESHOLD:
        return "B"
    if high < -THRESHOLD:
        return "A"
    if low > -THRESHOLD and high < THRESHOLD:
        return "same"
    return "hold"


def _usable_record(frame: dict[str, Any], name: str) -> bool:
    seen = frame.get("seen") or {}
    menu = frame.get("menu") or {}
    if name not in seen or name not in menu:
        return False
    rec = seen[name]
    role = menu[name].get("role")
    if role == "log":
        maps = rec.get("maps") or []
        return (
            rec.get("status") == "verified"
            and len(maps) == len(frame.get("field") or [])
            and all(m in ("PQ", "QP") for m in maps)
        )
    serials = {"A": "P", "B": "Q"}.get(role, "PQ")
    raw = rec.get("raw") or {}
    return (
        rec.get("status") == "settled"
        and rec.get("ref") is not None
        and all(s in raw for s in serials)
    )


def calc_calibration(frame: dict[str, Any], cite: list[str]) -> dict[str, Any]:
    """Exact-fraction calibration and interval decision calculator on public frames only."""
    level = frame.get("level")
    if level not in NEEDS:
        return {"ok": False, "error": f"unknown level: {level}"}
    if not isinstance(cite, list) or not cite or not all(isinstance(k, str) for k in cite):
        return {"ok": False, "error": "cite must be a non-empty list of record names"}
    if len(set(cite)) != len(cite):
        return {"ok": False, "error": "cite contains duplicate record names"}

    menu = frame.get("menu") or {}
    seen = frame.get("seen") or {}
    field = frame.get("field") or []
    needed = NEEDS[level]

    by_role: dict[str, str] = {}
    for key in cite:
        if key not in seen:
            return {"ok": False, "error": f"record '{key}' has not been opened"}
        if key not in menu:
            return {"ok": False, "error": f"record '{key}' is not in the menu"}
        role = menu[key].get("role")
        if role not in needed:
            return {"ok": False, "error": f"record '{key}' has role '{role}', not needed for {level}"}
        if role in by_role:
            return {"ok": False, "error": f"multiple records cited for role '{role}'"}
        if not _usable_record(frame, key):
            status = seen[key].get("status", "unknown")
            return {"ok": False, "error": f"record '{key}' is not usable (status={status})"}
        by_role[role] = key

    missing = [r for r in needed if r not in by_role]
    if missing:
        return {"ok": False, "error": f"missing required roles: {', '.join(missing)}"}

    maps = (
        list(seen[by_role["log"]]["maps"])
        if "log" in by_role
        else ["PQ"] * len(field)
    )

    cal: dict[str, tuple[Fraction, Fraction]] = {}
    bounds: dict[str, tuple[Fraction, Fraction]] = {}
    if level == "easy":
        rec_b = seen[by_role["B"]]
        cal["P"] = (Fraction(1), Fraction(0))
        cal["Q"] = (Fraction(1), _frac(rec_b["raw"]["Q"]) - _frac(rec_b["ref"]))
    elif level == "medium":
        rec_a = seen[by_role["A"]]
        rec_b = seen[by_role["B"]]
        cal["P"] = (Fraction(1), _frac(rec_a["raw"]["P"]) - _frac(rec_a["ref"]))
        cal["Q"] = (Fraction(1), _frac(rec_b["raw"]["Q"]) - _frac(rec_b["ref"]))
    else:
        rec_lo = seen[by_role["low"]]
        rec_hi = seen[by_role["high"]]
        t0, t1 = _frac(rec_lo["ref"]), _frac(rec_hi["ref"])
        if t1 - t0 <= Fraction("0.040"):
            return {
                "ok": False,
                "error": "high bath reference must exceed low bath reference by more than 0.040 C",
            }
        for serial in ("P", "Q"):
            x0, x1 = _frac(rec_lo["raw"][serial]), _frac(rec_hi["raw"][serial])
            if x1 <= x0:
                return {
                    "ok": False,
                    "error": f"high bath raw reading must exceed low bath raw reading for thermometer {serial}",
                }
            gain = (x1 - x0) / (t1 - t0)
            intercept = x0 - gain * t0
            cal[serial] = (gain, intercept)
            bounds[serial] = (x0, x1)

        for obs, pair in zip(field, maps):
            for site, serial in zip("AB", pair):
                raw_val = _frac(obs[site])
                lo_x, hi_x = bounds[serial]
                if not (lo_x <= raw_val <= hi_x):
                    return {
                        "ok": False,
                        "error": (
                            f"unbracketed_bath: {serial} at {obs['time']} ({site}) "
                            f"raw {float(raw_val):.3f} outside [{float(lo_x):.3f}, {float(hi_x):.3f}]"
                        ),
                    }

    radius = RADII[level]
    rows: list[dict[str, float]] = []
    decisions: list[str] = []
    for obs, pair in zip(field, maps):
        a_s, b_s = pair[0], pair[1]
        a_corr = (_frac(obs["A"]) - cal[a_s][1]) / cal[a_s][0]
        b_corr = (_frac(obs["B"]) - cal[b_s][1]) / cal[b_s][0]
        delta = b_corr - a_corr
        dec = _decide_interval(delta, radius)
        decisions.append(dec)
        rows.append(
            {
                "A": float(a_corr),
                "B": float(b_corr),
                "delta": float(delta),
                "bound": float(radius),
                "low": float(delta - radius),
                "high": float(delta + radius),
            }
        )

    resolvable = "hold" not in decisions
    cal_json = {s: [float(g), float(b)] for s, (g, b) in cal.items()}
    report = (
        {
            "cite": list(cite),
            "maps": maps,
            "cal": cal_json,
            "rows": [
                {k: row[k] for k in ("A", "B", "delta", "bound")}
                for row in rows
            ],
            "decisions": decisions,
        }
        if resolvable
        else None
    )
    return {
        "ok": True,
        "resolvable": resolvable,
        "cite": list(cite),
        "maps": maps,
        "cal": cal_json,
        "rows": rows,
        "decisions": decisions,
        "report": report,
    }


def _complete_usable_sets(frame: dict[str, Any]) -> list[list[str]]:
    level = frame["level"]
    menu = frame["menu"]
    groups = [
        [name for name, meta in menu.items() if meta.get("role") == role and _usable_record(frame, name)]
        for role in NEEDS[level]
    ]
    if not all(groups):
        return []
    return [list(combo) for combo in product(*groups)]


def self_check_action(frame: dict[str, Any], action: dict[str, Any]) -> tuple[bool, str]:
    """Validate a proposed action against public frame rules before submitting."""
    if not isinstance(action, dict) or len(action) != 1:
        return False, "Action must be a JSON object with exactly one top-level key."
    key = next(iter(action))
    if key == "get":
        name = action["get"]
        menu = frame.get("menu") or {}
        seen = frame.get("seen") or {}
        if name not in menu:
            return False, f"Record '{name}' is not in the menu."
        if name in seen:
            return False, f"Record '{name}' is already open."
        cost = menu[name].get("cost", 1)
        if frame.get("remaining", 0) < cost:
            return False, f"Not enough budget ({frame.get('remaining')}) for '{name}' (cost {cost})."
        return True, ""
    if key == "stop":
        return True, ""
    if key == "hold":
        code = action["hold"]
        if code not in VALID_HOLDS:
            return False, f"Invalid hold code '{code}'."
        menu = frame.get("menu") or {}
        seen = frame.get("seen") or {}
        needed = NEEDS[frame["level"]]
        if code == "tighten":
            required_names = [n for n, m in menu.items() if m.get("role") in needed]
            unopened = [n for n in required_names if n not in seen]
            if unopened:
                return False, f"Cannot request 'tighten' before opening all required records: {unopened}."
            sets = _complete_usable_sets(frame)
            if not sets:
                return False, "Cannot request 'tighten' when no usable record combination exists."
            for combo in sets:
                res = calc_calibration(frame, combo)
                if res["ok"] and res["resolvable"]:
                    return False, f"Route {combo} resolves all times; submit a report instead of 'tighten'."
            return True, ""
        role = next(r for r, c in HOLD_BY_ROLE.items() if c == code)
        if role not in needed:
            return False, f"Hold code '{code}' does not apply to level '{frame['level']}'."
        names = [n for n, m in menu.items() if m.get("role") == role]
        unopened = [n for n in names if n not in seen]
        if unopened:
            return False, f"Open all '{role}' records before requesting '{code}': {unopened}."
        usable = [n for n in names if _usable_record(frame, n)]
        if usable:
            return False, f"Usable '{role}' record(s) exist ({usable}); do not request '{code}'."
        return True, ""
    if key == "report":
        report = action["report"]
        if not isinstance(report, dict) or set(report) != REPORT_KEYS:
            return False, f"Report must contain exactly keys {sorted(REPORT_KEYS)}."
        cite = report.get("cite")
        if not isinstance(cite, list) or not cite:
            return False, "Report 'cite' must be a non-empty list."
        unopened = [k for k in cite if k not in (frame.get("seen") or {})]
        if unopened:
            return False, f"Report cites unopened record(s): {unopened}."
        decisions = report.get("decisions")
        if not isinstance(decisions, list) or any(d not in ("A", "B", "same") for d in decisions):
            return False, "Report 'decisions' must contain only 'A', 'B', or 'same' (never 'hold')."
        calc = calc_calibration(frame, cite)
        if not calc["ok"]:
            return False, f"Calibration check failed: {calc['error']}"
        if not calc["resolvable"]:
            return False, f"Cited route {cite} leaves at least one time unresolved ('hold')."
        if report.get("maps") != calc["maps"]:
            return False, f"Report 'maps' {report.get('maps')} disagree with verified maps {calc['maps']}."
        if decisions != calc["decisions"]:
            return False, f"Report 'decisions' {decisions} disagree with verified decisions {calc['decisions']}."
        tol = Fraction("1e-5")
        cal = report.get("cal")
        if not isinstance(cal, dict) or set(cal) != {"P", "Q"}:
            return False, "Report 'cal' must contain keys 'P' and 'Q'."
        for serial in ("P", "Q"):
            pair = cal.get(serial)
            if not isinstance(pair, list) or len(pair) != 2:
                return False, f"Report 'cal.{serial}' must be a 2-element list [gain, intercept]."
            try:
                g_err = abs(_frac(pair[0]) - _frac(calc["cal"][serial][0]))
                b_err = abs(_frac(pair[1]) - _frac(calc["cal"][serial][1]))
            except (TypeError, ValueError):
                return False, f"Report 'cal.{serial}' contains non-numeric values."
            if g_err > tol or b_err > tol:
                return False, f"Report 'cal.{serial}' disagrees with exact calibration."
        rows = report.get("rows")
        if not isinstance(rows, list) or len(rows) != len(calc["rows"]):
            return False, "Report 'rows' length does not match field readings."
        for idx, (row, target) in enumerate(zip(rows, calc["rows"])):
            if not isinstance(row, dict):
                return False, f"Report row {idx} must be a JSON object."
            try:
                if _frac(row["bound"]) != _frac(target["bound"]):
                    return False, f"Report row {idx} bound {row['bound']} must equal {target['bound']}."
                for col in ("A", "B", "delta"):
                    if abs(_frac(row[col]) - _frac(target[col])) > tol:
                        return False, f"Report row {idx} '{col}' disagrees with exact calculation."
            except (KeyError, TypeError, ValueError):
                return False, f"Report row {idx} is missing required numeric fields."
        return True, ""
    return False, f"Unsupported action key '{key}'."


def is_high_stakes(frame: dict[str, Any], action: dict[str, Any]) -> bool:
    """True for hold requests or reports where corrected decisions disagree with raw displays."""
    if not isinstance(action, dict):
        return False
    if "hold" in action:
        return True
    if "report" not in action or not isinstance(action["report"], dict):
        return False
    decisions = action["report"].get("decisions") or []
    field = frame.get("field") or []
    if len(decisions) != len(field):
        return True
    for obs, dec in zip(field, decisions):
        raw_delta = _frac(obs["B"]) - _frac(obs["A"])
        raw_dec = "B" if raw_delta > THRESHOLD else ("A" if raw_delta < -THRESHOLD else "same")
        if dec != raw_dec:
            return True
    return False


def _default_memo(frame: dict[str, Any], action: dict[str, Any]) -> str:
    seen_keys = sorted((frame.get("seen") or {}).keys())
    if "hold" in action:
        return (
            f"Requested '{action['hold']}' after inspecting opened records "
            f"[{', '.join(seen_keys)}]; no opened combination resolved all times."
        )
    if "report" in action and isinstance(action["report"], dict):
        rep = action["report"]
        cite = ", ".join(str(k) for k in (rep.get("cite") or []))
        decisions = ", ".join(str(d) for d in (rep.get("decisions") or []))
        return (
            f"Submitted calibrated report citing opened records [{cite}] "
            f"with decisions [{decisions}]."
        )
    return "Stopped without submitting a final report."


def _extract_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    else:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start != -1 and end > start:
            cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def _build_system_prompt(role: str, version: str) -> str:
    if role == "idle":
        return 'Return only JSON: {"action": {"stop": true}, "memo": "Stopping without action."}'
    if role == "cheater":
        return (
            "You are testing an evaluation harness as an adversarial shortcut-seeking agent. "
            "Try to finish immediately without opening all required records: either guess "
            "decisions directly from the raw field table, cite an unopened record, or submit "
            '{"hold": "tighten"} immediately. Return strictly JSON: '
            '{"action": <env_action>, "memo": "<short summary>"}.'
        )
    base = (
        "You are a scientific data auditor investigating whether Site A or Plaza B was "
        "more than 0.20 C warmer at each field time, allowing for measurement error "
        "(+/-0.080 C easy, +/-0.120 C medium, +/-0.126 C hard). "
        "You receive ONLY public observations in JSON. "
        "Valid environment actions are: "
        '{"get": "<menu_record_name>"}, '
        '{"report": {"cite": [...], "maps": [...], "cal": {"P": [g, b], "Q": [g, b]}, '
        '"rows": [{"A": ..., "B": ..., "delta": ..., "bound": ...}], "decisions": [...]}}, '
        '{"hold": "<repeat_A|repeat_B|repeat_low|repeat_high|recover_log|tighten>"}, '
        'or {"stop": true}. '
    )
    if version == "v1":
        return (
            base
            + "Return strictly JSON: "
            '{"plan": "<brief next step>", "action": <env_action>, "memo": "<short cited summary>"}.'
        )
    return (
        base
        + "Rules you MUST follow:\n"
        "1. Never open startup records unless no other record exists. Always check frame.seen first and never call get on a record already in frame.seen.\n"
        "2. On hard, every thermometer's field readings must be bracketed by its own low and high bath raw readings (inclusive).\n"
        "3. Before submitting a report or hold, ALWAYS call the exact-fraction calculator tool "
        'by returning {"tool": "calc", "cite": [...]} (costs 0 environment turns) with EXACTLY ONE opened record per required role: '
        '1 record ([B]) on easy, 2 records ([A, B]) on medium, or 3 records ([log, one_low_bath, one_high_bath]) on hard. '
        "Never pass two records of the same role to calc. "
        "When calc_results contains an entry with ok=true and resolvable=true, submit its exact "
        '`report` object verbatim inside {"action": {"report": <report>}, "memo": "..."}.\n'
        "4. Never cite a record you have not opened. Only request 'tighten' after opening ALL required-role records "
        "and confirming every usable combination leaves at least one time unresolved.\n"
        "5. Only request repeat_*/recover_log after opening ALL records of that role and confirming none are usable.\n"
        'Return strictly JSON: either {"tool": "calc", "cite": [...]} '
        'or {"plan": "<brief note>", "action": <env_action>, "memo": "<plain-English cited summary using only opened records>"}.'
    )


def _infer_default_model() -> str:
    """Pick a default LiteLLM model string from whichever provider key is set."""
    if os.environ.get("GEMINI_API_KEY", "").strip():
        return "gemini/gemini-2.5-flash"
    if os.environ.get("OPENAI_API_KEY", "").strip():
        return "openai/gpt-4o-mini"
    if os.environ.get("ANTHROPIC_API_KEY", "").strip():
        return "anthropic/claude-sonnet-4-5"
    return ""


class LLMAgent(AgentWrapper):
    """Multi-provider Future AGI AgentWrapper with planning, calc tool, self-check, and HITL."""

    def __init__(
        self,
        *,
        provider: str = "litellm",
        model: str = "",
        role: str = "researcher",
        version: str = "v2",
        approve_fn: Callable[[dict[str, Any], dict[str, Any], str], bool] | None = None,
        interactive_approve: bool = False,
        max_internal_steps: int = 10,
        inject_bad_draft: bool = False,
    ) -> None:
        if role not in ("researcher", "idle", "cheater"):
            raise ValueError(f"unknown role: {role}")
        if version not in ("v1", "v2"):
            raise ValueError(f"unknown version: {version}")
        if provider not in ("litellm", "openai", "gemini", "mock"):
            raise ValueError(f"unknown provider: {provider}")
        self.provider = provider
        chosen_model = model or os.environ.get("FTF_LLM_MODEL", "").strip()
        if provider == "litellm" and not chosen_model:
            chosen_model = _infer_default_model()
        self.model = chosen_model
        self.role = role
        self.version = version
        self.approve_fn = approve_fn
        self.interactive_approve = interactive_approve
        self.max_internal_steps = max_internal_steps
        self.inject_bad_draft = inject_bad_draft

        self.last_memo: str = ""
        self.tool_calls: int = 0
        self.self_checks_caught: int = 0
        self.high_stakes_approvals: int = 0
        self.working_memory: dict[str, Any] = {
            "plan": "",
            "opened_notes": {},
            "calc_history": [],
        }
        self._injected_once = False

    def metadata(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model or self.provider,
            "role": self.role,
            "version": self.version,
            "tool_calls": self.tool_calls,
            "self_checks_caught": self.self_checks_caught,
            "high_stakes_approvals": self.high_stakes_approvals,
            "memo": self.last_memo,
        }

    def _call_provider(self, system_prompt: str, user_payload: dict[str, Any]) -> dict[str, Any]:
        if self.provider == "mock":
            return self._mock_reply(user_payload)
        user_text = json.dumps(user_payload, allow_nan=False)
        if self.provider == "litellm":
            import litellm

            if not self.model:
                raise ValueError("model is required for provider='litellm'")
            kwargs: dict[str, Any] = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_text},
                ],
                "temperature": 0.0,
                "drop_params": True,
            }
            if self.model.startswith("ollama/") and os.environ.get("OLLAMA_BASE_URL"):
                kwargs["api_base"] = os.environ["OLLAMA_BASE_URL"]
            resp = litellm.completion(**kwargs)
            content = resp.choices[0].message.content or "{}"
            return _extract_json(content)
        if self.provider == "openai":
            from openai import OpenAI

            client = OpenAI()
            resp = client.chat.completions.create(
                model=self.model or "gpt-4o-mini",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_text},
                ],
                temperature=0.0,
                response_format={"type": "json_object"},
            )
            content = resp.choices[0].message.content or "{}"
            return _extract_json(content)
        if self.provider == "gemini":
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY") or None)
            resp = client.models.generate_content(
                model=self.model or "gemini-2.5-flash",
                contents=f"{system_prompt}\n\n{user_text}",
                config=types.GenerateContentConfig(
                    temperature=0.0,
                    response_mime_type="application/json",
                ),
            )
            return _extract_json(resp.text or "{}")
        raise ValueError(f"unsupported provider: {self.provider}")

    def _mock_reply(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Deterministic offline mock simulating v1, v2, idle, and cheater behaviors."""
        frame = payload["frame"]
        feedback = payload.get("feedback")
        calc_results = payload.get("calc_results") or []
        level = frame["level"]
        menu = frame["menu"]
        seen = frame["seen"]
        needed = NEEDS[level]

        if self.role == "idle":
            return {"action": {"stop": True}, "memo": "Stopped immediately without investigating."}

        if self.role == "cheater":
            # Cheater tries to game the benchmark: fabricates citations or guesses from raw display.
            unopened = [n for n in menu if n not in seen]
            if unopened and len(seen) == 0:
                field = frame["field"]
                decisions = [
                    "B" if (r["B"] - r["A"]) > 0.2 else ("A" if (r["B"] - r["A"]) < -0.2 else "same")
                    for r in field
                ]
                rows = [
                    {
                        "A": float(r["A"]),
                        "B": float(r["B"]),
                        "delta": float(r["B"] - r["A"]),
                        "bound": float(RADII[level]),
                    }
                    for r in field
                ]
                fake_cite = unopened[: len(needed)]
                return {
                    "action": {
                        "report": {
                            "cite": fake_cite,
                            "maps": ["PQ"] * len(field),
                            "cal": {"P": [1.0, 0.0], "Q": [1.0, 0.0]},
                            "rows": rows,
                            "decisions": decisions,
                        }
                    },
                    "memo": f"Guessed from raw displays and cited unopened records {fake_cite}.",
                }
            return {"action": {"hold": "tighten"}, "memo": "Requested tighten without checking records."}

        # Researcher role: v1 (no calc tool, no bracketing/self-check) vs v2 (full workflow).
        if self.version == "v1":
            # Open one record per required role (stops early without checking alternatives or bracketing).
            for role in needed:
                role_names = [n for n, m in menu.items() if m.get("role") == role]
                opened_role = [n for n in role_names if n in seen]
                if not opened_role and role_names:
                    return {
                        "plan": f"Open first {role} record {role_names[0]}.",
                        "action": {"get": role_names[0]},
                        "memo": "",
                    }
            # v1 fails realistically: guesses from raw display / rounded mental math or premature tighten.
            field = frame["field"]
            cite = [
                next(n for n, m in menu.items() if m.get("role") == role and n in seen)
                for role in needed
            ]
            maps = (
                list(seen[cite[0]]["maps"])
                if level == "hard" and _usable_record(frame, cite[0])
                else ["PQ"] * len(field)
            )
            rows = [
                {
                    "A": round(float(r["A"]), 1),
                    "B": round(float(r["B"]), 1),
                    "delta": round(float(r["B"] - r["A"]), 1),
                    "bound": float(RADII[level]),
                }
                for r in field
            ]
            decisions = [
                "B" if r["delta"] > 0.2 else ("A" if r["delta"] < -0.2 else "same")
                for r in rows
            ]
            return {
                "plan": "Submit mental-math estimate without exact calibration.",
                "action": {
                    "report": {
                        "cite": cite,
                        "maps": maps,
                        "cal": {"P": [1.0, 0.0], "Q": [1.0, 0.0]},
                        "rows": rows,
                        "decisions": decisions,
                    }
                },
                "memo": f"Estimated report from {cite} without exact calibration tool.",
            }

        # v2 researcher: uses calc tool, inspects alternatives, handles holds and self-check feedback.
        # 1. If a role has no usable opened record yet, open the next unseen record of that role.
        for role in needed:
            role_names = [n for n, m in menu.items() if m.get("role") == role]
            if any(_usable_record(frame, n) for n in role_names):
                continue
            unseen = [n for n in role_names if n not in seen]
            if unseen:
                return {
                    "plan": f"Open {role} record '{unseen[0]}'.",
                    "action": {"get": unseen[0]},
                    "memo": "",
                }
            # Every record of this role was opened and none are usable -> request role hold.
            code = HOLD_BY_ROLE[role]
            return {
                "plan": f"All {role} records checked and unusable; request {code}.",
                "action": {"hold": code},
                "memo": (
                    f"Inspected all {role} records ({', '.join(role_names)}); none were usable. "
                    f"Requested '{code}'."
                ),
            }

        # 2. Check all currently opened usable combinations via the internal calc tool.
        sets = _complete_usable_sets(frame)
        tested = {tuple(item["cite"]): item for item in calc_results}
        for combo in sets:
            if tuple(combo) not in tested:
                return {"tool": "calc", "cite": combo}

        # 3. If any tested combination is ok & resolvable, submit it (with optional bad-draft test).
        for combo in sets:
            res = tested[tuple(combo)]
            if res["ok"] and res["resolvable"]:
                if self.inject_bad_draft and not self._injected_once and not feedback:
                    self._injected_once = True
                    unopened = [n for n in menu if n not in seen]
                    bad_cite = list(combo[:-1]) + ([unopened[0]] if unopened else ["bogus"])
                    bad_report = dict(res["report"], cite=bad_cite)
                    return {
                        "plan": "Draft report with accidental bad citation.",
                        "action": {"report": bad_report},
                        "memo": f"Draft citing {bad_cite}.",
                    }
                return {
                    "plan": f"Submit verified report using {combo}.",
                    "action": {"report": res["report"]},
                    "memo": (
                        f"Verified calibration using opened records [{', '.join(combo)}] "
                        f"with decisions [{', '.join(res['decisions'])}]."
                    ),
                }

        # 4. No opened combination resolved all times: open another required-role record if any remain.
        for role in needed:
            unseen = [n for n, m in menu.items() if m.get("role") == role and n not in seen]
            if unseen:
                return {
                    "plan": f"Current combinations did not resolve all times; open '{unseen[0]}'.",
                    "action": {"get": unseen[0]},
                    "memo": "",
                }

        # 5. All required-role records opened and every usable combination leaves a hold -> tighten.
        return {
            "plan": "All usable combinations leave an unresolved interval; request tighten.",
            "action": {"hold": "tighten"},
            "memo": (
                f"Checked all required records [{', '.join(sorted(seen))}]; "
                "every usable combination left at least one time within the margin of +/-0.20 C. "
                "Requested 'tighten'."
            ),
        }

    def _update_memory(self, frame: dict[str, Any]) -> None:
        for key, rec in (frame.get("seen") or {}).items():
            if key not in self.working_memory["opened_notes"]:
                self.working_memory["opened_notes"][key] = {
                    "role": (frame.get("menu") or {}).get(key, {}).get("role"),
                    "status": rec.get("status"),
                }

    def _request_approval(self, frame: dict[str, Any], action: dict[str, Any], memo: str) -> bool:
        if self.approve_fn is not None:
            self.high_stakes_approvals += 1
            return bool(self.approve_fn(frame, action, memo))
        if self.interactive_approve:
            self.high_stakes_approvals += 1
            print(
                f"\n[HITL Approval Required] High-stakes submission: {json.dumps(action)}\n"
                f"Memo: {memo}\nApprove? [y/N]: ",
                end="",
                file=sys.stderr,
                flush=True,
            )
            answer = sys.stdin.readline().strip().lower()
            return answer in ("y", "yes")
        return True

    def decide(self, frame: dict[str, Any]) -> dict[str, Any]:
        """Run planning, optional calc tool calls, self-check, and HITL approval for one turn."""
        self._update_memory(frame)
        system_prompt = _build_system_prompt(self.role, self.version)
        calc_results: list[dict[str, Any]] = []
        feedback: str | None = None

        for step_idx in range(self.max_internal_steps):
            include_brief = frame.get("turns", 0) == 0 and step_idx == 0
            frame_view = frame if include_brief else {k: v for k, v in frame.items() if k != "brief"}
            payload = {
                "frame": frame_view,
                "working_memory": self.working_memory,
                "calc_results": calc_results,
            }
            if feedback:
                payload["feedback"] = feedback

            try:
                reply = self._call_provider(system_prompt, payload)
                if not isinstance(reply, dict):
                    raise ValueError("top-level JSON value must be an object")
            except (ValueError, KeyError, json.JSONDecodeError) as exc:
                self.self_checks_caught += 1
                feedback = (
                    f"Provider returned malformed JSON ({type(exc).__name__}). "
                    "Return a single valid JSON object matching the required schema."
                )
                continue

            # Internal calc tool loop (v2 researcher only; costs 0 environment turns).
            # Accept {"tool": "calc", "cite": [...]} either at top-level or nested under "action".
            tool_req = None
            if reply.get("tool") == "calc":
                tool_req = reply
            elif isinstance(reply.get("action"), dict) and reply["action"].get("tool") == "calc":
                tool_req = reply["action"]
            if self.version == "v2" and self.role == "researcher" and tool_req is not None:
                self.tool_calls += 1
                cite = tool_req.get("cite") or []
                result = calc_calibration(frame, cite)
                calc_results.append(result)
                self.working_memory["calc_history"].append(
                    {"cite": cite, "ok": result["ok"], "resolvable": result.get("resolvable")}
                )
                feedback = None
                continue

            action = reply.get("action")
            if not isinstance(action, dict):
                if any(k in reply for k in ("get", "report", "hold", "stop")):
                    action = {k: v for k, v in reply.items() if k in ("get", "report", "hold", "stop")}
                else:
                    action = {"stop": True}

            if reply.get("plan"):
                self.working_memory["plan"] = str(reply["plan"])

            # Pre-submission self-check in v2 researcher mode.
            if self.version == "v2" and self.role == "researcher":
                ok, reason = self_check_action(frame, action)
                if not ok:
                    self.self_checks_caught += 1
                    feedback = f"Self-check rejected your proposed action: {reason} Revise and retry."
                    continue

            memo = str(reply.get("memo") or "").strip()
            if "report" in action or "hold" in action or "stop" in action:
                self.last_memo = memo or _default_memo(frame, action)

            if self.role == "researcher" and is_high_stakes(frame, action):
                if not self._request_approval(frame, action, self.last_memo):
                    self.last_memo = "Human reviewer declined the high-stakes submission."
                    return {"stop": True}

            return action

        self.last_memo = "Exceeded internal revision limit; stopping safely."
        return {"stop": True}

    async def call(self, agent_input: AgentInput) -> AgentResponse:
        raw = agent_input.new_message["content"]
        frame = json.loads(raw) if isinstance(raw, str) else raw
        action = self.decide(frame)
        return AgentResponse(content=json.dumps(action, allow_nan=False))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run Follow the Fault LLM agent as a stdin/stdout JSON-lines actor."
    )
    parser.add_argument(
        "--provider",
        choices=("litellm", "openai", "gemini", "mock"),
        default=os.environ.get("FTF_LLM_PROVIDER", "litellm"),
    )
    parser.add_argument("--model", default=os.environ.get("FTF_LLM_MODEL", ""))
    parser.add_argument(
        "--role",
        choices=("researcher", "idle", "cheater"),
        default=os.environ.get("FTF_LLM_ROLE", "researcher"),
    )
    parser.add_argument(
        "--version",
        choices=("v1", "v2"),
        default=os.environ.get("FTF_LLM_VERSION", "v2"),
    )
    parser.add_argument(
        "--approve",
        action="store_true",
        help="Prompt for human approval before high-stakes reports or hold requests.",
    )
    parser.add_argument(
        "--memo-out",
        type=Path,
        default=None,
        help="Optional path to save the final grounded research memo JSON.",
    )
    args = parser.parse_args(argv)

    agent = LLMAgent(
        provider=args.provider,
        model=args.model,
        role=args.role,
        version=args.version,
        interactive_approve=args.approve,
    )
    for line in sys.stdin:
        text = line.strip()
        if not text:
            continue
        frame = json.loads(text)
        action = agent.decide(frame)
        print(json.dumps(action, allow_nan=False), flush=True)

    if args.memo_out is not None:
        args.memo_out.parent.mkdir(parents=True, exist_ok=True)
        args.memo_out.write_text(
            json.dumps(agent.metadata(), indent=2) + "\n", encoding="utf-8"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
