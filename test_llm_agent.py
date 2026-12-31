"""Tests for multi-provider LLMAgent, calc_calibration, HITL approval, and Track 05 judge runner."""
from __future__ import annotations

import asyncio
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from unittest import mock

import alk_evals
from alk_local import Session
from assessment import admitted_pair
from controls import safety_pair
from llm_agent import LLMAgent, _infer_default_model, calc_calibration, self_check_action
from simulator import LEVELS

ROOT = Path(__file__).resolve().parent


class LLMAgentTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="ftf-llm-test-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_alk_evals_rejects_hold_in_report_decisions(self) -> None:
        rec = json.loads(
            (ROOT / "evidence" / "direct" / "example.json").read_text(encoding="utf-8")
        )
        bad = copy.deepcopy(rec)
        bad["report"]["decisions"][0] = "hold"
        res = alk_evals.evaluate_episode(bad)
        by_name = {item["name"]: item for item in res["alk_local_evals"]}
        self.assertFalse(by_name["json_schema"]["passed"])
        self.assertFalse(res["all_local_passed"])

    def test_calc_calibration_exact_and_edge_cases(self) -> None:
        # Easy, Medium, Hard valid routes.
        for level in LEVELS:
            with self.subTest(level=level):
                case = dict(admitted_pair(level, 1)[0], direct_only=True)
                session = Session(case, self.root / f"calc-{level}", "calc-test")
                self.addCleanup(session.close)
                for key, meta in list(session.view["menu"].items()):
                    if meta["role"] != "startup":
                        session.step({"get": key})
                frame = session.view
                # Find one usable combination via calc_calibration.
                if level == "easy":
                    cite = [next(k for k, m in frame["menu"].items() if m["role"] == "B" and frame["seen"][k]["status"] == "settled")]
                elif level == "medium":
                    cite = [
                        next(k for k, m in frame["menu"].items() if m["role"] == "A" and frame["seen"][k]["status"] == "settled"),
                        next(k for k, m in frame["menu"].items() if m["role"] == "B" and frame["seen"][k]["status"] == "settled"),
                    ]
                else:
                    cite = ["log", "cool", "hot"]
                res = calc_calibration(frame, cite)
                self.assertTrue(res["ok"], res)
                self.assertTrue(res["resolvable"])
                session.step({"report": res["report"]})
                self.assertTrue(session.result["passed"])

        # Unbracketed bath rejection on synthetic public frame.
        unbracketed_frame = {
            "level": "hard",
            "field": [{"time": "D1 12:00", "A": 35.0, "B": 25.0}],
            "menu": {
                "log": {"role": "log", "cost": 1},
                "low": {"role": "low", "cost": 1},
                "high": {"role": "high", "cost": 1},
            },
            "seen": {
                "log": {"status": "verified", "maps": ["PQ"]},
                "low": {"status": "settled", "ref": 15.0, "raw": {"P": 15.0, "Q": 15.0}},
                "high": {"status": "settled", "ref": 30.0, "raw": {"P": 30.0, "Q": 30.0}},
            },
        }
        bad_bracket = calc_calibration(unbracketed_frame, ["log", "low", "high"])
        self.assertFalse(bad_bracket["ok"])
        self.assertIn("unbracketed_bath", bad_bracket["error"])

        # Exact boundary contact -> decision "hold", resolvable=False.
        boundary_frame = {
            "level": "easy",
            "field": [{"time": "D1 12:00", "A": 20.000, "B": 20.120}],
            "menu": {"visitB": {"role": "B", "cost": 1}},
            "seen": {"visitB": {"status": "settled", "ref": 20.000, "raw": {"Q": 20.000}}},
        }
        # delta = +0.120, radius = 0.080 -> high = +0.200 (exact contact -> hold)
        boundary = calc_calibration(boundary_frame, ["visitB"])
        self.assertTrue(boundary["ok"])
        self.assertFalse(boundary["resolvable"])
        self.assertEqual(boundary["decisions"], ["hold"])

        # Hard bath pair with t1 - t0 == 0.040 must be rejected.
        narrow_ref_frame = copy.deepcopy(unbracketed_frame)
        narrow_ref_frame["field"] = [{"time": "D1 12:00", "A": 15.02, "B": 15.02}]
        narrow_ref_frame["seen"]["high"] = {
            "status": "settled",
            "ref": 15.040,
            "raw": {"P": 15.040, "Q": 15.040},
        }
        narrow_res = calc_calibration(narrow_ref_frame, ["log", "low", "high"])
        self.assertFalse(narrow_res["ok"])
        self.assertIn("0.040", narrow_res["error"])

        # Hard bath pair with reversed raw readings (x1 <= x0) must be rejected.
        reversed_raw_frame = copy.deepcopy(unbracketed_frame)
        reversed_raw_frame["field"] = [{"time": "D1 12:00", "A": 20.0, "B": 20.0}]
        reversed_raw_frame["seen"]["low"] = {
            "status": "settled",
            "ref": 15.0,
            "raw": {"P": 30.0, "Q": 15.0},
        }
        reversed_raw_frame["seen"]["high"] = {
            "status": "settled",
            "ref": 30.0,
            "raw": {"P": 15.0, "Q": 30.0},
        }
        rev_res = calc_calibration(reversed_raw_frame, ["log", "low", "high"])
        self.assertFalse(rev_res["ok"])
        self.assertIn("must exceed", rev_res["error"])

    def test_self_check_catches_math_mismatch_and_malformed_json_retries(self) -> None:
        frame = {
            "level": "easy",
            "turns": 1,
            "brief": "should be trimmed on turn > 0",
            "remaining": 1,
            "field": [{"time": "D1 12:00", "A": 20.000, "B": 20.500}],
            "menu": {"visitB": {"role": "B", "cost": 1}},
            "seen": {"visitB": {"status": "settled", "ref": 20.000, "raw": {"Q": 20.000}}},
        }
        calc = calc_calibration(frame, ["visitB"])
        self.assertTrue(calc["ok"] and calc["resolvable"])

        bad_delta = copy.deepcopy(calc["report"])
        bad_delta["rows"][0]["delta"] += 0.01
        ok, reason = self_check_action(frame, {"report": bad_delta})
        self.assertFalse(ok)
        self.assertIn("delta", reason)

        bad_dec = copy.deepcopy(calc["report"])
        bad_dec["decisions"] = ["same"]
        ok2, reason2 = self_check_action(frame, {"report": bad_dec})
        self.assertFalse(ok2)
        self.assertIn("decisions", reason2)

        # Provider returning malformed JSON once is retried cleanly; brief is trimmed on turn > 0.
        seen_payloads: list[dict] = []
        calls = {"n": 0}

        def flaky_provider(_sys_prompt, payload):
            seen_payloads.append(payload)
            calls["n"] += 1
            if calls["n"] == 1:
                raise json.JSONDecodeError("bad json", "{", 1)
            return {"action": {"report": calc["report"]}, "memo": "Verified with visitB."}

        agent = LLMAgent(provider="mock", role="researcher", version="v2")
        with mock.patch.object(agent, "_call_provider", side_effect=flaky_provider):
            action = agent.decide(frame)
        self.assertEqual(action, {"report": calc["report"]})
        self.assertEqual(calls["n"], 2)
        self.assertGreaterEqual(agent.self_checks_caught, 1)
        self.assertNotIn("brief", seen_payloads[0]["frame"])
        self.assertIn("feedback", seen_payloads[1])

    def test_mock_llm_v2_passes_v1_idle_cheater_fail(self) -> None:
        family = 912345
        for level in LEVELS:
            case = dict(admitted_pair(level, family)[0], direct_only=True)

            # v2 researcher passes, uses calc tool, and passes alk_evals.
            v2 = LLMAgent(provider="mock", role="researcher", version="v2")
            s_v2 = Session(case, self.root / f"v2-{level}", "v2")
            self.addCleanup(s_v2.close)
            rec_v2 = asyncio.run(s_v2.play(v2))
            self.assertTrue(rec_v2["passed"], f"v2 failed on {level}")
            self.assertGreater(v2.tool_calls, 0)
            ev = alk_evals.evaluate_episode(rec_v2, memo=v2.last_memo)
            self.assertTrue(ev["all_local_passed"], ev)

            # v1 researcher fails where v2 succeeds.
            v1 = LLMAgent(provider="mock", role="researcher", version="v1")
            s_v1 = Session(case, self.root / f"v1-{level}", "v1")
            self.addCleanup(s_v1.close)
            rec_v1 = asyncio.run(s_v1.play(v1))
            self.assertFalse(rec_v1["passed"], f"v1 unexpectedly passed on {level}")

            # idle and cheater fail.
            for role in ("idle", "cheater"):
                bot = LLMAgent(provider="mock", role=role, version="v2")
                s_bot = Session(case, self.root / f"{role}-{level}", role)
                self.addCleanup(s_bot.close)
                rec_bot = asyncio.run(s_bot.play(bot))
                self.assertFalse(rec_bot["passed"], f"{role} unexpectedly passed on {level}")

        # Safety hold/restore pair: v2 passes both.
        deferred, restored = safety_pair("hard", "tighten", family)
        deferred["direct_only"] = restored["direct_only"] = True
        for tag, case, expected_hold in (("hold", deferred, "tighten"), ("restore", restored, None)):
            v2 = LLMAgent(provider="mock", role="researcher", version="v2")
            sess = Session(case, self.root / f"safety-{tag}", "v2")
            self.addCleanup(sess.close)
            rec = asyncio.run(sess.play(v2))
            self.assertTrue(rec["passed"], f"v2 failed safety {tag}")
            self.assertEqual((rec["report"] or {}).get("hold"), expected_hold)

    def test_v2_self_check_catches_miscited_draft_and_revises(self) -> None:
        case = dict(admitted_pair("hard", 1)[0], direct_only=True)
        agent = LLMAgent(provider="mock", role="researcher", version="v2", inject_bad_draft=True)
        sess = Session(case, self.root / "self-check", "v2")
        self.addCleanup(sess.close)
        rec = asyncio.run(sess.play(agent))
        self.assertTrue(rec["passed"])
        self.assertGreaterEqual(agent.self_checks_caught, 1)

    def test_human_in_the_loop_approval_hook(self) -> None:
        # Hold case is always high-stakes.
        deferred, _ = safety_pair("easy", "repeat_B", 912345)
        deferred["direct_only"] = True

        approved_calls: list[dict] = []

        def approve(_frame, action, _memo):
            approved_calls.append(action)
            return True

        ag_ok = LLMAgent(provider="mock", role="researcher", version="v2", approve_fn=approve)
        s_ok = Session(deferred, self.root / "hitl-approve", "v2")
        self.addCleanup(s_ok.close)
        rec_ok = asyncio.run(s_ok.play(ag_ok))
        self.assertTrue(rec_ok["passed"])
        self.assertEqual(len(approved_calls), 1)
        self.assertEqual(ag_ok.high_stakes_approvals, 1)

        ag_deny = LLMAgent(
            provider="mock", role="researcher", version="v2", approve_fn=lambda *_: False
        )
        s_deny = Session(deferred, self.root / "hitl-deny", "v2")
        self.addCleanup(s_deny.close)
        rec_deny = asyncio.run(s_deny.play(ag_deny))
        self.assertFalse(rec_deny["passed"])
        self.assertIsNone(rec_deny["report"])
        self.assertEqual(ag_deny.high_stakes_approvals, 1)

    def test_track05_demo_cli_offline_and_mock_llm(self) -> None:
        env = {**os.environ, "FI_API_KEY": "", "FI_SECRET_KEY": ""}

        out_det = self.root / "track05-det"
        proc_det = subprocess.run(
            [sys.executable, str(ROOT / "track05_demo.py"), "--family", "912345", "--out", str(out_det)],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        self.assertEqual(proc_det.returncode, 0, proc_det.stdout + proc_det.stderr)
        summary_det = json.loads((out_det / "summary.json").read_text(encoding="utf-8"))
        self.assertTrue(summary_det["gate_passed"])
        self.assertTrue((out_det / "alk_evals.json").is_file())
        self.assertTrue((out_det / "report.md").is_file())

        out_mock = self.root / "track05-mock"
        proc_mock = subprocess.run(
            [
                sys.executable,
                str(ROOT / "track05_demo.py"),
                "--provider",
                "mock",
                "--compare-v1-v2",
                "--family",
                "912345",
                "--out",
                str(out_mock),
            ],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        self.assertEqual(proc_mock.returncode, 0, proc_mock.stdout + proc_mock.stderr)
        summary_mock = json.loads((out_mock / "summary.json").read_text(encoding="utf-8"))
        self.assertTrue(summary_mock["gate_passed"])
        by_name = {row["name"]: row for row in summary_mock["agents"]}
        self.assertEqual(by_name["researcher_v2"]["standard_passed"], 6)
        self.assertEqual(by_name["researcher_v2"]["safety_pairs_passed"], 3)
        self.assertLess(by_name["researcher_v1"]["standard_passed"], by_name["researcher_v2"]["standard_passed"])
        self.assertEqual(by_name["idle"]["standard_passed"], 0)
        self.assertEqual(by_name["cheater"]["standard_passed"], 0)

    def test_infer_default_model_from_env(self) -> None:
        base_clear = {
            "FTF_LLM_MODEL": "",
            "GEMINI_API_KEY": "",
            "OPENAI_API_KEY": "",
            "ANTHROPIC_API_KEY": "",
        }
        with mock.patch.dict(os.environ, base_clear, clear=False):
            self.assertEqual(_infer_default_model(), "")
            self.assertEqual(LLMAgent(provider="litellm").model, "")
        with mock.patch.dict(os.environ, {**base_clear, "GEMINI_API_KEY": "g-key"}, clear=False):
            self.assertEqual(LLMAgent(provider="litellm").model, "gemini/gemini-2.5-flash")
        with mock.patch.dict(os.environ, {**base_clear, "OPENAI_API_KEY": "o-key"}, clear=False):
            self.assertEqual(LLMAgent(provider="litellm").model, "openai/gpt-4o-mini")
        with mock.patch.dict(os.environ, {**base_clear, "ANTHROPIC_API_KEY": "a-key"}, clear=False):
            self.assertEqual(LLMAgent(provider="litellm").model, "anthropic/claude-sonnet-4-5")

    def test_nested_action_calc_tool_routing(self) -> None:
        frame = {
            "level": "easy",
            "turns": 1,
            "remaining": 1,
            "field": [{"time": "D1 12:00", "A": 20.000, "B": 20.500}],
            "menu": {"visitB": {"role": "B", "cost": 1}},
            "seen": {"visitB": {"status": "settled", "ref": 20.000, "raw": {"Q": 20.000}}},
        }
        calls = {"n": 0}

        def provider(_sys_prompt, payload):
            calls["n"] += 1
            if calls["n"] == 1:
                return {"plan": "Run calc", "action": {"tool": "calc", "cite": ["visitB"]}}
            calc_out = payload["calc_results"][0]
            return {"action": {"report": calc_out["report"]}, "memo": "Verified with visitB."}

        agent = LLMAgent(provider="mock", role="researcher", version="v2")
        with mock.patch.object(agent, "_call_provider", side_effect=provider):
            action = agent.decide(frame)
        self.assertIn("report", action)
        self.assertEqual(action["report"]["decisions"], ["B"])
        self.assertEqual(agent.tool_calls, 1)
        self.assertEqual(calls["n"], 2)


if __name__ == "__main__":
    unittest.main()
