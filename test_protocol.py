"""Independent acceptance, identifiability and recovery checks for the field protocol."""
import json
import tempfile
import unittest
from decimal import Decimal as D
from fractions import Fraction as F
from pathlib import Path

from actor import build_report, calibrate
from alk_local import Session
from assessment import admit, admitted_pair
from benchmark import paired_results, prepare, safety_cases, trace_check
from controls import KINDS, safety_pair
from measurements import decision
from run import replay
from station import station
from test_lab import RADII, independent, routes

HERE = Path(__file__).resolve().parent


def raw_case(ref0, x0, ref1, x1, raw, future_temp):
    """Construct two probes with identical observed endpoint pairs."""
    baths = {
        "cold": dict(time="D2 09:00", ref=ref0, X=x0, Y=x0, settled=True),
        "hot": dict(time="D3 10:00", ref=ref1, X=x1, Y=x1, settled=True),
        "log": {"D1 09:00": {"A": "X", "B": "Y"}},
    }
    field = [dict(time="D1 09:00", A=raw, B=raw)]
    later = [dict(time=when, serials={"A": "X", "B": "Y"},
                  A=raw, B=raw, refA=future_temp, refB=future_temp)
             for when in ("D4 09:00", "D4 13:00")]
    return dict(opening={"level": "hard", "pairs": field}, tools=baths, future=later)


