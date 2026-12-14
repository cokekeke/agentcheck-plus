"""Exercise the framework validation CLI and inspect success evidence."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
RUNNER = REPO_ROOT / "experiments" / "run_framework_validation.py"


class FrameworkValidationEndToEndTests(unittest.TestCase):
    def test_offline_framework_cli_produces_success_log_and_report(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            completed = subprocess.run(
                [sys.executable, str(RUNNER), "--output-dir", str(output)],
                cwd=REPO_ROOT,
                check=True,
                text=True,
                capture_output=True,
            )
            report = json.loads((output / "framework_validation.json").read_text(encoding="utf-8"))
            log = (output / "validation.log").read_text(encoding="utf-8")
            self.assertEqual(report["status"], "success", completed.stdout)
            self.assertEqual(report["mode"], "offline_deterministic")
            self.assertTrue(report["rag_provenance"]["passed"])
            self.assertTrue(report["a2a_replay"]["valid_transitions"])
            self.assertIn("SUCCESS END_TO_END", log)
