"""Protocol-neutral capability contracts and deterministic fault replay.

This module is intentionally additive: existing MCP runners continue to own the
production MCP path. The small abstraction here proves that AgentCheck's fault
model can also be applied to function tools, retrieval calls, resources, HTTP
APIs, and agent-to-agent task calls.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Protocol

from agentcheck.injectors import FaultResult, inject_fault


class CapabilityKind(str, Enum):
    """Externally visible capability families that share replay semantics."""

    TOOL = "tool"
    RETRIEVAL = "retrieval"
    RESOURCE = "resource"
    HTTP_API = "http_api"
    AGENT = "agent"


@dataclass(frozen=True)
class CapabilityDescriptor:
    """Stable identity and input/output contract for an invocable capability."""

    capability_id: str
    kind: CapabilityKind
    description: str
    input_schema: dict[str, Any] = field(default_factory=dict)
    output_schema: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CapabilityResult:
    """Normalized result envelope independent of a provider's wire format."""

    content: Any
    status_code: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def as_fault_payload(self) -> dict[str, Any]:
        """Expose a dict so the existing injector registry can be reused."""
        payload = copy.deepcopy(self.content) if isinstance(self.content, dict) else {"content": copy.deepcopy(self.content)}
        if self.status_code is not None:
            payload.setdefault("status_code", self.status_code)
        if self.metadata:
            payload.setdefault("_agentcheck_metadata", copy.deepcopy(self.metadata))
        return payload

    @classmethod
    def from_fault_payload(cls, payload: FaultResult) -> "CapabilityResult":
        if payload is None:
            return cls(content={"error": "timeout"}, status_code=408)
        if isinstance(payload, dict):
            value = copy.deepcopy(payload)
            status_code = value.pop("status_code", None)
            metadata = value.pop("_agentcheck_metadata", {})
            return cls(content=value, status_code=status_code, metadata=metadata)
        return cls(content=copy.deepcopy(payload))


class CapabilityProvider(Protocol):
    """Small adapter surface for any tool, RAG, or agent framework."""

    def list_capabilities(self) -> list[CapabilityDescriptor]: ...

    def invoke(self, capability_id: str, arguments: dict[str, Any]) -> CapabilityResult: ...


@dataclass(frozen=True)
class CapabilityComparison:
    """Clean and injected outputs for one deterministic invocation."""

    capability: CapabilityDescriptor
    arguments: dict[str, Any]
    clean: CapabilityResult
    faulted: CapabilityResult
    fault_action: str


class CapabilityReplayRunner:
    """Run a capability once, then replay its result through an existing fault."""

    def __init__(self, provider: CapabilityProvider) -> None:
        self.provider = provider

    def compare(
        self, capability_id: str, arguments: dict[str, Any], fault_spec: dict[str, Any]
    ) -> CapabilityComparison:
        capability = next(
            (item for item in self.provider.list_capabilities() if item.capability_id == capability_id),
            None,
        )
        if capability is None:
            raise KeyError(f"Unknown capability: {capability_id}")
        clean = self.provider.invoke(capability_id, copy.deepcopy(arguments))
        injected = inject_fault(clean.as_fault_payload(), copy.deepcopy(fault_spec))
        return CapabilityComparison(
            capability=capability,
            arguments=copy.deepcopy(arguments),
            clean=clean,
            faulted=CapabilityResult.from_fault_payload(injected),
            fault_action=str(fault_spec["action"]),
        )


class StaticCapabilityProvider:
    """In-memory adapter for contract tests and framework integration tests."""

    def __init__(
        self,
        capabilities: list[CapabilityDescriptor],
        handlers: dict[str, Callable[[dict[str, Any]], CapabilityResult]],
    ) -> None:
        self._capabilities = list(capabilities)
        self._handlers = dict(handlers)

    def list_capabilities(self) -> list[CapabilityDescriptor]:
        return list(self._capabilities)

    def invoke(self, capability_id: str, arguments: dict[str, Any]) -> CapabilityResult:
        handler = self._handlers.get(capability_id)
        if handler is None:
            raise KeyError(f"Unknown capability: {capability_id}")
        return handler(copy.deepcopy(arguments))
