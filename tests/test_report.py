import json

import pytest

import report

EVIL = "<script>alert(1)</script><img src=x onerror=alert(1)>\x1b[2J\u202e\ud800"


def page(tmp_path, events=(), proxy=None, **files):
    def lines(items):
        return "\n".join(x if isinstance(x, str) else json.dumps(x) for x in items)

    run = tmp_path / "run"
    run.mkdir()
    (run / "events.jsonl").write_text(lines(events))
    if proxy is not None:
        (run / "proxy.log").write_text(lines(proxy))
    for name, content in files.items():
        (run / name.replace("_", ".")).write_text(content, errors="replace")
    return report.write(run).read_text(encoding="utf-8")


def request(ts, method="POST", uri="/anthropic/v1/messages", status=200):
    return {"ts": ts, "duration": 1, "status": status, "request": {"method": method, "uri": uri}}


def tool(command, output, start=1000, executed=False):
    state = {"input": {"command": command}, "output": output, "time": {"start": start}}
    state["metadata"] = {"providerCall": {"executed": executed}}
    return {"type": "tool_use", "timestamp": start, "part": {"tool": "shell", "state": state}}


def test_untrusted_text_cannot_become_markup(tmp_path):
    events = [
        {"type": "text", "part": {"text": EVIL}},
        {"type": "reasoning", "part": {"text": EVIL}},
        {"type": EVIL, EVIL: EVIL},
        {"type": "tool_use", "part": {"tool": EVIL, "state": {"input": EVIL, "error": EVIL}}},
        tool(EVIL, EVIL),
        EVIL.replace("\ud800", ""),
    ]
    proxy = [request(1, EVIL, EVIL, EVIL)]
    html = page(
        tmp_path, events, proxy, prompt_md=EVIL, changes_diff="+" + EVIL, tests_log="-" + EVIL
    )
    assert "&lt;script&gt;" in html
    assert "<script" not in html and "<img" not in html
    assert not any(c in html for c in "\x1b\u202e\ud800")
    assert "default-src 'none'" in html


def test_timeline_shows_who_did_what_in_order(tmp_path):
    events = [
        tool("pytest", "1 failed", start=3000),
        {"type": "text", "timestamp": 9000, "part": {"text": "All done"}},
    ]
    html = page(tmp_path, events, [request(ts=3)])
    order = [html.index(x) for x in ("forwards POST", "pytest", "1 failed", "All done")]
    assert order == sorted(order)
    assert "executed by opencode" in html


def test_tools_run_by_the_provider_stand_out(tmp_path):
    html = page(tmp_path, [tool("search", "x", executed=True)])
    assert "executed by LLM provider" in html
    assert 'class="entry alert"' in html


def test_proxy_check_counts_refused_requests(tmp_path):
    proxy = ["starting", {"msg": "no request"}, request(2), request(3, "GET", "/", 403)]
    html = page(tmp_path, [{"type": "step_finish"}], proxy)
    assert "2 requests, 1 refused; opencode reports 1 steps." in html
    assert "refuses GET /: status 403" in html


def test_missing_files(tmp_path):
    html = page(tmp_path)
    assert "Not recorded for this run." in html
    assert "No events." in html


@pytest.mark.parametrize("part", [None, 7, [], {"state": 3}, {"tokens": [1], "cost": "x"}])
@pytest.mark.parametrize("kind", ["tool_use", "text", "reasoning", "step_finish", None, 5])
def test_malformed_events_do_not_break_the_page(tmp_path, kind, part):
    page(tmp_path, [{"type": kind, "timestamp": "late", "part": part}], [{"request": part}])


def test_long_text_is_cut(tmp_path):
    html = page(tmp_path, [tool("x", "y" * (report.MAX_CHARS + 5))])
    assert "[5 more characters not shown]" in html


def stream(*events):
    return "".join(f"event: x\ndata: {json.dumps(e)}\n\n" for e in events)


ANSWER = stream(
    {"type": "message_start", "message": {"usage": {"input_tokens": 3, "output_tokens": 1}}},
    {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "I will "}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "test"}},
    {
        "type": "content_block_start",
        "index": 1,
        "content_block": {"type": "tool_use", "name": "sh"},
    },
    {"type": "content_block_delta", "index": 1, "delta": {"partial_json": '{"command":'}},
    {"type": "content_block_delta", "index": 1, "delta": {"partial_json": '"ls"}'}},
    {"type": "message_delta", "delta": {}, "usage": {"output_tokens": 20}},
)


def full(ts, messages, answer=ANSWER):
    body = {"model": "m", "system": "BE NICE", "tools": [{"name": "sh"}], "messages": messages}
    return {**request(ts), "request_body": json.dumps(body), "response_body": answer}


def test_streamed_answer_is_put_together():
    content, usage = report.parse_answer(ANSWER)
    assert content == [
        {"type": "text", "text": "I will test"},
        {"type": "tool_use", "name": "sh", "text": '{"command":"ls"}'},
    ]
    assert usage == {"input_tokens": 3, "output_tokens": 20}


def test_requests_show_only_what_is_new(tmp_path):
    first = {"role": "user", "content": [{"text": "FIX IT", "cache_control": {"type": "x"}}]}
    again = {"role": "user", "content": [{"text": "FIX IT"}]}
    html = page(tmp_path, [], [full(2, [first]), full(5, [again, {"role": "user", "x": "NEXT"}])])
    assert html.count("FIX IT") == html.count("BE NICE") == html.count("NEXT") == 1
    assert "Messages: 1 new, 0 sent before" in html
    assert "Messages: 1 new, 1 sent before" in html
    assert "Instructions: same as before" in html
    assert "6 input tokens" in html and "40 output tokens" in html


def test_content_of_requests_cannot_become_markup(tmp_path):
    evil = EVIL.replace("\ud800", "")
    answer = ANSWER.replace("I will ", "<script>x</script>")
    proxy = [
        full(1, [{"role": evil, "content": evil}], answer),
        {**request(2), "request_body": evil, "response_body": evil},
        {**request(3), "request_body": json.dumps({"tools": [{"name": evil}], evil: evil})},
    ]
    html = page(tmp_path, [], proxy)
    assert "<script" not in html and "<img" not in html


@pytest.mark.parametrize("body", [None, 7, "", "[1]", "{}", '{"messages": 3, "tools": 4}', [1]])
def test_strange_content_does_not_hide_the_run(tmp_path, body):
    strange = {**request(2), "request_body": body, "response_body": body}
    html = page(tmp_path, [{"type": "text", "part": {"text": "HERE"}}], [strange])
    assert "HERE" in html
    assert "1 requests, 0 refused" in html


def test_unreadable_proxy_lines_are_reported(tmp_path):
    assert "1 lines of the log are unreadable" in page(tmp_path, [], ['{"request": ', request(2)])
