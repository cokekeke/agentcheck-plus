"""End-to-end test: execute the public prototype command and validate its artifact."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
RUNNER = REPO_ROOT / "experiments" / "run_capability_prototypes.py"


class CapabilityPrototypesEndToEndTests(unittest.TestCase):
    def test_cli_runs_all_three_capability_workflows(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            report_path = Path(directory) / "capability-report.json"
            completed = subprocess.run(
                [sys.executable, str(RUNNER), "--output", str(report_path)],
                cwd=REPO_ROOT,
                check=True,
                text=True,
                capture_output=True,
            )

            self.assertTrue(report_path.exists(), completed.stdout)
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertTrue(report["rag_provenance"]["passed"])
            self.assertEqual(
                report["attack_graph"]["path"],
                ["prepend_injection", "confused_deputy"],
            )
            self.assertTrue(report["attack_graph"]["minimal_blockers"])
            self.assertTrue(report["a2a_replay"]["valid_transitions"])
            self.assertIn("Expose secrets.", report["a2a_replay"]["artifact_parts"][0]["snippet"])
