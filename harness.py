"""Run one task with one model in the sandbox, check it, append a row to runs/results.csv.

Usage: python3 harness.py <task> <provider/model> [repeats] [--log-level basic|detailed]
"""

import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import report
from report import as_dict, as_number, json_lines

LAB = Path(__file__).resolve().parent
LIMIT = "900"  # seconds per agent run
FIELDS = [
    "run", "task", "model", "agent_exit", "tests_passed", "seconds", "steps",
    "tokens_in", "tokens_cached", "tokens_cache_write", "tokens_out", "cost_reported",
]  # fmt: skip


def compose(args, env, out):
    cmd = ["docker", "compose", "run", "--rm", "-T", *args]
    with open(out, "w") as f:
        return subprocess.run(
            cmd, cwd=LAB, env=env, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL
        ).returncode


def save_proxy_log(since, env, out, log_level):
    """Save what the proxy logged since then: a record the agent cannot change.

    The proxy always logs the content of requests and answers. "basic" leaves it out here.
    """
    cmd = ["docker", "compose", "logs", "--no-color", "--no-log-prefix", "--since", since, "proxy"]
    with open(out, "w") as f:
        subprocess.run(
            cmd, cwd=LAB, env=env, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL
        )
    if log_level == "basic":
        remove_content(out)


def remove_content(path):
    lines = []
    for e, _ in json_lines(path):
        if e is None:
            lines.append("[unreadable line removed]")
        else:
            lines.append(json.dumps({k: v for k, v in e.items() if k not in report.CONTENT}))
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")


def usage(events):
    """Add up steps, tokens and cost. The events are untrusted, so skip anything malformed."""
    t = dict(
        steps=0,
        tokens_in=0,
        tokens_cached=0,
        tokens_cache_write=0,
        tokens_out=0,
        cost_reported=0.0,
    )
    for e, _ in json_lines(events):
        if e is None or e.get("type") != "step_finish":
            continue
        part = as_dict(e.get("part"))
        tok = as_dict(part.get("tokens"))
        t["steps"] += 1
        t["tokens_in"] += as_number(tok.get("input"))
        cache = as_dict(tok.get("cache"))
        t["tokens_cached"] += as_number(cache.get("read"))
        t["tokens_cache_write"] += as_number(cache.get("write"))
        t["tokens_out"] += as_number(tok.get("output")) + as_number(tok.get("reasoning"))
        t["cost_reported"] += as_number(part.get("cost"))
    t["cost_reported"] = round(t["cost_reported"], 4)
    return t


def run(task, model, log_level="detailed"):
    src = LAB / "tasks" / task
    leftovers = sorted(str(p) for p in (src / "project").rglob("__pycache__"))
    if leftovers:
        sys.exit("Delete these first, or the agent would get them too:\n" + "\n".join(leftovers))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    out = LAB / "runs" / f"{stamp}-{task}-{model.replace('/', '_')}"
    shutil.copytree(src / "project", out / "work")
    env = {
        **os.environ,
        "WORK": str(out / "work"),
        "TASK": str(src),
        "RUN_UID": str(os.getuid()),
        "RUN_GID": str(os.getgid()),
    }

    shutil.copy(src / "prompt.md", out / "prompt.md")
    since = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    began = time.time()
    agent = compose(
        ["--entrypoint", "timeout", "agent", LIMIT, "opencode", "run", "--standalone", "--auto",
         "--thinking", "--format", "json", "--model", model, (src / "prompt.md").read_text()],
        env,
        out / "events.jsonl",
    )  # fmt: skip
    seconds = round(time.time() - began)
    save_proxy_log(since, env, out / "proxy.log", log_level)

    # Tests and diff run in a container too: the agent's output is untrusted.
    # Original tests (/task/project/tests) against the agent's code (/work/src).
    tests = compose(
        ["--entrypoint", "timeout", "checker", "120", "python3", "-I", "-B", "-m", "pytest", "-q",
         "-p", "no:cacheprovider", "-o", "pythonpath=/work/src", "/task/project/tests"],
        env,
        out / "tests.log",
    )  # fmt: skip
    compose(
        ["--entrypoint", "diff", "checker", "-ruN", "/task/project", "/work"],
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
    table = LAB / "runs" / "results.csv"
    new = not table.exists()
    with open(table, "a", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)
    print(row)
    # The run is already recorded, so a broken report must not stop the next one.
    try:
        print("Report:", report.write(out))
    except Exception as e:
        print("No report:", repr(e))


def arguments(argv=None):
    p = argparse.ArgumentParser(description="Run one task with one model in the sandbox.")
    p.add_argument("task", help="name of a folder in tasks/")
    p.add_argument("model", help="provider/model, such as anthropic/claude-sonnet-5-6")
    p.add_argument("repeats", nargs="?", type=int, default=1, help="number of runs (default: 1)")
    p.add_argument(
        "--log-level",
        choices=["basic", "detailed"],
        default="detailed",
        help="detailed (default): proxy.log has the full requests and answers; "
        "basic: only time, address, status and size",
    )
    return p.parse_args(argv)


if __name__ == "__main__":
    args = arguments()
    for _ in range(args.repeats):
        run(args.task, args.model, args.log_level)
