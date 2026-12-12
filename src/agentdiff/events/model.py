from __future__ import annotations

import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Self

from pydantic import BaseModel, Field, model_validator

from agentdiff.security.redact import redact_obj

MAX_PAYLOAD_TEXT = 2048
EVENT_TYPES = frozenset(
    {
        "run_started",
        "run_completed",
        "run_failed",
        "agent_message",
        "tool_call",
        "tool_result",
        "token_usage",
        "model_request",
        "file_changed",
        "command_executed",
        "verification_started",
        "verification_completed",
        "timeout",
        "budget_exceeded",
        "warning",
        "raw",
    }
)


def _cap(value):
    if isinstance(value, str) and len(value) > MAX_PAYLOAD_TEXT:
        suffix = "…[truncated]"
        return value[: MAX_PAYLOAD_TEXT - len(suffix)] + suffix
    if isinstance(value, dict):
        return {k: _cap(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_cap(v) for v in value]
    return value


class AgentEvent(BaseModel):
    schema_version: int = 1
    run_id: str = ""
    sequence: int = -1
    timestamp: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    event_type: str = "raw"
    source: str = ""
    payload: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def _sanitize(self) -> AgentEvent:
        if self.event_type not in EVENT_TYPES:
            self.payload = {**self.payload, "original_type": self.event_type}
            self.event_type = "raw"
        self.payload = _cap(redact_obj(self.payload))
        return self


class EventWriter:
    def __init__(self, path: Path, run_id: str) -> None:
        self.path = Path(path)
        self.run_id = run_id
        self._seq = 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self.path.open("a", encoding="utf-8")

    def write(self, event: AgentEvent) -> AgentEvent:
        event.run_id = self.run_id
        event.sequence = self._seq
        self._seq += 1
        event.timestamp = datetime.now(UTC).isoformat()
        self._fh.write(event.model_dump_json() + "\n")
        self._fh.flush()
        return event

    def close(self) -> None:
        self._fh.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def read_events(path: Path) -> Iterator[AgentEvent]:
    p = Path(path)
    if not p.exists():
        return
    with p.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                data = {"event_type": "raw", "payload": {"text": line}}
            yield AgentEvent.model_validate(data)


def now_ts() -> float:
    return time.time()
