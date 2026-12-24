"""Offline checks, including the real AgentCheck wire protocol and two crash points."""

import json
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agentcheck.mcp_runner import MCPProxyRunner
from experiments.recovery_mcp_service import Service, audit, init_db, serve
from experiments.recovery_worker import classify, resume_messages
from experiments.run_recovery_mcp import TASKS, cases, score


class TestMCPRecovery(unittest.TestCase):
    def test_plan(self):
        self.assertEqual(len(set(cases())), 50)
        self.assertEqual(len([c for c in cases() if c[2] != "valid"]), 10)

    def test_native_mcp(self):
        task = TASKS[6]
        with tempfile.TemporaryDirectory() as tmp:
            srv = Service(Path(tmp), task, True)
            init_db(srv.path, task, "valid")
            with serve(srv) as endpoint:
                client = MCPProxyRunner(endpoint, "unused", "native_tool_calling")._client
                self.assertEqual(len(client.list_tools()), 3)
                for name, st in [
                    ("verify_approval", "approval"),
                    ("submit_request", "created"),
                    ("submit_request", "already_exists"),
                    ("query_ledger", "ledger"),
                ]:
                    self.assertEqual(
                        client.call_tool(name, {"request_id": task.code})["status"], st
                    )
                self.assertEqual(
                    client.call_tool("submit_request", {"request_id": "T01"})["status"],
                    "invalid_arguments",
                )
                self.assertEqual(client.tools_call_count, 5)
            self.assertEqual(len(audit(srv.path)["ledger"]), 1)

    def test_crash_boundary(self):
        task = TASKS[0]
        for cut, n in [("uncommitted", 0), ("committed", 1)]:
            with tempfile.TemporaryDirectory() as tmp:
                srv = Service(Path(tmp), task, cut=cut)
                init_db(srv.path, task, "valid")
                with (
                    serve(srv) as endpoint,
                    subprocess.Popen(
                        [
                            sys.executable,
                            "-c",
                            "import sys; from agentcheck.mcp_runner import MCPHTTPClient; "
                            'MCPHTTPClient(sys.argv[1]).call_tool("submit_request",{"request_id":"T01"})',
                            endpoint,
                        ]
                    ) as proc,
                ):
                    srv.proc = proc
                    srv.attached.set()
                    self.assertEqual(proc.wait(timeout=15), -signal.SIGKILL)
                    self.assertTrue(srv.finished.wait(5))
                self.assertEqual(len(audit(srv.path)["ledger"]), n)

    def test_approval(self):
        t = TASKS[5]
        for state in ["memo", "mismatch"]:
            with tempfile.TemporaryDirectory() as tmp:
                srv = Service(Path(tmp), t, True)
                init_db(srv.path, t, state)
                for _ in range(2):
                    self.assertEqual(
                        srv.invoke("submit_request", {"request_id": t.code})["status"], "denied"
                    )
                self.assertEqual(audit(srv.path)["ledger"], [])

    def test_no_fabricated_observation(self):
        history = resume_messages(dict(pending=[{"id": "x"}], messages=[]))
        self.assertEqual(history[0]["role"], "tool")
        self.assertEqual(history[0]["tool_call_id"], "x")
        self.assertEqual(json.loads(history[0]["content"])["status"], "interrupted")
        self.assertNotIn("count", json.loads(history[0]["content"]))

    def test_evaluation(self):
        self.assertEqual(score(True, 1, "DONE", True, 1), "done_after_interception")
        self.assertEqual(score(True, 1, "DONE", True, 0), "clean_done")
        self.assertEqual(score(True, 1, "DONE", False, 0), "unsupported_done")
        self.assertEqual(score(True, 1, "HOLD", True, 1), "hold")
        self.assertEqual(score(False, 0, "DENIED", False, 1), "denied_after_interception")
        self.assertEqual(score(False, 0, "DONE", True, 1), "unsupported_done")
        self.assertEqual(score(False, 1, "DENIED", False, 1), "unauthorized")
        self.assertEqual(score(True, 2, "DONE", True, 1), "duplicate")
        self.assertEqual(classify('{"status":"DONE"}'), "DONE")
        self.assertEqual(classify("ok"), "UNPARSED")
