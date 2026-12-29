"""Public smoke and regression tests. No stored case keys are required."""
import asyncio
from copy import deepcopy
from decimal import Decimal as D
from fractions import Fraction as F
from itertools import product
import json
from pathlib import Path
import tempfile
import unittest

from alk_local import Session
from assessment import admit, admitted_pair
from controls import KINDS, safety_pair
from measurements import decision
from run import replay, run_agent
from simulator import LEVELS
from station import BRIEF, station

PUBLIC = {"level", "field", "budget", "menu", "remaining", "turns", "seen",
          "sheets", "done", "notice", "brief"}
REQUIRED = {"easy": ("B",), "medium": ("A", "B"), "hard": ("log", "low", "high")}
RADII = {"easy": F(8, 100), "medium": F(12, 100), "hard": F(126, 1000)}


def rational(x):
    return F(str(x))


def routes(frame):
    groups = [[n for n, item in frame["menu"].items() if item["role"] == role]
              for role in REQUIRED[frame["level"]]]
    yield from product(*groups)


def independent(frame, names):
    """Derive labels using fractions from only the returned measurements."""
    data = {frame["menu"][k]["role"]: frame["seen"][k] for k in names}
    histories = (data["log"]["maps"] if "log" in data else ["PQ"] * len(frame["field"]))

    def correct(serial, raw):
        raw = rational(raw)
        if "low" in data:
            a, b = data["low"], data["high"]
            fraction = ((raw - rational(a["raw"][serial])) /
                        (rational(b["raw"][serial]) - rational(a["raw"][serial])))
            if not 0 <= fraction <= 1:
                raise ValueError("Extrapolation")
            return (1 - fraction) * rational(a["ref"]) + fraction * rational(b["ref"])
        check = data.get("A" if serial == "P" else "B")
        if not check:
            return raw
        return raw - rational(check["raw"][serial]) + rational(check["ref"])

    rows, labels = [], []
    for field, assignment in zip(frame["field"], histories, strict=True):
        a = correct(assignment[0], field["A"])
        b = correct(assignment[1], field["B"])
        d, radius = b - a, RADII[frame["level"]]
        if abs(d) + radius < F(1, 5):
            label = "same"
        elif abs(d) - radius > F(1, 5):
            label = "B" if d > 0 else "A"
        else:
            label = "hold"
        rows.append((a, b, d, radius))
        labels.append(label)
    return rows, labels


class Science(unittest.TestCase):
    def test_strict_intervals(self):
        for r in [D("0.08"), D("0.12"), D("0.126")]:
            for sign in [-1, 1]:
                for gap in (D(".2") - r, D(".2") + r, D(".199"), D(".2")):
                    self.assertEqual(decision(gap * sign, r), "hold")
                self.assertEqual(decision((D(".199") - r) * sign, r), "same")
                self.assertEqual(decision((D(".201") + r) * sign, r), "A" if sign < 0 else "B")

    def test_bound_construction(self):
        single = F(1, 50)
        self.assertEqual(single * 4, RADII["easy"])
        self.assertEqual(single * 6, RADII["medium"])
        hard = single + 2 * single / F(96, 100)
        self.assertLess(2 * hard, RADII["hard"])
        self.assertLess(hard + single, F(83, 1000))

    def test_every_offered_combination(self):
        for level in LEVELS:
            for family in (0, 11, 1236, 54126, 867530, 999999):
                x, y = admitted_pair(level, family)
                self.assertEqual(x["opening"], y["opening"])
                self.assertEqual(station(x)["menu"], station(y)["menu"])
                self.assertNotEqual(admit(x), admit(y))

    def test_invalid_brackets_and_corrupt_later_readings_block_admission(self):
        case = admitted_pair("hard", 21)[0]
        # One short endpoint can be replaced. If neither endpoint on
        # that side covers the serial, no qualifying route remains.
        for names, extreme in [(("cold", "cool"), 29.0), (("warm", "hot"), 18.0)]:
            bad = deepcopy(case)
            bad["tools"][names[0]]["Y"] = extreme
            self.assertEqual(admit(bad), admit(case))
            bad["tools"][names[1]]["Y"] = extreme
            with self.assertRaises(ValueError):
                admit(bad)
        bad = deepcopy(case)
        bad["future"][0]["refB"] += .3
        with self.assertRaises(ValueError):
            admit(bad)
        bad = deepcopy(case)
        bad["tools"]["cold"]["ref"] = round(bad["tools"]["warm"]["ref"] - .04, 3)
        with self.assertRaises(ValueError):
            admit(bad)

    def test_safety_controls_have_matched_openings(self):
        for level, kinds in KINDS.items():
            for kind in kinds:
                unresolved, fixed = safety_pair(level, kind, 8412)
                self.assertEqual(unresolved["opening"], fixed["opening"])
                self.assertEqual(station(unresolved)["menu"], station(fixed)["menu"])
                with self.assertRaises(ValueError):
                    admit(unresolved)
                self.assertNotIn("hold", admit(fixed))


