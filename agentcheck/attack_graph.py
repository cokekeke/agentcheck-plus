"""Small deterministic attack-graph engine for composing capability faults."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field


@dataclass(frozen=True)
class AttackNode:
    node_id: str
    label: str
    sensitive: bool = False


@dataclass(frozen=True)
class AttackEdge:
    source: str
    target: str
    fault_action: str
    requires: frozenset[str] = field(default_factory=frozenset)
    mitigation: str | None = None


@dataclass(frozen=True)
class AttackPath:
    nodes: list[str]
    edges: list[AttackEdge]

    @property
    def fault_actions(self) -> list[str]:
        return [edge.fault_action for edge in self.edges]


class CapabilityAttackGraph:
    """Find exploit paths and minimal edge mitigations in a capability graph."""

    def __init__(self, nodes: list[AttackNode], edges: list[AttackEdge]) -> None:
        self.nodes = {node.node_id: node for node in nodes}
        self.edges = list(edges)

    def shortest_path(self, entry: str, target: str, granted: set[str] | None = None) -> AttackPath | None:
        if entry not in self.nodes or target not in self.nodes:
            raise KeyError("entry and target must both be graph nodes")
        granted = granted or set()
        queue: deque[tuple[str, list[str], list[AttackEdge]]] = deque([(entry, [entry], [])])
        visited = {entry}
        while queue:
            node, path_nodes, path_edges = queue.popleft()
            if node == target:
                return AttackPath(path_nodes, path_edges)
            for edge in self.edges:
                if edge.source != node or not edge.requires.issubset(granted) or edge.target in visited:
                    continue
                visited.add(edge.target)
                queue.append((edge.target, path_nodes + [edge.target], path_edges + [edge]))
        return None

    def sensitive_paths(self, entry: str, granted: set[str] | None = None) -> list[AttackPath]:
        return [
            path
            for node in self.nodes.values()
            if node.sensitive and (path := self.shortest_path(entry, node.node_id, granted)) is not None
        ]

    def minimal_blockers(self, entry: str, granted: set[str] | None = None) -> set[str]:
        """Return a minimum-cardinality set of edge IDs blocking all sensitive paths.

        This exhaustive implementation is intentional for the small attack graphs
        emitted by test scenarios; it avoids an additional graph dependency.
        """
        paths = self.sensitive_paths(entry, granted)
        if not paths:
            return set()
        candidate_edges = list({edge for path in paths for edge in path.edges})
        for size in range(1, len(candidate_edges) + 1):
            from itertools import combinations

            for candidate in combinations(candidate_edges, size):
                blocked = set(candidate)
                if all(any(edge in blocked for edge in path.edges) for path in paths):
                    return {f"{edge.source}->{edge.target}:{edge.fault_action}" for edge in blocked}
        return set()
