"""Run one task with one model in the sandbox, check it, append a row to results.csv.

Usage: python3 harness.py <task> <provider/model> [repeats]
"""

import csv
import json
import math
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

LAB = Path(__file__).resolve().parent
LIMIT = "900"  # seconds per agent run
FIELDS = [
    "run", "task", "model", "agent_exit", "tests_passed", "seconds", "steps",
    "tokens_in", "tokens_cached", "tokens_out", "cost_reported",
    "review_minutes", "accepted", "failure_note",  # these three: filled in by hand
]  # fmt: skip


def compose(args, env, out):
    cmd = ["docker", "compose", "run", "--rm", "-T", *args]
    with open(out, "w") as f:
        return subprocess.run(
            cmd, cwd=LAB, env=env, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL
        ).returncode


def as_dict(value):
    return value if isinstance(value, dict) else {}


def as_number(value):
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    return value if ok else 0


def usage(events):
    """Add up steps, tokens and cost. The events are untrusted, so skip anything malformed."""
    t = dict(steps=0, tokens_in=0, tokens_cached=0, tokens_out=0, cost_reported=0.0)
    for line in events.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(e, dict) or e.get("type") != "step_finish":
            continue
        part = as_dict(e.get("part"))
        tok = as_dict(part.get("tokens"))
        t["steps"] += 1
        t["tokens_in"] += as_number(tok.get("input"))
        t["tokens_cached"] += as_number(as_dict(tok.get("cache")).get("read"))
        t["tokens_out"] += as_number(tok.get("output")) + as_number(tok.get("reasoning"))
        t["cost_reported"] += as_number(part.get("cost"))
    t["cost_reported"] = round(t["cost_reported"], 4)
    return t


def run(task, model):
    src = LAB / "tasks" / task
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    out = LAB / "runs" / f"{stamp}-{task}-{model.replace('/', '_')}"
    shutil.copytree(src / "start", out / "work")
    env = {
        **os.environ,
        "WORK": str(out / "work"),
        "TASK": str(src),
        "RUN_UID": str(os.getuid()),
        "RUN_GID": str(os.getgid()),
    }

    began = time.time()
    agent = compose(
        ["--entrypoint", "timeout", "agent", LIMIT, "opencode", "run", "--standalone", "--auto",
         "--format", "json", "--model", model, (src / "prompt.md").read_text()],
        env,
        out / "events.jsonl",
    )  # fmt: skip
    seconds = round(time.time() - began)

    # Tests and diff run in a container too: the agent's output is untrusted.
    tests = compose(
        ["--entrypoint", "timeout", "checker", "120", "python3", "-I", "-B", "-m", "pytest", "-q",
         "-p", "no:cacheprovider", "-o", "pythonpath=/work", "/task/tests"],
        env,
        out / "tests.log",
    )  # fmt: skip
    compose(
        ["--entrypoint", "diff", "checker", "-ruN", "/task/start", "/work"],
        env,
        out / "changes.diff",
    )

    row = dict(
        run=out.name,
        task=task,
        model=model,
        agent_exit=agent,
        tests_passed=tests == 0,
        seconds=seconds,
        **usage(out / "events.jsonl"),
    )
    table = LAB / "results.csv"
    new = not table.exists()
    with open(table, "a", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)
    print(row)


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    for _ in range(int(sys.argv[3]) if len(sys.argv) == 4 else 1):
        run(sys.argv[1], sys.argv[2])
