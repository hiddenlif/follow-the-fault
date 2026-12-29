"""Check the field campaign by interpolation, independently of the worksheet."""
from dataclasses import dataclass
from decimal import Decimal
from itertools import product

D = Decimal
LIMIT = D("0.200")
UNCERTAINTY = {"easy": D("0.080"), "medium": D("0.120"), "hard": D("0.126")}
REQUIRED = {"easy": ("B",), "medium": ("A", "B"), "hard": ("log", "low", "high")}
SERIAL = {"X": "P", "Y": "Q"}
RECHECK = {"A": "repeat_A", "B": "repeat_B", "high": "repeat_high",
           "low": "repeat_low", "log": "recover_log"}
TOLERANCE = D("0.00001")
RESIDUAL_LIMIT = D("0.083")


def number(x):
    if type(x) not in (int, float, D):
        raise ValueError("A measurement must be numeric")
    value = D(str(x))
    if not value.is_finite() or abs(value) > 10000:
        raise ValueError("Outside the instrument's numerical range")
    return value


def decision(delta, radius):
    """Contacts with either threshold remain unresolved."""
    low, high = number(delta) - number(radius), number(delta) + number(radius)
    if low > LIMIT:
        return "B"
    if high < -LIMIT:
        return "A"
    if low > -LIMIT and high < LIMIT:
        return "same"
    return "hold"


@dataclass(frozen=True)
class Anchors:
    """Observed raw and reference points for one serial, in degrees Celsius."""
    points: tuple

    def convert(self, raw):
        x = number(raw)
        if not self.points:  # Certified P
            return x
        x0, t0 = self.points[0]
        if len(self.points) == 1:
            return t0 + (x - x0)
        x1, t1 = self.points[1]
        if not x0 <= x <= x1 or x1 <= x0 or t1 - t0 <= D("0.04"):
            raise ValueError("Reading outside a usable increasing bracket")
        return ((x1 - x) * t0 + (x - x0) * t1) / (x1 - x0)


@dataclass(frozen=True)
class Solution:
    maps: list
    anchors: dict
    rows: list
    labels: list
    radius: Decimal


def eligible(records, role):
    wanted = "verified" if role == "log" else "settled"
    return [n for n, r in records.items() if r["status"] == wanted]


def by_role(register, role):
    return [k for k, entry in register["menu"].items() if entry["role"] == role]


def covers(register, maps, role, record):
    """An endpoint must cover the field raws under the observed deployment."""
    for row, assignment in zip(register["field"], maps, strict=True):
        for site, serial in zip("AB", assignment, strict=True):
            endpoint = record["raw"][serial]
            if (row[site] < endpoint if role == "low" else row[site] > endpoint):
                return False
    return True


def all_routes(register):
    """Every admissible choice of references. Acquisition order is unrestricted."""
    choices = []
    for role in REQUIRED[register["level"]]:
        records = {k: register["records"][k] for k in by_role(register, role)}
        choices.append(eligible(records, role))
    if register["level"] != "hard":
        yield from product(*choices)
        return
    logs, lows, highs = choices
    records = register["records"]
    for log in logs:
        maps = records[log]["maps"]
        left = [k for k in lows if covers(register, maps, "low", records[k])]
        right = [k for k in highs if covers(register, maps, "high", records[k])]
        yield from product([log], left, right)


def solve(register, seen, cite):
    """Reconstruct a result using the cited, previously returned data alone."""
    level = register["level"]
    if type(cite) is not list or not all(type(n) is str for n in cite):
        raise ValueError("Citations must be a list of record names")
    if len(set(cite)) != len(cite) or not set(cite) <= seen.keys():
        raise ValueError("Missing or repeated citation")
    selected = {register["menu"][n]["role"]: seen[n] for n in cite}
    if set(selected) != set(REQUIRED[level]) or len(cite) != len(selected):
        raise ValueError("Provide one record for each required measurement")
    for role, record in selected.items():
        if not eligible({role: record}, role):
            raise ValueError("Unsettled measurement or unverified deployment")

    field = register["field"]
    maps = selected["log"]["maps"] if level == "hard" else ["PQ"] * len(field)
    if len(maps) != len(field) or any(m not in ("PQ", "QP") for m in maps):
        raise ValueError("The log must assign both serials at every time")
    anchors = {}
    for site, serial in zip("AB", "PQ"):
        roles = ("low", "high") if level == "hard" else (site,) if site in selected else ()
        points = []
        for role in roles:
            row = selected[role]
            if row["place"] != ("bath" if level == "hard" else site):
                raise ValueError("Reference and probe must share a location")
            raw, ref = number(row["raw"][serial]), number(row["ref"])
            if not D("12.98") <= ref <= D("34.02"):
                raise ValueError("Reference outside calibration range")
            points.append((raw, ref))
        anchors[serial] = Anchors(tuple(points))

    radius = UNCERTAINTY[level]
    rows, labels = [], []
    for pair, deployment in zip(field, maps, strict=True):
        a = anchors[deployment[0]].convert(pair["A"])
        b = anchors[deployment[1]].convert(pair["B"])
        delta = b - a
        rows.append(dict(A=a, B=b, delta=delta, bound=radius))
        labels.append(decision(delta, radius))
    return Solution(maps, anchors, rows, labels, radius)


def validation_points(case):
    for i, sample in enumerate(case["future"]):
        if set(sample["serials"].values()) != {"X", "Y"}:
            raise ValueError("Check serials on the later records")
        for site in "AB":
            yield (sample.get("time", f"check {i + 1}"), site,
                   SERIAL[sample["serials"][site]], number(sample[site]),
                   number(sample["ref" + site]))
