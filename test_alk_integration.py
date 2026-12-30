"""Tests for Future AGI tracing (offline + cloud opt-in) and fi.alk.evals integration."""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import fi_instrumentation
from fi_instrumentation import TracerProvider
from fi_instrumentation.fi_types import ProjectType

import alk_evals
import alk_local
from assessment import admitted_pair
from benchmark import trace_check
from controls import practice
from run import run_agent

ROOT = Path(__file__).resolve().parent


class AlkIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="ftf-alk-test-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_offline_session_uses_register_locally_and_passes_trace_check(self) -> None:
        env = {"FI_API_KEY": "", "FI_SECRET_KEY": "", "FTF_FI_CLOUD": "1"}
        with mock.patch.dict(os.environ, env, clear=False):
            self.assertFalse(alk_local.cloud_tracing_enabled())
            outdir = self.root / "offline-ep"
            case = dict(admitted_pair("easy", 839479)[0], direct_only=True)
            record = asyncio.run(run_agent(case, outdir, "alt"))
            self.assertTrue(record["passed"])
            self.assertTrue((outdir / "spans.jsonl").is_file())
            trace_check(outdir, record, live=True)

    def test_cloud_mode_calls_register_and_still_writes_local_spans(self) -> None:
        env = {
            "FI_API_KEY": "test-api-key",
            "FI_SECRET_KEY": "test-secret-key",
            "FI_PROJECT_NAME": "follow-the-fault-test",
            "FTF_FI_CLOUD": "1",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            self.assertTrue(alk_local.cloud_tracing_enabled())

            def fake_register(**kwargs):
                return TracerProvider(verbose=False)

            with mock.patch.object(
                fi_instrumentation, "register", side_effect=fake_register
            ) as reg_mock:
                outdir = self.root / "cloud-ep"
                case = dict(admitted_pair("easy", 839479)[0], direct_only=True)
                record = asyncio.run(run_agent(case, outdir, "alt"))
                self.assertTrue(record["passed"])
                reg_mock.assert_called_once_with(
                    project_name="follow-the-fault-test",
                    project_type=ProjectType.OBSERVE,
                    batch=True,
                    set_global_tracer_provider=False,
                    verbose=False,
                )
                self.assertTrue((outdir / "spans.jsonl").is_file())
                trace_check(outdir, record, live=True)

        with mock.patch.dict(os.environ, {**env, "FTF_FI_CLOUD": "0"}, clear=False):
            self.assertFalse(alk_local.cloud_tracing_enabled())

    def test_alk_evals_offline_pass_miscite_and_hold(self) -> None:
        env = {"FI_API_KEY": "", "FI_SECRET_KEY": ""}
        with mock.patch.dict(os.environ, env, clear=False):
            # 1. Passing direct report.
            passing_rec = json.loads(
                (ROOT / "evidence" / "direct" / "example.json").read_text(encoding="utf-8")
            )
            res = alk_evals.evaluate_episode(passing_rec)
            self.assertTrue(res["deterministic_passed"])
            self.assertTrue(res["all_local_passed"])
            self.assertEqual(res["alk_faithfulness"]["status"], "skipped")
            by_name = {item["name"]: item for item in res["alk_local_evals"]}
            self.assertTrue(by_name["json_schema"]["passed"])
            self.assertTrue(by_name["contains_all"]["passed"])
            self.assertTrue(by_name["contains_none"]["passed"])

            # 2. Miscite / hallucinated memo naming an unopened record ("early").
            miscite_memo = (
                "Submitted report citing records [warm, cool, log, early] "
                "based on all bath checks."
            )
            bad_res = alk_evals.evaluate_episode(passing_rec, memo=miscite_memo)
            bad_by_name = {item["name"]: item for item in bad_res["alk_local_evals"]}
            self.assertFalse(bad_by_name["contains_none"]["passed"])
            self.assertFalse(bad_res["all_local_passed"])

            # 3. Valid hold episode.
            hold_case = dict(practice("easy", 0, 0), direct_only=True)
            hold_dir = self.root / "hold-ep"
            hold_rec = asyncio.run(run_agent(hold_case, hold_dir, "alt"))
            self.assertTrue(hold_rec["passed"])
            self.assertIn("hold", hold_rec["report"])
            hold_eval = alk_evals.evaluate_episode(hold_rec)
            self.assertTrue(hold_eval["deterministic_passed"])
            self.assertTrue(hold_eval["all_local_passed"])

    def test_alk_evals_cloud_faithfulness_mocked(self) -> None:
        passing_rec = json.loads(
            (ROOT / "evidence" / "direct" / "example.json").read_text(encoding="utf-8")
        )
        real_evaluate = alk_evals.evaluate
        cloud_calls: list[tuple[tuple, dict]] = []

        def fake_evaluate(*args, **kwargs):
            if args and args[0] == "faithfulness":
                cloud_calls.append((args, kwargs))
                return SimpleNamespace(
                    score=0.97,
                    passed=True,
                    latency_ms=12.5,
                    reason="All cited claims are supported by context.",
                    error=None,
                )
            return real_evaluate(*args, **kwargs)

        with mock.patch.object(alk_evals, "evaluate", side_effect=fake_evaluate):
            res = alk_evals.evaluate_episode(passing_rec, run_cloud_nli=True)

        self.assertEqual(len(cloud_calls), 1)
        args, kwargs = cloud_calls[0]
        self.assertEqual(args[0], "faithfulness")
        self.assertIn("output", kwargs)
        self.assertIn("context", kwargs)
        self.assertIn("Field readings:", kwargs["context"])
        self.assertEqual(res["alk_faithfulness"]["status"], "completed")
        self.assertAlmostEqual(res["alk_faithfulness"]["score"], 0.97)
        self.assertTrue(res["alk_faithfulness"]["passed"])

    def test_alk_evals_cli_on_shipped_example(self) -> None:
        out_json = self.root / "eval-out.json"
        env = {**os.environ, "FI_API_KEY": "", "FI_SECRET_KEY": ""}
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "alk_evals.py"),
                str(ROOT / "evidence" / "direct" / "example.json"),
                "--out",
                str(out_json),
            ],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("example.json", proc.stdout)
        saved = json.loads(out_json.read_text(encoding="utf-8"))
        self.assertTrue(saved["deterministic_passed"])
        self.assertTrue(saved["all_local_passed"])


if __name__ == "__main__":
    unittest.main()
