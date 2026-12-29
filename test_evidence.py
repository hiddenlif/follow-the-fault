"""Check that the small synthetic evidence bundle agrees with its source records."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from alk_local import Session
from assessment import admit, admitted_pair
from benchmark import compare_raw, prepare, trace_check
from run import replay
from station import BRIEF

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE / "evidence"


def read(name):
    return json.loads((EVIDENCE / name).read_text(encoding="utf-8"))


def spans(name):
    return [json.loads(line) for line in (EVIDENCE / name).read_text().splitlines()]


class Evidence(unittest.TestCase):
    def test_opening_includes_both_sites_and_the_limit(self):
        paragraphs = (
            "A research team is comparing temperatures at two locations. "
            "At noon, the thermometer in the plaza reads 0.322 °C higher than the thermometer at Site A.",
            "However, either thermometer could be reading too high or too low.",
            "Can you determine whether the plaza was actually more than 0.20 °C warmer than Site A?",
        )
        for name in ("README.md", "INSTRUCTIONS.md", "SCIENCE.md", "index.html", "STUDY.html"):
            content = (HERE / name).read_text(encoding="utf-8")
            positions = [content.index(part) for part in paragraphs]
            self.assertEqual(positions, sorted(positions), name)
        captions = (HERE / "media/demo.vtt").read_text(encoding="utf-8").split("\n\n")
        self.assertEqual(" ".join(cue.splitlines()[2] for cue in captions[1:5]), " ".join(paragraphs))

    def test_noon_figure_matches_both_instrument_placements(self):
        from station import station
        figures = [(HERE / name).read_text(encoding="utf-8")
                   for name in ("STUDY.html", "media/noon.svg")]
        versions = [station(case) for case in admitted_pair("hard", 21)]
        self.assertEqual(versions[0]["field"], versions[1]["field"])
        self.assertEqual(versions[0]["field"][-1], {"A": 26.237, "B": 26.559, "time": "D1 12:00"})
        for name in ("cold", "warm"):
            self.assertEqual(versions[0]["records"][name], versions[1]["records"][name])

        def exact(number):
            return Fraction(str(number))

        def signed(value):
            return f"{float(value):+.4f}".replace("-", "−")

        for entry, slots, conclusion in zip(versions, ("PQ", "QP"), ("B", "same"), strict=True):
            records = entry["records"]
            self.assertEqual(records["log"]["maps"][-1], slots)
            low, high = records["cold"], records["warm"]
            corrected = []
            for site, serial in zip("AB", slots, strict=True):
                x = exact(entry["field"][-1][site])
                a, b = exact(low["raw"][serial]), exact(high["raw"][serial])
                self.assertTrue(a < x < b)
                value = ((b-x)*exact(low["ref"]) + (x-a)*exact(high["ref"])) / (b-a)
                corrected.append(value)
                self.assertIn(f"{float(value):.4f} ({serial})", figures[0])
            gap = corrected[1] - corrected[0]
            for figure in figures:
                self.assertIn(signed(gap), figure)
            left, right = gap - exact(".126"), gap + exact(".126")
            self.assertIn(f"{signed(left)} to {signed(right)}", figures[0])
            if conclusion == "B":
                self.assertGreater(left, Fraction(1, 5))
            else:
                self.assertTrue(-Fraction(1, 5) < left < right < Fraction(1, 5))

    def test_shortcuts_distinguish_single_times_from_whole_cases(self):
        from sensitivity import comparison_decisions, summarize_choices
        from station import station
        values = []
        for case, _ in prepare(584600, 12, direct=True):
            level = case["opening"]["level"]
            field = case["opening"]["pairs"]
            raw = [round(r["B"] * 1000) - round(r["A"] * 1000) for r in field]
            self.assertNotIn(200, map(abs, raw))
            labels = ["B" if d > 200 else "A" if d < -200 else "same" for d in raw]
            values.append((level, {"displays": labels}, list(admit(case))))
        counts = summarize_choices(values)
        saved = read("comparison.json")
        for level in ("easy", "medium", "hard"):
            self.assertEqual(counts[level]["displays"], saved[level]["displays"])
        self.assertEqual(sum(d["displays"]["matched_cases"] for d in counts.values()), 24)
        self.assertEqual(sum(d["displays"]["matched_times"] for d in counts.values()), 89)
        second = station(admitted_pair("hard", 21)[1])
        chosen = {role: second["records"][key] for role, key in
                  [("log", "log"), ("low", "cold"), ("high", "warm")]}
        labels = comparison_decisions("hard", second["field"], chosen)
        self.assertEqual(labels["fixed_sites"][-1], "B")
        self.assertEqual(labels["low_only"][-1], "B")

    def test_shortcuts_do_not_hide_ties_or_missing_times(self):
        from sensitivity import comparison_decisions, summarize_choices
        points = [{"A": 25, "B": n} for n in [24.799, 24.8, 25, 25.2, 25.201]]
        choices = comparison_decisions("easy", points, {})
        self.assertEqual(choices["displays"], ["A", "tie", "same", "tie", "B"])
        totals = summarize_choices([("easy", choices, ["A", "A", "same", "B", "B"])])
        self.assertEqual(totals["easy"]["displays"], {
            "matched_times": 3, "times": 5, "matched_cases": 0, "cases": 1, "ties": 2})
        with self.assertRaises(ValueError):
            summarize_choices([("easy", choices, ["A"])])
        with self.assertRaises(ValueError):
            comparison_decisions("hard", points, {"log": {"maps": ["PQ"]}})

    def test_same_displays_require_different_answers(self):
        from benchmark import compare_versions
        data = read("direct/summary.json")
        work = prepare(data["first"], data["families_per_level"], direct=True)
        matched, changes, pairs = 0, 0, 0
        rows = []
        for i in range(0, len(work), 2):
            (one, left), (two, right) = work[i:i+2]
            self.assertEqual(one["opening"], two["opening"])
            a, b = admit(one), admit(two)
            self.assertNotEqual(a, b)
            pairs += 1
            matched += len(a)
            changes += sum(x != y for x, y in zip(a, b, strict=True))
            rows.extend([(left, one["opening"]["pairs"], a), (right, two["opening"]["pairs"], b)])
        self.assertEqual((pairs, matched, changes), (36, 80, 55))
        self.assertEqual(data["display_pairs"], {"pairs": pairs, "times": matched, "different": changes})
        self.assertEqual(compare_versions(reversed(rows)), data["display_pairs"])
        self.assertEqual(compare_versions(rows[1:])["pairs"], pairs - 1)
        with self.assertRaises(ValueError):
            compare_versions(rows + rows[:1])
        meta, field, labels = rows[1]
        with self.assertRaises(ValueError):
            compare_versions([rows[0], (meta, [dict(x, A=0) for x in field], labels)])

    def test_manifest_and_scorecard(self):
        plan, scores = read("manifest.json"), read("summary.json")
        work = prepare(scores["first"], scores["families_per_level"])
        self.assertEqual([entry for _, entry in work], plan["cases"])
        expected = {(i, actor) for i in range(len(work)) for actor in plan["actors"]}
        runs = scores["results"]
        self.assertEqual({(r["index"], r["agent"]) for r in runs}, expected)
        self.assertEqual(scores["scored"], scores["replays"])
        self.assertEqual(len(expected), len(runs))
        self.assertEqual(len(runs), scores["scored"])
        traces = {r[k] for r in runs for k in ("trace", "replay")}
        self.assertEqual(len(traces), 2 * len(runs))
        for item in runs:
            self.assertEqual(item["level"], work[item["index"]][1]["level"])
            self.assertEqual(item["passed"], all(item["checks"].values()))
        for actor, row in scores["table"].items():
            for level, totals in row.items():
                values = [r["passed"] for r in runs if r["agent"] == actor and r["level"] == level]
                self.assertEqual([sum(values), len(values)], totals)
        # Live steps have an agent call plus action and tool spans. Replays
        # have action and tool spans. Both add reset, review, goal and root.
        self.assertEqual(sum(5 * r["actions"] + 2 * (4 + len(r["checks"])) for r in runs),
                         scores["spans"])

    def test_example_in_agent_instructions(self):
        line, = [line for line in BRIEF.splitlines() if line.startswith('`{"report":')]
        action = json.loads(line.strip("`"))
        case = dict(
            direct_only=True,
            opening=dict(level="easy", pairs=[dict(time="D1 12:00", A=23, B=23.600)]),
            tools=dict(visit=dict(time="D2 11:00", site="B", serial="Y",
                                  raw=22.650, ref=22.350, settled=True)),
            future=[dict(time=f"D3 {hour}:00", A=22, B=23.300, refA=22, refB=23,
                         serials={"A": "X", "B": "Y"}) for hour in (10, 13, 16)])
        with tempfile.TemporaryDirectory(dir=HERE, prefix=".test-") as tmp:
            folder = Path(tmp) / "worked-example"
            session = Session(case, folder, "instructions")
            try:
                session.step({"get": "visit"})
                session.step(action)
                self.assertTrue(session.result["passed"])
                trace_check(folder, session.result, live=False)
            finally:
                session.close()

    def test_raw_and_corrected_decisions(self):
        stats = read("direct/summary.json")
        jobs = prepare(stats["first"], stats["families_per_level"], direct=True)
        counts = Counter()
        for case, _ in jobs:
            for row, label in zip(case["opening"]["pairs"], admit(case), strict=True):
                diff = Fraction(str(row["B"])) - Fraction(str(row["A"]))
                self.assertNotEqual(abs(diff), Fraction(1, 5))
                bigger = "B" if diff > 0 else "A"
                if abs(diff) < Fraction(1, 5):
                    key = "same_call" if label == "same" else "missed_difference"
                elif label == "same":
                    key = "false_alarm"
                else:
                    key = "same_call" if label == bigger else "wrong_site"
                counts[key] += 1
        self.assertEqual(counts, stats["raw_comparison"])
        self.assertEqual(counts, dict(false_alarm=46, wrong_site=13, missed_difference=12, same_call=89))
        ties = Counter()
        compare_raw({"decisions": ["A", "B"]}, [{"A": 23, "B": 22.8}, {"A": 23, "B": 23.2}], ties)
        self.assertEqual(ties, {"on_limit": 2})

    def test_replay_two_shipped_episodes(self):
        with tempfile.TemporaryDirectory(dir=HERE, prefix=".test-") as tmp:
            for filename, archive, family in [
                ("example.json", "trace.jsonl", read("summary.json")["first"]),
                ("manual.json", "manual.jsonl", 21)
            ]:
                record = read(filename)
                rows = spans(archive)
                self.assertEqual({row["trace"] for row in rows}, {record["id"]})
                for name in ("action", "tool"):
                    items = [row["attributes"] for row in rows if row["name"] == name]
                    self.assertEqual([[json.loads(i["action"]), json.loads(i["observation"])]
                                      for i in items], record["steps"])
                folder = Path(tmp) / filename
                case = admitted_pair(record["level"], family)[0]
                fresh = replay(case, folder, record)
                trace_check(folder, fresh, live=False)
                self.assertTrue(fresh["passed"])
                self.assertNotEqual(record["id"], fresh["id"])

    def test_preflight_sources_and_counts(self):
        report = read("preflight.json")
        for filename, digest in report["source"].items():
            self.assertEqual(sha256((HERE / filename).read_bytes()).hexdigest(), digest)
        self.assertEqual(report["first"], 0)
        self.assertEqual(report["families_per_level"], 1_000_000)
        for level, data in report["levels"].items():
            self.assertEqual(data["cases"], 2_000_000)
            total = data["cases"] * (2 if level == "easy" else 4)
            self.assertEqual(data["routes"], total * 5 // 8)
            self.assertEqual(data["transient_sets"], 0 if level == "hard" else total * 3 // 8)
            self.assertEqual(data["unbracketed_sets"], total * 3 // 8 if level == "hard" else 0)
            self.assertEqual(data["routes"] + data["transient_sets"] + data["unbracketed_sets"], total)
            self.assertGreater(data["minimum_margin_C"], .00001)
            self.assertLess(data["worst_later_error_C"], .083)

    def test_safety_population_and_fixed_probes(self):
        from safety_check import block
        from probes import cases
        audit = read("safety.json")
        for key, value in audit["source"].items():
            self.assertEqual(sha256((HERE / key).read_bytes()).hexdigest(), value)
        self.assertEqual(audit["holds"], 3_000_000)
        self.assertEqual(audit["restorations"], audit["holds"])
        self.assertEqual(set(block((0, 24))), set(audit["hold_pairs"]))
        probes = read("probes.json")
        digest = sha256(json.dumps(list(cases()), sort_keys=True, separators=(",", ":")).encode())
        self.assertEqual(digest.hexdigest(), probes["sha256"])
        self.assertEqual(probes["scored"], probes["replays"])
        bank = probes["accepted"]
        for level in ("easy", "medium", "hard"):
            for group in bank.values():
                self.assertEqual(group[level]["full"], group[level]["jobs"])
            self.assertLess(bank["archive"][level]["first"], 24)
            self.assertEqual(bank["unresolved"][level]["point"], 8)
            self.assertEqual(bank["clear"][level]["uniform"], 24 if level == "hard" else 0)

    def test_a_request_alone_does_not_pass_a_pair(self):
        observations = read("probes.json")
        test = observations["request_only"]
        self.assertEqual(test["scored"], test["replays"])
        self.assertEqual(test["scored"], 126)
        self.assertEqual(test["results"], {"standard": [0, 72], "hold": [27, 27], "restore": [0, 27]})
        self.assertEqual(test["paired"], [0, 27])
        data = read("direct/manifest.json")
        plan = data["cases"] + data["safety"]["cases"]
        written = json.dumps(plan, indent=2, allow_nan=False) + "\n"
        self.assertEqual(sha256(written.encode()).hexdigest(), test["plan_sha256"])
        for level, totals in observations["first_choice"].items():
            first = observations["accepted"]["archive"][level]
            self.assertEqual(sum(row[0] for row in totals.values()), first["first"])
            self.assertEqual(sum(row[1] for row in totals.values()), first["jobs"])

    def test_follow_up_covers_the_same_requests_and_reports(self):
        control = read("probes.json")["paired_controls"]
        actors = ["idle", "repeat", "miscite"]
        cases = read("direct/manifest.json")["safety"]["cases"]
        encoded = json.dumps({"actors": actors, "cases": cases}, indent=2) + "\n"
        self.assertEqual(sha256(encoded.encode()).hexdigest(), control["plan_sha256"])
        self.assertEqual(control["scored"], len(actors) * len(cases))
        self.assertEqual(control["replays"], control["scored"])
        self.assertEqual(control["scored"], 162)
        for name in actors:
            totals = control["results"][name]
            self.assertEqual(totals["hold"], [27 if name == "miscite" else 0, 27])
            self.assertEqual(totals["restore"], [0, 27])
            self.assertEqual(control["paired"][name], [0, 27])
            reasons = control["by_reason"][name]
            self.assertEqual(len(reasons), 9)
            for row in reasons.values():
                self.assertEqual(row["hold"], [3 if name == "miscite" else 0, 3])
                self.assertEqual(row["restore"], [0, 3])

    def test_history(self):
        records = [spans(tag + ".jsonl") for tag in ("day-one", "before", "after")]
        for rows in records:
            self.assertEqual(len({r["trace"] for r in rows}), 1)
            names = Counter(r["name"] for r in rows)
            self.assertEqual(names["episode"], 1)
            self.assertEqual(names["reset"], 1)
            self.assertEqual(names["evaluate.accepted"], 1)
            self.assertEqual(names["action"], names["tool"])
        self.assertEqual(len(records[0]), 19)
        earlier, later = records[1:]
        self.assertEqual([r["attributes"]["action"] for r in earlier if r["name"] == "action"],
                         [r["attributes"]["action"] for r in later if r["name"] == "action"])
        def failures(sequence):
            return {r["name"] for r in sequence if r["name"].startswith("evaluate.")
                    and not r["attributes"]["passed"]}
        self.assertEqual(failures(records[0]), set())
        self.assertEqual(len(failures(earlier) - {"evaluate.accepted"}), 6)
        self.assertEqual(failures(later), {"evaluate.accepted", "evaluate.evidence"})


if __name__ == "__main__":
    unittest.main()
