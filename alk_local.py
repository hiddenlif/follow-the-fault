"""Instrumented offline episodes for the synthetic climate investigation.

A Session owns one simulator, one local trace and one new output directory.
Manual steps, scripted replays and agents all go through Session.step.

Files written inside the episode directory:
    spans.jsonl  one row per ended span
    steps.jsonl  the opening frame, then each action with its next frame
    result.json  the terminal record of a normally finished episode
    abort.json   diagnostics for an abandoned or broken episode (never a score)
"""

from __future__ import annotations

import copy
import json
import math
import os
import re
import threading
import time
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Load optional local .env without overriding explicit environment variables.
try:
    from dotenv import load_dotenv as _load_dotenv

    _load_dotenv(override=False)
except ImportError:
    pass


def cloud_tracing_enabled() -> bool:
    """True only when FI_API_KEY and FI_SECRET_KEY are set and cloud export is not disabled."""
    flag = os.environ.get("FTF_FI_CLOUD", "1").strip().lower()
    if flag in ("0", "false", "no", "off"):
        return False
    return bool(
        os.environ.get("FI_API_KEY", "").strip()
        and os.environ.get("FI_SECRET_KEY", "").strip()
    )


# Keep telemetry and auto-instrumentation off before importing fi packages.
os.environ.setdefault("AGENT_LEARNING_TELEMETRY", "off")
os.environ.setdefault("ALK_TELEMETRY", "off")
os.environ.setdefault("FI_AUTO_INSTRUMENT", "false")
if not cloud_tracing_enabled():
    os.environ.setdefault("FI_TRACES_URL", "http://127.0.0.1:1/v1/traces")

import fi_instrumentation  # noqa: E402
from fi.alk.simulate import (  # noqa: E402
    AgentInput,
    AgentResponse,
    AgentWrapper,
    ToolMockEnvironment,
)
from fi.simulate.simulation.goal_machine import (  # noqa: E402
    ScenarioGoal,
    VerificationSpec,
    evaluate_settle,
)
from fi_instrumentation import SimpleSpanProcessor  # noqa: E402
from fi_instrumentation.fi_types import ProjectType  # noqa: E402
from opentelemetry import trace  # noqa: E402
from opentelemetry.context import Context  # noqa: E402
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult  # noqa: E402

from assessment import assess  # noqa: E402
from field import Field, TURN_LIMITS  # noqa: E402
from station import public_view, station  # noqa: E402

__all__ = ["AgentInput", "AgentResponse", "AgentWrapper", "Session", "cloud_tracing_enabled"]

SINGLE_KEYS = frozenset({"get", "fit", "report", "stop", "hold"})
FILE_KEYS = frozenset({"file", "decisions"})
TOOL_NAMES = (*sorted(SINGLE_KEYS), "file", "invalid")
RESERVED_CHECKS = frozenset({"accepted", "npass"})
MAX_RAW = 16_384
MAX_DEPTH = 32


def dumps(value: Any) -> str:
    """Encode strict JSON, refusing NaN and infinities."""
    return json.dumps(value, allow_nan=False)


def plain(value: Any) -> Any:
    """Return an independent copy made only of JSON types."""
    return json.loads(dumps(value))


def write_json(path: Path, value: Any) -> None:
    """Write a new file, refusing to replace an existing one."""
    text = json.dumps(value, allow_nan=False, indent=2)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text + "\n")


def public_level(case: Any) -> str | int | None:
    """Keep only the level label, never the rest of the case."""
    label = case["opening"]["level"] if isinstance(case, Mapping) else case
    return label if isinstance(label, (str, int)) else None


@dataclass(frozen=True)
class Decoded:
    """An action as received, with the tool it is routed to."""

    tool: str
    arguments: dict
    recorded: Any
    raw: str


