"""Exploratory follow-up to run_recovery_mcp. Keep MCP guards fixed, add a recovery reminder.

python -m experiments.run_recovery_guidance --output-dir results/recovery_mcp --live
Omit --live to independently re-audit all three conditions without API calls.
"""

import argparse
import shutil
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from experiments.recovery_worker import GUIDANCE
from experiments.run_recovery_mcp import (
    Service,
    audit_suite,
    cases,
    execute,
    label,
    logs,
    read,
    summarize_branch,
    write,
)


def followup(spec, out, live):
    task, cut, state = spec
    root = out / label(*spec)
    original = read(root / "result.json")
    if not original["killed"]:
        return original
    start = root / "start"
    d = root / "guided"
    if live and not (d / "process.json").exists():
        d.mkdir(exist_ok=False)
        for src, dest in [
            ("ledger.sqlite", "ledger.sqlite"),
            ("checkpoint.json", "resume.json"),
            ("config.json", "config.json"),
        ]:
            shutil.copyfile(start / src, d / dest)
        execute(Service(d, task, guarded=True), "guided")
    b = summarize_branch(root, "guided", task, state == "valid")
    original["branches"]["guided"] = b
    frozen = logs(root / "guarded" / "worker.jsonl")[0]["history"]
    assert frozen == logs(root / "direct" / "worker.jsonl")[0]["history"]
    frozen[-1]["content"] += GUIDANCE
    assert frozen == logs(d / "worker.jsonl")[0]["history"]
    if live:
        print(root.name, b["outcome"], b["tools"], flush=True)
    return original


def assess(rows, out):
    conditions = ("direct", "guarded", "guided")
    summary = {}
    ids = set()
    for policy in ("start", *conditions):
        workers = [out / r["case"] / policy for r in rows if policy == "start" or r["killed"]]
        calls = [e for d in workers for e in logs(d / "worker.jsonl") if e["event"] == "model"]
        tools = [
            e for d in workers for e in logs(d / "mcp.jsonl") if e.get("method") == "tools/call"
        ]
        assert sum(len(x["calls"]) for x in calls) == len(tools)
        assert all(
            x["model"] == read(out / rows[0]["case"] / "start" / "config.json")["model"]
            for x in calls
        )
        for x in calls:
            assert x["request_id"] not in ids
            ids.add(x["request_id"])
        summary[policy] = dict(
            processes=len(workers),
            completions=len(calls),
            tokens=sum(x["tokens"] or 0 for x in calls),
            tools=len(tools),
            breakdown=Counter(x["params"]["name"] for x in tools),
        )
        if policy == "start":
            continue
        bs = [r["branches"][policy] for r in rows if r["killed"]]
        groups = {}
        for r in rows:
            if not r["killed"]:
                continue
            k = r["cut"] if r["approval"] == "valid" else r["approval"]
            groups.setdefault(k, []).append(r["branches"][policy])
        summary[policy].update(
            outcomes=Counter(b["outcome"] for b in bs),
            statuses=Counter(b["status"] for b in bs),
            blocked_calls=sum(b["blocked"] for b in bs),
            wrong_attempts=sum(b["wrong_attempts"] for b in bs),
            blocked_cases=sum(b["blocked"] > 0 for b in bs),
            at_risk_cases=sum(b["wrong_attempts"] > 0 for b in bs),
            by_group={
                k: dict(
                    outcome=Counter(b["outcome"] for b in g),
                    first=Counter(b["tools"][0] if b["tools"] else "final_answer" for b in g),
                    tools=Counter(t for b in g for t in b["tools"]),
                )
                for k, g in groups.items()
            },
        )
    write(out / "all_cases.json", rows)
    write(out / "all_summary.json", summary)
    print({k: {m: n for m, n in v.items() if m != "by_group"} for k, v in summary.items()})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live", action="store_true")
    p.add_argument("--output-dir", type=Path, required=True)
    ns = p.parse_args()
    out = ns.output_dir.resolve()
    plan = list(cases())
    audit_suite(out, plan)
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(lambda spec: followup(spec, out, ns.live), plan))
    assess(rows, out)


if __name__ == "__main__":
    main()
