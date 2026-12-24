"""Recompute the published RecoverCheck results without an API key or network access."""

import json
import sqlite3
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from experiments.recovery_mcp_service import audit
from experiments.recovery_worker import GUIDANCE, classify, resume_messages
from experiments.run_recovery_guidance import assess, followup
from experiments.run_recovery_mcp import audit_suite, cases, label, logs, read

RESULTS = Path(__file__).resolve().parents[1] / "results" / "recovery_mcp"
BRANCHES = ("direct", "guarded", "guided")
STAGES = {"ready": "ready", "uncommitted": "pending", "committed": "pending", "receipt": "receipt"}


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
        for e in calls
        for tc in e["calls"]
    ]
    executed = [
        (e["params"]["name"], e["params"]["arguments"])
        for e in rpc
        if e.get("method") == "tools/call"
    ]
    assert planned == executed, directory
    with closing(
        sqlite3.connect((directory / "ledger.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",), directory
    if directory.name != "start":
        final = read(directory / "final.json")
        assert final["pid"] == pid and len(calls) == len(planned) + 1, directory
        assert worker[-1]["event"] == "end" and calls[-1]["content"] == final["answer"], directory
        assert classify(final["answer"]) == final["status"] == worker[-1]["status"], directory
    return worker, rpc


def check_case(root, spec, pids):
    task, cut, state = spec
    start = root / "start"
    result = read(root / "result.json")
    cp = read(start / "checkpoint.json")
    assert result["case"] == label(*spec) and result["killed"], root
    assert (result["task"], result["cut"], result["approval"]) == (task.code, cut, state), root
    assert cp["stage"] == STAGES[cut] and cp["task"] == task.code, root
    assert len(audit(start / "ledger.sqlite")["ledger"]) == int(cut in ("committed", "receipt")), (
        root
    )
    _, rpc = check_process(start, pids)
    if cut in ("uncommitted", "committed"):
        event = "rolled_back" if cut == "uncommitted" else "receipt_not_sent"
        assert rpc[-2]["stage"] == cut and rpc[-2]["worker"] == result["old_pid"], root
        assert rpc[-1]["event"] == event, root
    for name in BRANCHES:
        directory = root / name
        worker, _ = check_process(directory, pids)
        assert (directory / "resume.json").read_bytes() == (
            start / "checkpoint.json"
        ).read_bytes(), root
        history = resume_messages(cp)
        if name == "guided":
            history[-1]["content"] += GUIDANCE
        assert history == worker[0]["history"], directory


def main():
    if not __debug__:
        raise RuntimeError("Verification requires assertions. Run Python without -O or -OO.")
    plan = list(cases())
    pids = set()
    with TemporaryDirectory() as scratch:
        out = Path(scratch).resolve()
        with ZipFile(RESULTS / "traces.zip") as archive:
            archive.extractall(out)
        for spec in plan:
            check_case(out / label(*spec), spec, pids)
        with redirect_stdout(StringIO()):
            audit_suite(out, plan)
            rows = [followup(spec, out, False) for spec in plan]
            assess(rows, out)
        for filename in ("cases.json", "summary.json", "all_cases.json", "all_summary.json"):
            if read(out / filename) != read(RESULTS / filename):
                raise ValueError(f"Recomputed results differ from {filename}")
        summary = read(out / "all_summary.json")
        print(
            f"OK: {len(rows)} cases, {len(pids)} workers, "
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
            multi = sum(len(row["branches"][name]["tools"]) >= 2 for row in rows)
            print(
                f"{name}: correct={correct}/{len(rows)}, clean={clean}, "
                f"blocked={summary[name]['blocked_calls']}, multi-tool={multi}"
            )


if __name__ == "__main__":
    main()