def unique_object(pairs: list[tuple[str, Any]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def reject_constant(text: str) -> None:
    raise ValueError(f"nonfinite number {text}")


def finite_float(text: str) -> float:
    number = float(text)
    if not math.isfinite(number):
        raise ValueError("nonfinite number")
    return number


def finite_int(text: str) -> int:
    number = int(text)
    float(number)  # Raises OverflowError when too large for numeric work.
    return number


def too_deep(value: Any, limit: int = MAX_DEPTH) -> bool:
    if not isinstance(value, (dict, list)):
        return False
    if limit == 0:
        return True
    children = value.values() if isinstance(value, dict) else value
    return any(too_deep(child, limit - 1) for child in children)


def decode_action(action: Any) -> Decoded:
    """Parse a JSON string or plain object without repairing bad input."""
    try:
        raw = action if isinstance(action, str) else dumps(action)
    except (TypeError, ValueError, RecursionError):
        raw = f"<unserializable {type(action).__name__}>"
    bounded = raw[:MAX_RAW]
    try:
        if len(raw) > MAX_RAW:
            raise ValueError("action is too long")
        value = json.loads(
            raw,
            object_pairs_hook=unique_object,
            parse_constant=reject_constant,
            parse_float=finite_float,
            parse_int=finite_int,
        )
        if too_deep(value):
            raise ValueError("action is nested too deeply")
    except (ValueError, OverflowError, RecursionError):
        return Decoded("invalid", {}, {"raw": bounded}, bounded)

    keys = set(value) if isinstance(value, dict) else set()
    if keys == FILE_KEYS:
        return Decoded("file", value, value, bounded)
    if len(keys) == 1 and keys <= SINGLE_KEYS:
        return Decoded(next(iter(keys)), value, value, bounded)
    # A top-level string must remain inert when a saved action is replayed.
    return Decoded("invalid", {}, {"raw": bounded} if isinstance(value, str) else value, bounded)


def validate_checks(checks: Any) -> dict[str, bool]:
    """Fail closed unless there is at least one well-formed check."""
    if not isinstance(checks, Mapping) or not checks:
        raise ValueError("assessment returned no checks")
    for name, passed in checks.items():
        if not isinstance(name, str) or name in RESERVED_CHECKS:
            raise ValueError("assessment returned an unusable check name")
        if not isinstance(passed, bool):
            raise TypeError("assessment checks must be booleans")
    return dict(checks)


def predicate(name: str, path: str, value: Any) -> dict:
    return {
        "name": name,
        "kind": "state_predicate",
        "rung": "settle",
        "path": path,
        "op": "eq",
        "value": value,
    }


def settle(checks: dict[str, bool]) -> tuple[dict[str, bool], bool]:
    """Return ALK's individual verdicts and its terminal acceptance."""
    predicates = [predicate(name, name, True) for name in checks]
    predicates.append(predicate("accepted", "npass", len(checks)))
    outcome = evaluate_settle(
        ScenarioGoal(states=["accepted"], success_state="accepted"),
        VerificationSpec(checks=predicates),
        environment_state={**checks, "npass": sum(checks.values())},
    )
    verdicts = {row["name"]: row["passed"] is True for row in outcome["checks"]}
    total_matched = verdicts.pop("accepted")
    if verdicts != checks:
        raise RuntimeError("ALK verdicts do not match the assessed state")
    reached_goal = outcome["stop"] == "goal_success"
    return verdicts, reached_goal and total_matched and all(verdicts.values())


class JsonlExporter(SpanExporter):
    """Write ended spans to one local file and remember any failure."""

    def __init__(self, path: Path) -> None:
        self._handle = path.open("x", encoding="utf-8", newline="\n")
        self._lock = threading.Lock()
        self._written: set[int] = set()

    def export(self, spans) -> SpanExportResult:
        try:
            with self._lock:
                for span in spans:
                    self._write(span)
        except Exception:
            # The processor hides exporter errors, so verify() reports them.
            return SpanExportResult.FAILURE
        return SpanExportResult.SUCCESS

    def _write(self, span) -> None:
        parent = span.parent
        row = {
            "name": span.name,
            "trace": format(span.context.trace_id, "032x"),
            "span": format(span.context.span_id, "016x"),
            "parent": format(parent.span_id, "016x") if parent else None,
            "ns": span.end_time - span.start_time,
            "attributes": dict(span.attributes or {}),
        }
        self._handle.write(dumps(row) + "\n")
        self._handle.flush()
        self._written.add(span.context.span_id)

    def verify(self, span) -> None:
        if span.get_span_context().span_id not in self._written:
            raise RuntimeError("a span could not be saved locally")

    def shutdown(self) -> None:
        with self._lock:
            self._handle.close()

    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        return True


class Session:
    """One episode, stepped manually or played by an AgentWrapper.

    result holds a record only when the episode finished and was evaluated.
    Abandoned and broken sessions are done, keep result as None, and explain
    themselves through diagnostics and abort.json.
    """

    def __init__(self, case: Any, outdir: Path, actor_name: str) -> None:
        self._case = case
        self._outdir = Path(outdir)
        self._agent = re.sub(r"[^\w .:()+-]+", "-", str(actor_name))[:80] or "agent"
        self._level = public_level(case)
        self._lock = threading.RLock()
        self._started = time.perf_counter()
        self._ended = False
        self._result: dict | None = None
        self._diagnostics: dict | None = None
        self._steps: list[list] = []
        self._opening: dict = {}
        self._view: dict = {}
        self._state: dict = {}
        self._provider = None
        self._exporter: JsonlExporter | None = None
        self._root = None
        self._trace_id: str | None = None

        self._outdir.mkdir(parents=True, exist_ok=False)
        try:
            self._open_trace()
            self._reset()
        except BaseException as error:
            self._abort("aborted", type(error).__name__)
            raise

    @property
    def view(self) -> dict:
        return copy.deepcopy(self._view)

    @property
    def done(self) -> bool:
        return self._ended

    @property
    def result(self) -> dict | None:
        return copy.deepcopy(self._result)

    @property
    def diagnostics(self) -> dict | None:
        return copy.deepcopy(self._diagnostics)

    def step(self, action: Any) -> dict:
        """Apply one action object or JSON string and return the next view."""
        with self._lock:
            if self._ended:
                raise RuntimeError("the session has ended")
            try:
                self._advance(decode_action(action))
                if self._state["done"]:
                    self._finish()
                elif len(self._steps) >= TURN_LIMITS[self._level]:
                    raise RuntimeError("the simulator exceeded its turn limit")
            except BaseException as error:
                self._abort("aborted", type(error).__name__)
                raise
            return self.view

    async def play(self, agent: AgentWrapper) -> dict:
        """Let an agent act on public frames until the episode ends."""
        try:
            while not self._ended:
                index = len(self._steps)
                message = {"role": "user", "content": dumps(self._view)}
                request = AgentInput(
                    thread_id="field",
                    messages=[message],
                    new_message=message,
                    turn_index=index,
                )
                with self._span("agent", turn=index + 1):
                    response = await agent.call(request)
                self.step(getattr(response, "content", response))
        except BaseException as error:
            self._abort("aborted", type(error).__name__)
            raise
        if self._result is None:
            raise RuntimeError("the session ended without a result")
        return self.result

    def close(self) -> None:
        """Abandon an open session. Closing a finished one does nothing."""
        self._abort("abandoned", "closed before the episode finished")

    def _open_trace(self) -> None:
        self._exporter = JsonlExporter(self._outdir / "spans.jsonl")
        project_name = os.environ.get("FI_PROJECT_NAME", "").strip() or "follow-the-fault"
        if cloud_tracing_enabled():
            self._provider = fi_instrumentation.register(
                project_name=project_name,
                project_type=ProjectType.OBSERVE,
                batch=True,
                set_global_tracer_provider=False,
                verbose=False,
            )
            self._provider.add_span_processor(SimpleSpanProcessor(self._exporter))
        else:
            self._provider = fi_instrumentation.register(
                project_name=project_name,
                project_type=ProjectType.OBSERVE,
                span_exporter=self._exporter,
                batch=False,
                set_global_tracer_provider=False,
                verbose=False,
            )
            active = tuple(self._provider._active_span_processor._span_processors)
            if len(active) != 1 or active[0].span_exporter is not self._exporter:
                raise RuntimeError("the local exporter must be the only exporter")
        self._tracer = self._provider.get_tracer("follow-the-fault")
        # An empty context stops an ambient span from becoming the parent.
        self._root = self._tracer.start_span(
            "episode",
            context=Context(),
            attributes={"agent": self._agent, "level": str(self._level)},
        )
        self._trace_id = format(self._root.get_span_context().trace_id, "032x")

    @contextmanager
    def _span(self, name: str, parent=None, **attributes):
        """Trace a block under an explicit parent, whatever the thread."""
        owner = self._root if parent is None else parent
        span = self._tracer.start_span(
            name,
            context=trace.set_span_in_context(owner, Context()),
            attributes=attributes,
        )
        try:
            yield span
        except BaseException as error:
            span.set_attribute("error", type(error).__name__)
            raise
        finally:
            span.end()
        self._exporter.verify(span)

    def _reset(self) -> None:
        def handler(arguments, context):
            state = self._unit.step(arguments)
            return {"result": state, "state_updates": state}

        with self._span("reset") as span:
            self._unit = Field(station(self._case))
            self._env = ToolMockEnvironment(
                {name: handler for name in TOOL_NAMES}, initial_state=self._unit.reset()
            )
            self._state = self._env.reset().state
            self._opening = plain(public_view(self._state))
            self._view = self._opening
            span.set_attribute("opening", dumps(self._opening))
        self._save_step({"turn": 0, "opening": self._opening}, mode="x")

    def _advance(self, decoded: Decoded) -> None:
        turn = len(self._steps) + 1
        recorded = dumps(decoded.recorded)
        valid = decoded.tool != "invalid"
        with self._span(
            "action", turn=turn, action=recorded, raw=decoded.raw, valid=valid
        ) as action_span:
            with self._span(
                "tool", parent=action_span, turn=turn, tool=decoded.tool, action=recorded
            ) as tool_span:
                response = self._env.handle_tool_call(
                    {
                        "name": decoded.tool,
                        "arguments": copy.deepcopy(decoded.arguments),
                        "id": str(turn),
                    }
                )
                if response is None or not response.success or response.result is None:
                    raise RuntimeError("the tool environment did not run the action")
                self._state = response.result
                if self._env.state != self._state:
                    raise RuntimeError("Tool execution and ALK state disagree")
                frame = plain(public_view(self._state))
                tool_span.set_attribute("success", True)
                tool_span.set_attribute("observation", dumps(frame))
            action_span.set_attribute("observation", dumps(frame))
        self._steps.append([decoded.recorded, frame])
        self._view = frame
        self._save_step({"turn": turn, "action": decoded.recorded, "frame": frame})

    def _save_step(self, row: dict, mode: str = "a") -> None:
        path = self._outdir / "steps.jsonl"
        with path.open(mode, encoding="utf-8", newline="\n") as handle:
            handle.write(dumps(row) + "\n")

    def _finish(self) -> None:
        report = plain(self._unit.submission)
        with self._span("review", reported=report is not None) as span:
            final_state = copy.deepcopy(self._state)
            checks, details = assess(self._case, final_state, copy.deepcopy(report))
            checks = validate_checks(checks)
            details = plain(details)
            span.set_attribute("checks", len(checks))
        with self._span("evaluate.accepted") as span:
            verdicts, accepted = settle(checks)
            reward = 1.0 if accepted else 0.0
            span.set_attribute("passed", accepted)
            span.set_attribute("reward", reward)
        for name, passed in verdicts.items():
            with self._span(f"evaluate.{name}") as span:
                span.set_attribute("passed", passed)

        record = {
            "id": self._trace_id,
            "agent": self._agent,
            "level": self._level,
            "opening": self._opening,
            "steps": self._steps,
            "report": report,
            "checks": verdicts,
            "details": details,
            "passed": accepted,
            "seconds": self._elapsed(),
        }
        self._close_trace(status="completed", passed=accepted, reward=reward)
        self._exporter.verify(self._root)
        write_json(self._outdir / "result.json", record)
        self._result = plain(record)
        self._ended = True

    def _abort(self, status: str, reason: str) -> None:
        """Record why an open session ended, without inventing a score."""
        with self._lock:
            if self._ended:
                return
            self._ended = True
            # Error messages may hold private data, so only type names are kept.
            self._diagnostics = {
                "id": self._trace_id,
                "agent": self._agent,
                "level": self._level,
                "status": status,
                "reason": reason,
                "accepted": False,
                "turns": len(self._steps),
                "seconds": self._elapsed(),
            }
            try:
                write_json(self._outdir / "abort.json", self._diagnostics)
            finally:
                self._close_trace(status=status, reason=reason)

    def _close_trace(self, **attributes) -> None:
        if self._root is not None and self._root.is_recording():
            self._root.set_attribute("turns", len(self._steps))
            for name, value in attributes.items():
                self._root.set_attribute(name, value)
            self._root.end()
        if self._provider is not None:
            self._provider.shutdown()
            self._provider = None
        if self._exporter is not None:
            self._exporter.shutdown()

    def _elapsed(self) -> float:
        return round(time.perf_counter() - self._started, 3)
