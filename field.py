"""Deterministic synthetic environment for two-sensor temperature calibration."""

import math
from copy import deepcopy

TURN_LIMITS = {"easy": 10, "medium": 10, "hard": 12}
BOUNDS = {"easy": 0.08, "medium": 0.12, "hard": 0.126}
SERIALS = ("P", "Q")
DECISIONS = ("A", "B", "same")


class FieldError(ValueError):
    """An invalid action with a short public explanation."""


def finite(value, label):
    """Return value as a finite float or reject it."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FieldError(f"{label} must be a number")
    try:
        number = float(value)
    except OverflowError:
        raise FieldError(f"{label} must be finite") from None
    if not math.isfinite(number):
        raise FieldError(f"{label} must be finite")
    return number


def rounded(value, label):
    """Round a finite result to nine places without a negative zero."""
    return round(finite(value, label), 9) + 0.0


class Field:
    """A small calibration episode with a simulated observation budget and one submission."""

    def __init__(self, station):
        self._station = deepcopy(station)
        self.reset()

    @property
    def submission(self):
        return deepcopy(self._submission)

    def reset(self):
        self._seen = {}
        self._sheets = []
        self._remaining = self._station["budget"]
        self._turns = 0
        self._done = False
        self._notice = ""
        self._submission = None
        return self.view()

    def view(self):
        return deepcopy({
            "level": self._station["level"],
            "direct_only": self._station.get("direct_only", False),
            "field": self._station["field"],
            "budget": self._station["budget"],
            "menu": self._station["menu"],
            "seen": self._seen,
            "sheets": self._sheets,
            "remaining": self._remaining,
            "turns": self._turns,
            "done": self._done,
            "notice": self._notice,
        })

    def step(self, action):
        if self._done:
            return self.view()
        self._turns += 1
        self._notice = ""
        try:
            self._apply(action)
        except FieldError as error:
            self._notice = str(error)
        except (ArithmeticError, AttributeError, LookupError, RecursionError,
                TypeError, ValueError):
            self._notice = "Check the format of your action and the values you entered"
        if self._turns >= TURN_LIMITS[self._station["level"]] and not self._done:
            self._done = True
            ending = "You used all your turns before submitting an answer"
            self._notice = f"{self._notice}. {ending}" if self._notice else ending
        return self.view()

    def _apply(self, action):
        if not isinstance(action, dict):
            raise FieldError("Send one action as a JSON object")
        keys = set(action)
        if self._station.get("direct_only") and ("fit" in keys or "file" in keys):
            raise FieldError("Direct mode has no worksheet. Use get to open records. Send report with your calculations or hold to request missing evidence.")
        if keys == {"get"}:
            self._get(action["get"])
        elif keys == {"fit"}:
            self._fit(action["fit"])
        elif keys == {"file", "decisions"}:
            self._file(action["file"], action["decisions"])
        elif keys == {"report"}:
            if not isinstance(action["report"], dict):
                raise FieldError("Use a JSON object for report")
            if set(action["report"]) == {"hold"}:
                raise FieldError("Send hold as a separate action outside report")
            self._finish(action["report"])
        elif keys == {"hold"}:
            if not isinstance(action["hold"], str):
                raise FieldError('Use a reason code in quotes for hold, such as "repeat_B"')
            self._finish({"hold": action["hold"]})
        elif keys == {"stop"}:
            if action["stop"] is not True:
                raise FieldError("Set stop to true to end without an answer")
            self._finish(None)
        else:
            raise FieldError("Check the command and its fields in the instructions. Send one action at a time")

    def _finish(self, submission):
        self._submission = deepcopy(submission)
        self._done = True

    def _get(self, name):
        if not isinstance(name, str):
            raise FieldError("Put the record name from the menu in quotes")
        if name in self._seen:
            return
        if name not in self._station["menu"] or name not in self._station["records"]:
            raise FieldError("Choose a record name listed in the menu")
        cost = self._station["menu"][name]["cost"]
        if cost > self._remaining:
            raise FieldError("You have too few credits to open this record. Use records you already opened or start a new attempt")
        record = deepcopy(self._station["records"][name])
        self._seen[name] = record
        self._remaining -= cost

    def _file(self, index, decisions):
        if type(index) is not int or not 0 <= index < len(self._sheets):
            raise FieldError("Choose a worksheet you have already calculated. Worksheet numbers start at 0")
        sheet = self._sheets[index]
        if not isinstance(decisions, list) or len(decisions) != len(sheet["rows"]):
            raise FieldError("Give one decision per field time in the same order as field")
        if any(not isinstance(item, str) or item not in DECISIONS for item in decisions):
            raise FieldError("Use A, B or same for each decision")
        self._finish({**sheet, "decisions": decisions})

    def _fit(self, names):
        checks, logs = self._cited_records(names)
        if self._station["level"] == "hard":
            roles = {self._station["menu"][key]["role"] for key in names}
            if roles != {"low", "high", "log"}:
                raise FieldError("Select the location log, one low bath and one high bath")
            maps, calibration = self._hard_fit(checks, logs)
        else:
            maps, calibration = self._offset_fit(checks, logs)
        sheet = {
            "cite": list(names),
            "maps": maps,
            "cal": {serial: [rounded(value, "Calibration") for value in calibration[serial]]
                    for serial in SERIALS},
            "rows": self._corrected_rows(maps, calibration),
        }
        self._sheets.append(sheet)
        self._notice = f"Worksheet {len(self._sheets) - 1} is ready"

    def _cited_records(self, names):
        if not isinstance(names, list) or not names:
            raise FieldError("List the names of the records to use for the calculation")
        if any(not isinstance(name, str) for name in names):
            raise FieldError("Put each record name in quotes")
        if len(set(names)) != len(names):
            raise FieldError("List each selected record only once")
        if any(name not in self._seen for name in names):
            raise FieldError("Open each record before using it in a calculation")
        checks, logs = [], []
        for name in names:
            record = self._seen[name]
            kind, status = record.get("kind"), record.get("status")
            if kind == "check":
                if status != "settled":
                    raise FieldError("Use only settled readings. The instruments were still adjusting in one of your records. Remove that record and try another check of the same type")
                role = self._station["menu"][name]["role"]
                if role not in ("A", "B", "low", "high"):
                    raise FieldError("Use a scheduled comparison with the reference thermometer")
                if role in ("A", "B"):
                    wanted = {"P" if role == "A" else "Q"}
                    if record["place"] != role or set(record["raw"]) != wanted:
                        raise FieldError("Use a check from the site where that thermometer was installed")
                elif record["place"] != "bath":
                    raise FieldError("Both P and Q must be in the bath with the reference thermometer")
                checks.append(self._check_point(record))
            elif kind == "log":
                if status != "verified":
                    raise FieldError("The team could not verify the log. Request a reliable record of where each thermometer was at each time")
                logs.append(record)
            else:
                raise FieldError("Choose only temperature checks and the location log")
        return checks, logs

    @staticmethod
    def _check_point(record):
        raw = record.get("raw")
        if not isinstance(raw, dict) or not raw or not set(raw) <= set(SERIALS):
            raise FieldError("The record must give a reading for P or Q")
        readings = {serial: finite(value, "Raw reading") for serial, value in raw.items()}
        return finite(record.get("ref"), "Reference"), readings

    def _offset_fit(self, checks, logs):
        if logs:
            raise FieldError("Leave the log out. The thermometers stay in place at this level")
        calibration = {}
        if self._station["level"] == "easy":
            if len(checks) != 1 or "Q" not in checks[0][1]:
                raise FieldError("Choose one settled check of Q at site B")
            calibration["P"] = (1.0, 0.0)
            needed = ("Q",)
        else:
            needed = SERIALS
        for serial in needed:
            points = [(ref, raw[serial]) for ref, raw in checks if serial in raw]
            if len(points) != 1:
                raise FieldError(f"Choose exactly one settled visit for thermometer {serial}")
            ref, reading = points[0]
            calibration[serial] = (1.0, finite(reading - ref, "Offset"))
        return ["PQ"] * len(self._station["field"]), calibration

    def _hard_fit(self, checks, logs):
        if len(logs) != 1:
            raise FieldError("Choose one verified location log")
        if len(checks) != 2 or any(set(raw) != set(SERIALS) for _, raw in checks):
            raise FieldError("Both baths must include readings for P and Q")
        maps = logs[0].get("maps")
        if not isinstance(maps, list) or len(maps) != len(self._station["field"]):
            raise FieldError("The log must give both locations at each field time")
        if any(item not in ("PQ", "QP") for item in maps):
            raise FieldError("The log must say PQ or QP at each time")
        (first_ref, first_raw), (second_ref, second_raw) = sorted(checks, key=lambda p: p[0])
        if round(second_ref - first_ref, 9) <= 0.04:
            raise FieldError("The reference thermometer must read more than 0.040 °C higher in the high bath than in the low bath")
        calibration = {}
        for serial in SERIALS:
            gain = finite((second_raw[serial] - first_raw[serial])
                          / (second_ref - first_ref), "Gain")
            if gain <= 0:
                raise FieldError(f"Thermometer {serial} must read higher in the high bath than in the low bath")
            calibration[serial] = (
                gain, finite(first_raw[serial] - gain * first_ref, "Intercept"))
        for row, mapping in zip(self._station["field"], maps):
            for position, serial in zip("AB", mapping):
                low, high = sorted((first_raw[serial], second_raw[serial]))
                if not low <= finite(row[position], "Field reading") <= high:
                    side = "low" if row[position] < low else "high"
                    endpoint = low if side == "low" else high
                    direction = "below" if side == "low" else "above"
                    raise FieldError(
                        f"At {row['time']}, {serial} read {row[position]:.3f} °C, {direction} its "
                        f"{side} bath reading of {endpoint:.3f} °C. Replace the {side} bath. "
                        "Keep the log and the other bath. Open a replacement and calculate again. "
                        "Each thermometer’s field readings must fall between its own two bath readings, including the endpoints."
                    )
        return list(maps), calibration

    def _corrected_rows(self, maps, calibration):
        bound = BOUNDS[self._station["level"]]
        rows = []
        for row, mapping in zip(self._station["field"], maps):
            corrected = {}
            for position, serial in zip("AB", mapping):
                gain, intercept = calibration[serial]
                reading = finite(row[position], "Field reading")
                corrected[position] = (reading - intercept) / gain
            rows.append({
                "A": rounded(corrected["A"], "Corrected A"),
                "B": rounded(corrected["B"], "Corrected B"),
                "delta": rounded(corrected["B"] - corrected["A"], "Delta"),
                "bound": bound,
            })
        return rows
