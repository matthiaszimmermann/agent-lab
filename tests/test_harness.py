import csv
import json

import pytest

import harness

ZERO = dict(steps=0, tokens_in=0, tokens_cached=0, tokens_out=0, cost_reported=0.0)
STEP = {
    "type": "step_finish",
    "part": {
        "tokens": {"input": 100, "output": 20, "reasoning": 5, "cache": {"read": 40, "write": 7}},
        "cost": 0.0123,
    },
}


def usage(tmp_path, *lines):
    path = tmp_path / "events.jsonl"
    path.write_text("\n".join(x if isinstance(x, str) else json.dumps(x) for x in lines))
    return harness.usage(path)


def test_usage_adds_up_steps(tmp_path):
    assert usage(tmp_path, {"type": "text", "part": {}}, STEP, STEP) == dict(
        steps=2, tokens_in=200, tokens_cached=80, tokens_out=50, cost_reported=0.0246
    )


def test_usage_of_empty_output(tmp_path):
    assert usage(tmp_path) == ZERO


@pytest.mark.parametrize("line", ["not json", '{"type": "step_fin', "[1, 2]", "null", "7", ""])
def test_usage_skips_lines_that_are_not_events(tmp_path, line):
    assert usage(tmp_path, line, STEP)["steps"] == 1
    assert usage(tmp_path, line) == ZERO


@pytest.mark.parametrize(
    "event",
    [
        {},
        {"part": None},
        {"part": "text"},
        {"part": {}},
        {"part": {"tokens": None, "cost": None}},
        {"part": {"tokens": [1]}},
        {"part": {"tokens": {"input": None, "output": "9", "reasoning": True, "cache": 3}}},
        {"part": {"tokens": {"input": float("nan")}, "cost": float("inf")}},
    ],
)
def test_usage_counts_malformed_steps_as_zero_tokens(tmp_path, event):
    assert usage(tmp_path, {"type": "step_finish", **event}) == {**ZERO, "steps": 1}


@pytest.fixture
def lab(tmp_path, monkeypatch):
    task = tmp_path / "tasks" / "demo"
    (task / "start").mkdir(parents=True)
    (task / "start" / "README.md").write_text("start\n")
    (task / "prompt.md").write_text("Do it.")
    monkeypatch.setattr(harness, "LAB", tmp_path)
    return tmp_path


def fake_compose(calls, agent_exit=0, tests_exit=0):
    def compose(args, env, out):
        calls.append((args, env))
        out.write_text(json.dumps(STEP) if out.name == "events.jsonl" else "")
        return {"events.jsonl": agent_exit, "tests.log": tests_exit}.get(out.name, 1)

    return compose


def rows(lab):
    with open(lab / "results.csv", newline="") as f:
        return list(csv.DictReader(f))


def test_run_writes_one_row_and_leaves_human_columns_empty(lab, monkeypatch):
    calls = []
    monkeypatch.setattr(harness, "compose", fake_compose(calls))
    harness.run("demo", "provider/org/model")

    (row,) = rows(lab)
    assert list(row) == harness.FIELDS
    assert row["model"] == "provider/org/model"
    assert (row["agent_exit"], row["tests_passed"], row["tokens_in"]) == ("0", "True", "100")
    assert row["review_minutes"] == row["accepted"] == row["failure_note"] == ""

    work = lab / "runs" / row["run"] / "work"
    assert (work / "README.md").read_text() == "start\n"
    assert all(env["WORK"] == str(work) for _, env in calls)
    assert [next(a for a in args if a in ("agent", "checker")) for args, _ in calls] == [
        "agent",
        "checker",
        "checker",
    ]
    assert calls[0][0][-1] == "Do it."


def test_run_appends_and_records_failures(lab, monkeypatch):
    monkeypatch.setattr(harness, "compose", fake_compose([]))
    harness.run("demo", "a/one")
    monkeypatch.setattr(harness, "compose", fake_compose([], agent_exit=124, tests_exit=1))
    harness.run("demo", "a/two")

    first, second = rows(lab)
    assert first["tests_passed"] == "True"
    assert (second["agent_exit"], second["tests_passed"]) == ("124", "False")
