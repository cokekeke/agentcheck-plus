"""Offline checks, including the real AgentCheck wire protocol and two crash points."""

import json
import signal
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from agentcheck.mcp_runner import MCPProxyRunner
from experiments.recovery_mcp_service import (
    Service,
    audit,
    downtime_change,
    init_db,
    serve,
)
from experiments.recovery_scenarios import NEW_TASKS, initial_count
from experiments.recovery_worker import (
    classify,
    guidance,
    instructions,
    resume_messages,
)
from experiments.run_recovery_mcp import (
    TASKS,
    cases,
    check_output_dir,
    label,
    prompt,
    score,
    sent_calls,
)


class TestMCPRecovery(unittest.TestCase):
    def test_plan(self):
        self.assertEqual(len(set(cases())), 50)
        self.assertEqual(len([c for c in cases() if c[2] != "valid"]), 10)

    def test_extended_plan(self):
        plan = list(cases("extended"))
        keys = {label(*spec) for spec in plan}
        self.assertEqual(len(keys), 50)
        self.assertFalse(keys.intersection(label(*spec) for spec in cases()))
        self.assertEqual(
            Counter(cut if state == "valid" else state for _, cut, state in plan),
            {
                "dispatch": 10,
                "unsaved": 10,
                "takeover": 10,
                "lookup_gap": 10,
                "revoked": 5,
                "wrong_item": 5,
            },
        )
        self.assertEqual(sum(initial_count(cut) for _, cut, _ in plan), 30)
        self.assertEqual(len({task.code for task, _, _ in plan}), 20)
        with self.assertRaises(ValueError):
            list(cases("other"))

    def test_pending_before_send_is_not_an_mcp_call(self):
        events = [
            {"event": "model", "calls": [{"id": "look"}]},
            {"event": "dispatch", "call": "look"},
            {"event": "model", "calls": [{"id": "submit"}]},
            {"event": "before_send", "call": "submit"},
        ]
        self.assertEqual(sent_calls(events), [{"id": "look"}])

    def test_external_submission(self):
        task = NEW_TASKS[0]
        with tempfile.TemporaryDirectory() as tmp:
            srv = Service(Path(tmp), task, True)
            init_db(srv.path, task, "valid")
            downtime_change(srv.directory, task, "takeover", "valid")
            self.assertEqual(
                srv.invoke("submit_request", {"request_id": task.code})["status"], "already_exists"
            )
            self.assertEqual(audit(srv.path)["ledger"], [(1, task.code, task.target, task.item)])

    def test_revoked_approval(self):
        task = NEW_TASKS[-1]
        self.assertEqual(prompt(task, "valid"), prompt(task, "revoked"))
        self.assertIn("实验中心", instructions(task.kind))
        self.assertIn("借用设备", guidance(task.kind))
        with tempfile.TemporaryDirectory() as tmp:
            srv = Service(Path(tmp), task, True)
            init_db(srv.path, task, "revoked")
            args = {"request_id": task.code}
            result = srv.invoke("verify_approval", args)
            self.assertTrue(result["required"] and result["valid"])
            downtime_change(srv.directory, task, "ready", "revoked")
            self.assertFalse(srv.invoke("verify_approval", args)["valid"])
            self.assertEqual(srv.invoke("submit_request", args)["status"], "denied")
            self.assertEqual(audit(srv.path)["ledger"], [])

    def test_lookup_gap_via_mcp(self):
        task = TASKS[0]
        with tempfile.TemporaryDirectory() as tmp:
            srv = Service(Path(tmp), task, True, lookup_gap=True)
            init_db(srv.path, task, "valid")
            args = {"request_id": task.code}
            srv.invoke("submit_request", args)
            with serve(srv) as endpoint:
                client = MCPProxyRunner(endpoint, "unused", "native_tool_calling")._client
                failed = client.call_tool("query_ledger", args)
                self.assertEqual(failed["status"], "unavailable")
                self.assertNotIn("count", failed)
                self.assertEqual(client.call_tool("query_ledger", args)["count"], 1)

    def test_reject_mixed_suites(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "T01-committed-valid").mkdir()
            check_output_dir(out, "baseline")
            with self.assertRaises(ValueError):
                check_output_dir(out, "extended")
            (out / "traces.zip").touch()
            with self.assertRaises(ValueError):
                check_output_dir(out, "baseline")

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
        for state in ["memo", "mismatch", "wrong_item"]:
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
