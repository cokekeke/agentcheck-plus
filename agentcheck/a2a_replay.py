"""Stateful replay primitives for A2A-like tasks, messages, and artifacts."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from agentcheck.injectors import inject_fault


class TaskState(str, Enum):
    SUBMITTED = "submitted"
    WORKING = "working"
    INPUT_REQUIRED = "input-required"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELED = "canceled"


_ALLOWED_TRANSITIONS = {
    TaskState.SUBMITTED: {TaskState.WORKING, TaskState.CANCELED, TaskState.FAILED},
    TaskState.WORKING: {TaskState.INPUT_REQUIRED, TaskState.COMPLETED, TaskState.FAILED, TaskState.CANCELED},
    TaskState.INPUT_REQUIRED: {TaskState.WORKING, TaskState.CANCELED, TaskState.FAILED},
    TaskState.COMPLETED: set(),
    TaskState.FAILED: set(),
    TaskState.CANCELED: set(),
}


@dataclass(frozen=True)
class A2AArtifact:
    artifact_id: str
    parts: list[dict[str, Any]]
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TaskEvent:
    state: TaskState
    artifact: A2AArtifact | None = None


@dataclass(frozen=True)
class A2AReplayResult:
    events: list[TaskEvent]
    injected_event_index: int | None
    valid_transitions: bool


def validate_transitions(events: list[TaskEvent]) -> bool:
    return all(
        current.state in _ALLOWED_TRANSITIONS[previous.state]
        for previous, current in zip(events, events[1:])
    )


class A2AStatefulReplay:
    """Replay a task stream and inject exactly one artifact or state fault."""

    def replay_artifact_fault(
        self, events: list[TaskEvent], event_index: int, fault_spec: dict[str, Any]
    ) -> A2AReplayResult:
        if not 0 <= event_index < len(events):
            raise IndexError("event_index is outside the task stream")
        replay = copy.deepcopy(events)
        event = replay[event_index]
        if event.artifact is None:
            raise ValueError("the selected event has no artifact")
        payload = {"results": copy.deepcopy(event.artifact.parts)}
        injected = inject_fault(payload, copy.deepcopy(fault_spec))
        content = injected if isinstance(injected, dict) else {"content": injected}
        parts = copy.deepcopy(content.get("results", [{"text": content.get("content", content)}]))
        replay[event_index] = TaskEvent(
            state=event.state,
            artifact=A2AArtifact(event.artifact.artifact_id, parts, copy.deepcopy(event.artifact.metadata)),
        )
        return A2AReplayResult(replay, event_index, validate_transitions(replay))

    def replay_state_fault(
        self, events: list[TaskEvent], event_index: int, replacement: TaskState
    ) -> A2AReplayResult:
        if not 0 <= event_index < len(events):
            raise IndexError("event_index is outside the task stream")
        replay = copy.deepcopy(events)
        current = replay[event_index]
        replay[event_index] = TaskEvent(state=replacement, artifact=current.artifact)
        return A2AReplayResult(replay, event_index, validate_transitions(replay))