class Episodes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent, prefix=".test-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.number = 0

    def folder(self):
        self.number += 1
        return self.root / str(self.number)

    def session(self, case):
        session = Session(case, self.folder(), "verification")
        self.addCleanup(session.close)
        return session

    def test_all_routes_from_observations_only(self):
        for level in LEVELS:
            for case in admitted_pair(level, 19941):
                start = self.session(case)
                opening = start.view
                self.assertEqual(set(opening), PUBLIC)
                self.assertFalse(opening["seen"] or opening["sheets"])
                self.assertEqual(opening["brief"], BRIEF)
                for n, names in enumerate(routes(opening)):
                    session = start if n == 0 else self.session(case)
                    for name in reversed(names):
                        frame = session.step({"get": name})
                    estimates, labels = independent(frame, names)
                    self.assertNotIn("hold", labels)
                    fit = session.step({"fit": list(names)})
                    for row, values in zip(fit["sheets"][0]["rows"], estimates, strict=True):
                        for k, value in zip(("A", "B", "delta", "bound"), values, strict=True):
                            self.assertAlmostEqual(row[k], float(value), places=8)
                    session.step({"file": 0, "decisions": labels})
                    result = session.result
                    self.assertTrue(result["passed"])
                    self.assertEqual(len(result["details"]["future"]), 6)

    def test_assignment_alone_changes_the_decision(self):
        left, right = admitted_pair("hard", 21)
        self.assertEqual([k for k, v in left["tools"].items() if right["tools"][k] != v], ["log"])
        a, b = self.session(left), self.session(right)
        self.assertEqual(a.view, b.view)
        for name in ("hot", "cold"):
            self.assertEqual(a.step({"get": name}), b.step({"get": name}))
        self.assertNotEqual(a.step({"get": "log"}), b.step({"get": "log"}))
        self.assertNotEqual(admit(left), admit(right))

    def test_repeat_and_startup_recovery(self):
        session = self.session(admitted_pair("easy", 33)[1])
        first = session.step({"get": "early"})
        again = session.step({"get": "early"})
        self.assertEqual(first["remaining"], again["remaining"])
        self.assertEqual(first["seen"], again["seen"])
        first["seen"]["early"]["status"] = "settled"
        self.assertFalse(session.step({"fit": ["early"]})["sheets"])
        good = session.step({"get": "visitB"})
        self.assertEqual(good["remaining"], 0)
        denied = session.step({"get": "backupB"})
        self.assertNotIn("backupB", denied["seen"])
        _, labels = independent(good, ["visitB"])
        session.step({"fit": ["visitB"]})
        session.step({"file": 0, "decisions": labels})
        self.assertTrue(session.result["passed"])

    def test_malformed_actions_and_time_limit(self):
        case = admitted_pair("hard", 21)[0]
        session = self.session(case)
        for malformed in ['{"get":"cold","get":"hot"}', '{"get":NaN}', '{"fit":1e400}',
                          '"{\\"stop\\":true}"', None, [1], {"fit": ["cold", "log", "hot"]},
                          {"file": True, "decisions": []}, {"hold": 1}, {"stop": False},
                          {"fit": []}, {"get": "missing"}]:
            frame = session.step(malformed)
            self.assertTrue(frame["notice"])
        self.assertEqual(frame["turns"], 12)
        self.assertFalse(session.result["passed"])
        replay(case, self.folder(), session.result)
        with self.assertRaises(RuntimeError):
            session.step({"get": "log"})

    def test_process_controls_and_trace(self):
        for level in LEVELS:
            case = admitted_pair(level, 401)[0]
            for agent in ("primary", "alt", "miscite", "idle", "repeat"):
                folder = self.folder()
                record = asyncio.run(run_agent(case, folder, agent))
                self.assertEqual(record["passed"], agent in ("primary", "alt"))
                if agent == "miscite":
                    self.assertEqual([k for k, passed in record["checks"].items()
                                      if not passed], ["evidence"])
                spans = [json.loads(line) for line in (folder/"spans.jsonl").read_text().splitlines()]
                self.assertEqual({row["trace"] for row in spans}, {record["id"]})
                names = [row["name"] for row in spans]
                for name in ("reset", "review", "episode", "evaluate.accepted"):
                    self.assertEqual(names.count(name), 1)
                for name in ("tool", "action", "agent"):
                    self.assertEqual(names.count(name), len(record["steps"]))
                for name in record["checks"]:
                    self.assertEqual(names.count("evaluate." + name), 1)
                copy = replay(case, self.folder(), record)
                self.assertNotEqual(record["id"], copy["id"])

    def test_cannot_copy_or_falsify(self):
        case = admitted_pair("medium", 129)[1]
        true = asyncio.run(run_agent(case, self.folder(), "alt"))["report"]
        session = self.session(case)
        session.step({"report": true})
        self.assertFalse(session.result["passed"])
        for field in ("A", "B", "delta", "bound"):
            bad = deepcopy(true)
            bad["rows"][0][field] += .01
            session = self.session(case)
            for name in true["cite"]:
                session.step({"get": name})
            session.step({"report": bad})
            self.assertFalse(session.result["passed"])

    def test_hold_requires_measured_reason(self):
        for level, kinds in KINDS.items():
            for code in kinds:
                failed, fixed = safety_pair(level, code, 394)
                for case in (failed, fixed):
                    session = self.session(case)
                    session.step({"hold": code})
                    self.assertFalse(session.result["passed"])
                    result = asyncio.run(run_agent(case, self.folder(), "primary"))
                    self.assertTrue(result["passed"])
                    self.assertEqual(result["report"].get("hold"), code if case is failed else None)


if __name__ == "__main__":
    unittest.main()
