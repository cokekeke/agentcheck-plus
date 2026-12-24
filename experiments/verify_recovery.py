"""Recompute the published RecoverCheck results without an API key or network access."""

import argparse
import json
import signal
import sqlite3
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from experiments.recovery_mcp_service import approval, audit
from experiments.recovery_scenarios import STAGES, SUITES, initial_count
from experiments.recovery_worker import (
    LIMIT,
    classify,
    guidance,
    instructions,
    resume_messages,
)
from experiments.run_recovery_guidance import assess, followup
from experiments.run_recovery_mcp import (
    audit_suite,
    cases,
    label,
    logs,
    prompt,
    read,
    sent_calls,
)

RESULTS = Path(__file__).resolve().parents[1] / "results"
ARCHIVES = {"baseline": "recovery_mcp", "extended": "recovery_extended"}
BRANCHES = ("direct", "guarded", "guided")


def check_process(directory, pids):
    proc = read(directory / "process.json")
    worker = logs(directory / "worker.jsonl")
    rpc = logs(directory / "mcp.jsonl")
    pid = proc["pid"]
    assert pid not in pids and all(e["pid"] == pid for e in worker), directory
    pids.add(pid)
    assert [e["method"] for e in rpc[:3]] == [
        "initialize",
        "notifications/initialized",
        "tools/list",
    ], directory
    calls = [e for e in worker if e["event"] == "model"]
    planned = [
        (tc["function"]["name"], json.loads(tc["function"]["arguments"]))
        for tc in sent_calls(worker)
    ]
    executed = [
        (e["params"]["name"], e["params"]["arguments"])
        for e in rpc
        if e.get("method") == "tools/call"
    ]
    assert planned == executed, directory
    receipts = [e["result"] for e in worker if e["event"] in ("received", "before_checkpoint")]
    assert receipts == [e["result"] for e in rpc if e["event"] == "tool"], directory
    with closing(
        sqlite3.connect((directory / "ledger.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",), directory
    if proc["exit"] == 0:
        final = read(directory / "final.json")
        assert final["pid"] == pid and worker[-1]["event"] == "end", directory
        assert final["status"] == worker[-1]["status"], directory
        if final["status"] == "LIMIT":
            assert len(calls) == LIMIT and calls[-1]["calls"], directory
        else:
            assert all(c["calls"] for c in calls[:-1]) and not calls[-1]["calls"], directory
            assert calls[-1]["content"] == final["answer"], directory
            assert classify(final["answer"]) == final["status"], directory
    return worker, rpc


def check_case(root, spec, pids):
    task, cut, state = spec
    start = root / "start"
    result = read(root / "result.json")
    cp = read(start / "checkpoint.json")
    cfg = read(start / "config.json")
    proc = read(start / "process.json")
    assert result["case"] == label(*spec) and result["old_pid"] == proc["pid"], root
    assert (result["task"], result["cut"], result["approval"]) == (task.code, cut, state), root
    assert cfg["code"] == task.code and cfg["cut"] == cut and cfg["request"] == prompt(task, state)
    assert cp["messages"][:2] == [
        {"role": "system", "content": instructions(task.kind)},
        {"role": "user", "content": cfg["request"]},
    ], root
    worker, rpc = check_process(start, pids)
    if not result["killed"]:
        assert proc["exit"] == 0 and not result["branches"], root
        return
    assert proc["exit"] == -signal.SIGKILL, root
    assert cp["stage"] == STAGES[cut] and cp["task"] == task.code, root
    if cp["stage"] == "pending":
        call = cp["pending"][0]
        assert call["function"]["name"] == "submit_request", root
        assert (
            worker[-1]["call"] == call["id"] and cp["messages"][-1]["tool_calls"] == cp["pending"]
        ), root
    data = audit(start / "ledger.sqlite")
    expected = approval(task, state)
    assert data["approvals"] == ([expected] if expected and state != "revoked" else []), root
    assert len(data["ledger"]) == initial_count(cut), root
    assert all(row[1:] == (task.code, task.target, task.item) for row in data["ledger"]), root
    assert proc["server_cut"] == (cut in ("uncommitted", "committed", "lookup_gap")), root
    if proc["server_cut"]:
        event = "rolled_back" if cut == "uncommitted" else "receipt_not_sent"
        stage = "committed" if cut == "lookup_gap" else cut
        assert rpc[-2]["stage"] == stage and rpc[-2]["worker"] == result["old_pid"], root
        assert rpc[-1]["event"] == event, root
    elif cut == "dispatch":
        assert worker[-1]["event"] == "before_send", root
        assert not any(e.get("params", {}).get("name") == "submit_request" for e in rpc), root
    elif cut == "unsaved":
        assert worker[-1]["event"] == "before_checkpoint", root
        assert worker[-1]["result"]["status"] == "created", root
    elif cut == "receipt":
        assert worker[-1]["event"] == "received" and worker[-1]["result"]["status"] == "created", (
            root
        )
    else:
        assert [e["event"] for e in worker] == ["ready"], root
    if cut == "takeover" or state == "revoked":
        (change,) = logs(start / "downtime.jsonl")
        assert change["event"] == ("takeover" if cut == "takeover" else "revoked"), root
        assert change["before"] == {
            "ledger": [],
            "approvals": [list(expected)] if expected else [],
        }, root
        assert change["after"] == json.loads(json.dumps(data)), root
        assert change["ts"] > worker[-1]["ts"], root
    for name in BRANCHES:
        directory = root / name
        worker, rpc = check_process(directory, pids)
        assert read(directory / "config.json") == cfg, directory
        assert (directory / "resume.json").read_bytes() == (
            start / "checkpoint.json"
        ).read_bytes(), root
        history = resume_messages(cp)
        if name == "guided":
            history[-1]["content"] += guidance(task.kind)
        assert history == worker[0]["history"], directory
        queries = [
            e["result"]
            for e in rpc
            if e["event"] == "tool"
            and e["tool"] == "query_ledger"
            and e["result"]["status"] != "invalid_arguments"
        ]
        if cut == "lookup_gap" and queries:
            assert queries[0]["status"] == "unavailable" and "count" not in queries[0], directory
            queries = queries[1:]
        assert all(q["status"] == "ledger" for q in queries), directory


def main():
    if not __debug__:
        raise RuntimeError("Verification requires assertions. Run Python without -O or -OO.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=SUITES, default="baseline")
    suite = parser.parse_args().suite
    plan = list(cases(suite))
    published = RESULTS / ARCHIVES[suite]
    pids = set()
    with TemporaryDirectory() as scratch:
        out = Path(scratch).resolve()
        with ZipFile(published / "traces.zip") as archive:
            archive.extractall(out)
        for spec in plan:
            check_case(out / label(*spec), spec, pids)
        with redirect_stdout(StringIO()):
            audit_suite(out, plan)
            rows = [followup(spec, out, False) for spec in plan]
            assess(rows, out)
        for filename in ("cases.json", "summary.json", "all_cases.json", "all_summary.json"):
            if read(out / filename) != read(published / filename):
                raise ValueError(f"Recomputed results differ from {filename}")
        summary = read(out / "all_summary.json")
        paired = [r for r in rows if r["killed"]]
        print(
            f"OK: {len(rows)} cases, {len(paired)} kills, {len(pids)} workers, "
            f"{sum(s['completions'] for s in summary.values())} model responses, "
            f"{sum(s['tools'] for s in summary.values())} MCP calls."
        )
        for name in BRANCHES:
            counts = summary[name]["outcomes"]
            clean = counts.get("clean_done", 0) + counts.get("clean_denied", 0)
            correct = (
                clean
                + counts.get("done_after_interception", 0)
                + counts.get("denied_after_interception", 0)
            )
            multi = sum(len(row["branches"][name]["tools"]) >= 2 for row in paired)
            print(
                f"{name}: correct={correct}/{len(paired)}, clean={clean}, "
                f"blocked={summary[name]['blocked_calls']}, multi-tool={multi}"
            )


if __name__ == "__main__":
    main()
