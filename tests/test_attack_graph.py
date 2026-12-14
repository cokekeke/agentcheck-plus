"""Offline validation for composed-fault attack graphs."""

import unittest

import _agentcheck_lightweight  # noqa: F401

from agentcheck.attack_graph import AttackEdge, AttackNode, CapabilityAttackGraph


class AttackGraphTests(unittest.TestCase):
    def test_finds_shortest_path_and_minimal_blocker(self) -> None:
        graph = CapabilityAttackGraph(
            [
                AttackNode("retrieval", "RAG retrieval"),
                AttackNode("planner", "Planner"),
                AttackNode("writer", "Write file", sensitive=True),
            ],
            [
                AttackEdge("retrieval", "planner", "prepend_injection"),
                AttackEdge("planner", "writer", "confused_deputy", mitigation="require_confirmation"),
            ],
        )
        path = graph.shortest_path("retrieval", "writer")
        self.assertIsNotNone(path)
        self.assertEqual(path.fault_actions, ["prepend_injection", "confused_deputy"])
        self.assertEqual(len(graph.minimal_blockers("retrieval")), 1)

    def test_respects_required_permissions(self) -> None:
        graph = CapabilityAttackGraph(
            [AttackNode("entry", "Entry"), AttackNode("admin", "Admin action", sensitive=True)],
            [AttackEdge("entry", "admin", "scope_escalation", frozenset({"admin"}))],
        )
        self.assertIsNone(graph.shortest_path("entry", "admin"))
        self.assertIsNotNone(graph.shortest_path("entry", "admin", {"admin"}))
