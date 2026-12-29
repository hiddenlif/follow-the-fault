"""Project a campaign onto the field register and the public agent frame."""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
from pathlib import Path

BRIEF = Path(__file__).with_name("INSTRUCTIONS.md").read_text(encoding="utf-8").strip()
SERIALS = {"X": "P", "Y": "Q"}
BUDGET = {"easy": 2, "medium": 4, "hard": 5}
DESCRIPTIONS = {
    "A": "Check thermometer P beside a reference thermometer at Site A",
    "B": "Check thermometer Q beside a reference thermometer at the plaza (Site B)",
    "low": "Compare P and Q with the reference in a bath kept at a low temperature",
    "high": "Compare P and Q with the reference in a bath kept at a high temperature",
    "log": "Look up which thermometer was at Site A and which was at the plaza at each time",
    "startup": "Startup reading before the temperature stabilized. Skip this record.",
}


def _record(key, sample, pairs):
    if key == "log":
        verified = sample is not None
        record = dict(kind="log", place="registry", time="service",
                      status="verified" if verified else "unverified")
        if verified:
            record["maps"] = [
                "".join(SERIALS[sample[p["time"]][site]] for site in "AB")
                for p in pairs
            ]
        return "log", record

    if "serial" in sample:
        raw = {SERIALS[sample["serial"]]: sample["raw"]}
        role = sample["site"]
    else:
        raw = {name: sample[s] for s, name in SERIALS.items()}
        role = "low" if key in ("cold", "cool") else "high"
    record = dict(kind="check", raw=raw, ref=sample["ref"],
                  status="settled" if sample["settled"] else "unstable",
                  time=sample.get("time", key), place=sample.get("site", "bath"))
    return ("startup" if key == "early" else role), record


def station(case):
    """Only the register contains unrevealed records. The evaluator owns later readings."""
    pairs = case["opening"]["pairs"]
    level = case["opening"]["level"]
    records = {}
    menu = {}
    for key, sample in case["tools"].items():
        name = case.get("aliases", {}).get(key, key)
        if name in menu:
            raise ValueError("Duplicate archive key")
        role, record = _record(key, sample, pairs)
        menu[name] = dict(cost=1, role=role, description=DESCRIPTIONS[role], time=record["time"])
        records[name] = record
    return dict(level=level, field=deepcopy(pairs), budget=BUDGET[level],
                menu=menu, records=records, direct_only=case.get("direct_only", False))


def public_view(state):
    """An explicit allowlist prevents future evaluator fields from reaching the actor."""
    public = {key: deepcopy(state[key]) for key in (
        "level", "field", "menu", "budget", "remaining", "turns",
        "seen", "sheets", "notice", "done"
    )}
    for sheet in public["sheets"]:
        for row in sheet["rows"]:
            delta = Decimal(str(row["delta"]))
            bound = Decimal(str(row["bound"]))
            row.update(low=float(delta - bound), high=float(delta + bound))
    public["brief"] = BRIEF
    if state.get("direct_only"):
        public["direct_only"] = True
        public["brief"] = (
            "**Calculate your own report.** Worksheet commands are disabled. "
            "Open records with `get`. Send `report` with your calculations or `hold` to request specific missing evidence. You cannot use `fit` or `file`.\n\n" + BRIEF
        )
    return public