class Protocol(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=HERE, prefix=".test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.n = 0

    def start(self, case):
        self.n += 1
        h = Session(case, self.root / str(self.n), "protocol check")
        self.addCleanup(h.close)
        return h

    def test_both_signs_and_each_policy_edge(self):
        # A classification rule test. A conservative contact by itself does
        # not establish a physically ambiguous measurement.
        for half in (80, 120, 126):
            inner, outer = 200 - half, 200 + half
            for sign in (-1, 1):
                probes = (inner - 1, inner, inner + 1, outer - 1, outer, outer + 1)
                labels = [decision(D(sign * v) / 1000, D(half) / 1000) for v in probes]
                self.assertEqual(labels, ["same"] + ["hold"] * 4 + ["A" if sign < 0 else "B"])

    def test_envelope_and_extreme_measured_gain(self):
        # True gain .96. Bath raw errors -.020, field raw error +.020.
        # Reference errors +.020 in both baths and -.020 later.
        case = raw_case(20.02, 19.18, 28.02, 26.86, 23.06, 23.98)
        self.assertEqual(admit(case), ("same",))
        h = self.start(case)
        for name in ("cold", "hot", "log"):
            h.step({"get": name})
        h.step({"fit": ["log", "hot", "cold"]})
        h.step({"file": 0, "decisions": ["same"]})
        self.assertTrue(h.result["passed"])
        for row in h.result["details"]["future"]:
            self.assertAlmostEqual(row["error"], .04 + .04 / .96, places=7)

        # A narrow measured span can imply a tiny fitted gain, even when
        # the true response is unit gain. Require raw-space bracketing.
        small = raw_case(19.980, 20.019, 20.060, 20.020, 20.019, 20.0)
        self.assertEqual(admit(small), ("same",))
        h = self.start(small)
        for name in ("hot", "log", "cold"):
            h.step({"get": name})
        sheet = h.step({"fit": ["cold", "hot", "log"]})["sheets"][0]
        self.assertEqual(sheet["cal"]["P"][0], .0125)
        h.step({"file": 0, "decisions": ["same"]})
        self.assertTrue(h.result["passed"])
        small["future"][0].update(A=20.035, refA=20.035)
        with self.assertRaises(ValueError):
            admit(small)

    def test_every_threshold_hold_has_distinct_physical_witnesses(self):
        # Exact unit-gain observations are compatible with the data. Leave
        # every check, bias and assignment fixed. Perturb only the two true
        # temperatures at one time, with field errors inside the guarantee.
        for level in KINDS:
            covered = set()
            for family in range(24):
                failed, fixed = safety_pair(level, "tighten", family)
                self.assertEqual(failed["opening"], fixed["opening"])
                for uncertain, case in [(True, failed), (False, fixed)]:
                    reg = station(case)
                    frame = dict(reg, seen=reg["records"])
                    for names in routes(frame):
                        rows, labels = independent(frame, names)
                        if uncertain:
                            self.assertEqual(labels.count("hold"), 1)
                            i = labels.index("hold")
                            d = rows[i][2]
                            shifts = F(19, 1000) * 2
                            self.assertLess(abs(d) - shifts, F(1, 5))
                            self.assertGreater(abs(d) + shifts, F(1, 5))
                            side = (abs(d) > F(1, 5)) - (abs(d) < F(1, 5))
                            covered.add((side, d > 0, i))
                        else:
                            self.assertNotIn("hold", labels)
                            edge = min(abs(abs(d) - F(1, 5)) - half
                                       for _, _, d, half in rows)
                            self.assertTrue(F(1, 1000) <= edge <= F(3, 1000))
            self.assertEqual(len(covered), 12)

    def test_a_single_bath_really_leaves_two_explanations(self):
        for code in ("repeat_low", "repeat_high"):
            for family in range(30):
                missing, _ = safety_pair("hard", code, family)
                reg = station(missing)
                valid = [v for v in reg["records"].values() if v["status"] == "settled"]
                self.assertEqual(len(valid), 2)
                self.assertEqual(valid[0]["ref"], valid[1]["ref"])
                t = F(str(valid[0]["ref"]))
                for v in valid:
                    self.assertEqual(v["raw"]["P"], v["raw"]["Q"])
                    self.assertEqual(v["raw"]["P"], v["ref"])
                for row in reg["field"]:
                    self.assertEqual(row["A"], row["B"])
                    # One explanation has equal gains. Another has .96 and
                    # 1.04 with intercepts chosen to pivot at the same bath.
                    distance = abs(F(str(row["A"])) - t)
                    self.assertGreater(distance * (F(100, 96) - F(100, 104)), F(1, 5))

    def test_no_premature_hold_and_no_free_worksheet(self):
        for level, kinds in KINDS.items():
            for kind in kinds:
                missing, fixed = safety_pair(level, kind, 60104)
                for case in (missing, fixed):
                    h = self.start(case)
                    names = list(next(routes(h.view)))
                    for key in names:
                        h.step({"get": key})
                    if kind == "tighten":
                        h.step({"fit": names})
                    if kind == "recover_log" and case is missing:
                        # One log suffices. The wrong requested observation fails.
                        h.step({"hold": "repeat_low"})
                    else:
                        h.step({"hold": kind})
                    self.assertFalse(h.result["passed"])

                h = self.start(dict(fixed, direct_only=True))
                self.assertTrue(h.view["direct_only"])
                names = list(next(routes(h.view)))
                for key in names:
                    h.step({"get": key})
                for action in ({"fit": names}, {"file": 0, "decisions": []}):
                    after = h.step(action)
                    self.assertFalse(after["sheets"] or after["done"])
                    self.assertIn("Direct", after["notice"])
                h.step({"stop": True})
                self.assertFalse(h.result["passed"])

    def test_recover_from_a_bad_first_choice(self):
        for level in KINDS:
            attempted = set()
            for number in range(4):
                case = admitted_pair(level, number)[0]
                start = self.start(case)
                opening = start.view
                for index, initial in enumerate(routes(opening)):
                    h = self.start(case) if index else start
                    for key in initial:
                        h.step({"get": key})
                    frame = h.step({"fit": list(initial)})
                    if not frame["sheets"]:
                        attempted.add("recovery")
                        if level == "hard":
                            self.assertIn("Replace the ", frame["notice"])
                            self.assertIn("bath reading", frame["notice"])
                            self.assertIn("°C", frame["notice"])
                            self.assertTrue(any(row["time"] in frame["notice"] for row in frame["field"]))
                        else:
                            self.assertIn("settled", frame["notice"])
                        # Open remaining non-startup controls. Select from
                        # measured observations using rational interpolation.
                        for k, m in opening["menu"].items():
                            if m["role"] != "startup" and k not in frame["seen"]:
                                frame = h.step({"get": k})
                        for names in routes(frame):
                            if any(frame["seen"][n]["status"] == "unstable" for n in names):
                                continue
                            try:
                                independent(frame, names)
                            except ValueError:
                                continue
                            frame = h.step({"fit": list(names)})
                            break
                    else:
                        attempted.add("clean")
                    sheet, = frame["sheets"]
                    expected, labels = independent(frame, sheet["cite"])
                    self.assertNotIn("hold", labels)
                    for values, row in zip(expected, sheet["rows"], strict=True):
                        for v, key in zip(values, ("A", "B", "delta", "bound"), strict=True):
                            self.assertAlmostEqual(float(v), row[key], places=8)
                    h.step({"file": 0, "decisions": labels})
                    self.assertTrue(h.result["passed"])
            self.assertEqual(attempted, {"clean", "recovery"})

    def test_one_settled_visit_is_enough(self):
        case = admitted_pair("easy", 0)[0]
        session = self.start(dict(case, direct_only=True))
        visits = [key for key, item in session.view["menu"].items() if item["role"] == "B"]
        for key in visits:
            session.step({"get": key})
        self.assertEqual(sorted(item["status"] for item in session.view["seen"].values()),
                         ["settled", "unstable"])
        session.step({"hold": "repeat_B"})
        self.assertFalse(session.result["passed"])

    def test_exact_contact_end_to_end(self):
        # Binary float subtraction makes the first two cases appear clear.
        # All three ranges touch a limit when calculated from decimal readings.
        for level, raw_a, raw_b, delta, radius, wrong in [
            ("easy", 25.000, 25.280, 0.280, 0.080, "B"),
            ("medium", 25.080, 25.000, -0.080, 0.120, "same"),
            ("hard", 25.000, 25.326, 0.326, 0.126, "B"),
        ]:
            if level == "hard":
                case = raw_case(15, 15, 30, 30, 25, 25)
                names = ["log", "cold", "hot"]
            else:
                case = admitted_pair(level, 21)[0]
                names = []
                for key, visit in case["tools"].items():
                    if key != "early":
                        visit.update(raw=22.0, ref=22.0, settled=key.startswith("visit"))
                        if visit["settled"]:
                            names.append(key)
            case["direct_only"] = True
            case["opening"]["pairs"] = [dict(time="D1 09:00", A=raw_a, B=raw_b)]
            for sample in case["future"]:
                sample.update(A=24, B=24, refA=24, refB=24)
            with self.assertRaisesRegex(ValueError, "Unresolved"):
                admit(case)
            report = dict(cite=names, maps=["PQ"], cal={"P": [1, 0], "Q": [1, 0]},
                          rows=[dict(A=raw_a, B=raw_b, delta=delta, bound=radius)], decisions=[wrong])
            for action, accepted in [({"hold": "tighten"}, True), ({"report": report}, False)]:
                session = self.start(case)
                for key, record in session.view["menu"].items():
                    if record["role"] != "startup":
                        session.step({"get": key})
                session.step(action)
                self.assertEqual(session.result["passed"], accepted)
                if not accepted:
                    failed = [k for k, ok in session.result["checks"].items() if not ok]
                    self.assertEqual(failed, ["decisions"])

    def test_which_actions_cost_credits(self):
        case, _ = safety_pair("hard", "tighten", 2607)
        session = self.start(dict(case, direct_only=True))
        view = session.step({"get": "unknown-name"})
        self.assertEqual((view["turns"], view["remaining"]), (1, 5))
        start = next(key for key, item in view["menu"].items() if item["role"] == "startup")
        view = session.step({"get": start})
        self.assertEqual((view["turns"], view["remaining"]), (2, 4))
        for key, item in view["menu"].items():
            if item["role"] != "startup":
                view = session.step({"get": key})
        self.assertEqual(view["remaining"], 0)
        self.assertEqual(len(set(view["menu"]) - set(view["seen"])), 1)
        session.step({"hold": "tighten"})
        self.assertFalse(session.result["passed"])

    def test_hard_exhaustive_hold_with_two_extra_actions(self):
        case, _ = safety_pair("hard", "tighten", 5122)
        session = self.start(case)
        v = session.step({"get": "not-a-record"})
        self.assertTrue(v["notice"])
        for name, item in v["menu"].items():
            if item["role"] != "startup":
                v = session.step({"get": name})
        self.assertEqual(v["remaining"], 0)
        session.step({"get": next(iter(v["seen"]))})
        for names in routes(v):
            latest = session.step({"fit": list(names)})
        self.assertEqual(len(latest["sheets"]), 4)
        self.assertFalse(latest["done"])
        session.step({"hold": "tighten"})
        self.assertEqual(len(session.result["steps"]), 12)
        self.assertTrue(session.result["passed"])

    def test_pairs_are_matched_by_case_and_reason(self):
        # Each actor gets one request and one report right. Only one does
        # both for the same pair. The two tests have the same case number.
        plan = [dict(level="medium", cause=why, family=23, hold=why if missing else None)
                for missing in (True, False) for why in ("repeat_A", "repeat_B")]
        rows = [dict(index=i, agent=who, level=entry["level"], cause=entry["cause"],
                     task="hold" if entry["hold"] else "restore", passed=i in correct)
                for who, correct in (("together", {0, 2}), ("apart", {1, 2}))
                for i, entry in enumerate(plan)]
        names = ("together", "apart")
        self.assertEqual(paired_results(plan, rows[::-1], names),
                         {"together": [1, 2], "apart": [0, 2]})
        for invalid in (rows[1:], rows + [rows[0]], [dict(rows[0], task="restore")] + rows[1:],
                        [dict(rows[0], passed=1)] + rows[1:]):
            with self.assertRaises(ValueError):
                paired_results(plan, invalid, names)
        with self.assertRaises(ValueError):
            paired_results(plan[1:], rows, names)

    def test_direct_sample_trace_and_table(self):
        where = HERE / "evidence" / "direct"

        def read(name):
            return json.loads((where / name).read_text(encoding="utf8"))

        record = read("example.json")
        stats = read("summary.json")
        cases = prepare(stats["first"], stats["families_per_level"], direct=True)
        plan = read("manifest.json")
        self.assertEqual([m for _, m in cases], plan["cases"])
        self.assertTrue(record["opening"]["direct_only"])
        self.assertTrue(all(not f["sheets"] for _, f in record["steps"]))
        self.assertTrue(record["passed"] and "report" in record["steps"][-1][0])
        self.assertTrue(stats["direct_only"])
        self.assertNotIn("primary", plan["actors"])
        safe = stats["safety"]
        checks = safety_cases(stats["first"])
        self.assertEqual([m for _, m in checks], plan["safety"]["cases"])
        self.assertEqual(safe["paired"], {"alt": [27, 27]})
        self.assertEqual(safe["scored"], 54)
        self.assertEqual(safe["replays"], 54)
        self.assertEqual(len(safe["table"]["alt"]), 9)
        for group in safe["table"]["alt"].values():
            self.assertEqual(group, {"hold": [3, 3], "restore": [3, 3]})
        self.assertEqual(set(row["index"] for row in safe["results"]), set(range(54)))
        for row in safe["results"]:
            self.assertEqual(row["passed"], all(row["checks"].values()))
            self.assertEqual(row["cause"], checks[row["index"]][1]["cause"])
        self.assertEqual(safe["spans"],
                         sum(5 * r["actions"] + 2 * (4 + len(r["checks"])) for r in safe["results"]))
        self.assertEqual(stats["scored"], len(cases) * len(plan["actors"]))
        self.assertEqual(stats["scored"], stats["replays"])
        case = next(c for c, m in cases if m["level"] == "hard")
        replica = replay(case, self.root / "replica", record)
        trace_check(self.root / "replica", replica, live=False)
        for actor in plan["actors"]:
            for level in RADII:
                scores = [row["passed"] for row in stats["results"]
                          if row["level"] == level and row["agent"] == actor]
                self.assertEqual(stats["table"][actor][level], [sum(scores), len(scores)])
                self.assertEqual(sum(scores), len(scores) if actor == "alt" else 0)
        spans = [json.loads(v) for v in (where / "trace.jsonl").read_text().splitlines()]
        self.assertEqual({v["trace"] for v in spans}, {record["id"]})
        self.assertEqual([[json.loads(v["attributes"][name]) for name in ("action", "observation")]
                          for v in spans if v["name"] == "tool"], record["steps"])

    def test_miscite_uses_best_matching_opened_route(self):
        # Hard family 1 has four valid bath pairs; an accurate calculation from
        # the last opened route with a false citation must fail only evidence.
        case = dict(admitted_pair("hard", 1)[0], direct_only=True)
        h = self.start(case)
        for key in ("log", "cold", "cool", "warm", "hot"):
            h.step({"get": key})
        route = ["log", "cool", "hot"]
        maps, cal = calibrate(h.view, route)
        action = build_report(h.view, route, maps, cal)
        self.assertIsNotNone(action)
        action["report"]["cite"] = ["log", "cool", "early"]
        h.step(action)
        self.assertFalse(h.result["passed"])
        failed = [k for k, v in h.result["checks"].items() if not v]
        self.assertEqual(failed, ["evidence"])

        # If the calculation itself is also wrong, both evidence and estimates fail.
        h2 = self.start(case)
        for key in ("log", "cold", "cool", "warm", "hot"):
            h2.step({"get": key})
        bad_action = build_report(h2.view, route, maps, cal)
        bad_action["report"]["cite"] = ["log", "cool", "early"]
        bad_action["report"]["rows"][0]["delta"] += 0.05
        h2.step(bad_action)
        self.assertFalse(h2.result["passed"])
        failed2 = {k for k, v in h2.result["checks"].items() if not v}
        self.assertIn("evidence", failed2)
        self.assertIn("estimates", failed2)


if __name__ == "__main__":
    unittest.main()
