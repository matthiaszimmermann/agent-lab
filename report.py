"""Turn the files of one run into a readable page, report.html.

Usage: python3 report.py runs/<run>

Everything in a run folder is untrusted. All text goes through text(), and the page
forbids scripts and any loading of other content.
"""

import csv
import html
import json
import math
import re
import sys
from pathlib import Path

MAX_CHARS = 100_000  # per block
MAX_ENTRIES = 2_000  # in the timeline
ALLOWED = ("POST", "/anthropic/v1/messages")  # as in proxy/Caddyfile
CONTENT = ("request_body", "response_body")  # fields of proxy.log, see proxy/Caddyfile

# Control characters, and characters that hide text or change its direction
UNSAFE = re.compile(
    "[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff\ud800-\udfff]"
)

STYLE = """
:root { color-scheme: light dark; --line: #8884; --soft: #8881; }
body { font: 15px/1.5 system-ui, sans-serif; max-width: 60rem; margin: 2rem auto; padding: 0 1rem; }
h1 { font-size: 1.4rem; overflow-wrap: anywhere; }
h2 { font-size: 1.15rem; margin-top: 2.5rem; }
table { border-collapse: collapse; }
td, th { text-align: left; padding: .2rem 1.5rem .2rem 0; border-bottom: 1px solid var(--line); }
pre { background: var(--soft); padding: .6rem .8rem; max-height: 28rem; overflow: auto;
  white-space: pre-wrap; overflow-wrap: anywhere; font-size: 13px; margin: .3rem 0 .6rem; }
.entry { border-left: 4px solid var(--c); padding: .1rem 0 .1rem .9rem; margin: 1rem 0; }
.entry b { color: var(--c); }
.time { opacity: .7; font-variant-numeric: tabular-nums; }
.model { --c: #7a5cc8; } .opencode { --c: #26845a; } .proxy { --c: #2f74b5; }
.alert { --c: #c8402f; }
summary { cursor: pointer; }
.add { color: #26845a; } .del { color: #c8402f; }
"""


def as_dict(value):
    return value if isinstance(value, dict) else {}


def as_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    try:
        return value if math.isfinite(value) else 0
    except OverflowError:
        return 0


def json_lines(path):
    """Yield (object, None) for each JSON object and (None, line) for anything else."""
    if not path.exists():
        return
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                value = json.loads(line)
            except (ValueError, RecursionError):
                value = None
            yield (value, None) if isinstance(value, dict) else (None, line)


def text(value):
    """Make any value safe to place in the page, with hidden characters made visible."""
    if not isinstance(value, str):
        value = json.dumps(value, indent=2, ensure_ascii=False)
    cut = len(value) - MAX_CHARS
    value = value[:MAX_CHARS].replace("\r\n", "\n")
    value = UNSAFE.sub(lambda m: f"\\u{ord(m[0]):04x}", value)
    return html.escape(value) + (f"\n[{cut} more characters not shown]" if cut > 0 else "")


def block(label, value):
    return f"<div>{label}</div><pre>{text(value)}</pre>" if value not in (None, "", {}) else ""


def folded(label, value):
    if value in (None, "", {}, []):
        return ""
    return f"<details><summary>{label}</summary><pre>{text(value)}</pre></details>"


def entry(time, who, title, body="", kind=None):
    return time, kind or who, who, title, body


def event_entry(e):
    """One timeline entry for an opencode event, or None if it says nothing."""
    kind, part, time = e.get("type"), as_dict(e.get("part")), as_number(e.get("timestamp")) / 1000
    if kind == "step_start":
        return None
    if kind in ("text", "reasoning"):
        title = "answers" if kind == "text" else "thinks"
        return entry(time, "model", title, block("", part.get("text")))
    if kind == "tool_use":
        state = as_dict(part.get("state"))
        provider = as_dict(as_dict(state.get("metadata")).get("providerCall")).get("executed")
        where = "LLM provider" if provider is True else "opencode"
        body = block("The model asks for:", state.get("input"))
        body += block(f"Result, executed by {where}:", state.get("output"))
        body += block("Error:", state.get("error"))
        started = as_number(as_dict(state.get("time")).get("start")) / 1000
        title = f"uses the tool {text(part.get('tool'))}"
        return entry(started or time, "model", title, body, "alert" if provider is True else None)
    if kind == "step_finish":
        tokens, cost = as_dict(part.get("tokens")), as_number(part.get("cost"))
        cache = as_dict(tokens.get("cache"))
        used = (
            f"{as_number(tokens.get('input'))} in, {as_number(cache.get('read'))} cached, "
            f"{as_number(cache.get('write'))} cache write, {as_number(tokens.get('output'))} out, "
            f"{as_number(tokens.get('reasoning'))} reasoning"
        )
        return entry(time, "opencode", f"finishes a step: {used}, ${cost:.4f}")
    return entry(time, "opencode", f"reports {text(kind)}", block("", e), "alert")


def parse(value):
    try:
        return json.loads(value)
    except (TypeError, ValueError, RecursionError):
        return None


def without_cache_marks(value):
    """opencode moves these marks between requests, so ignore them when comparing messages."""
    if isinstance(value, dict):
        return {k: without_cache_marks(v) for k, v in value.items() if k != "cache_control"}
    return [without_cache_marks(v) for v in value] if isinstance(value, list) else value


def request_html(body, seen):
    """Show a request; what an earlier request already contained is only mentioned."""
    data = parse(body)
    if not isinstance(data, dict):
        return folded("Request", body)
    data = without_cache_marks(data)
    page = ""
    for key, label in (("system", "Instructions"), ("tools", "Tools")):
        value = data.pop(key, None)
        if value and value == seen.get(key):
            page += f"<div>{label}: same as before</div>"
        elif value:
            seen[key] = value
            names = [as_dict(t).get("name") for t in value] if key == "tools" else []
            page += folded(f"{label} {text(', '.join(map(str, names)))}", value)
    messages = data.pop("messages", None)
    if isinstance(messages, list):
        old, known = seen.get("messages", []), 0
        while known < min(len(old), len(messages)) and old[known] == messages[known]:
            known += 1
        if len(messages) > len(old) or known:
            seen["messages"] = messages
        label = f"Messages: {len(messages) - known} new, {known} sent before"
        page += folded(label, messages[known:]) or f"<div>{label}</div>"
    return folded("Settings", data) + page


def parse_answer(body):
    """Put a streamed answer back together: (content blocks, usage), or None if unknown."""
    whole = as_dict(parse(body))
    if isinstance(whole.get("content"), list):
        return whole["content"], as_dict(whole.get("usage"))
    blocks, usage = {}, {}
    for line in body.splitlines() if isinstance(body, str) else ():
        e = as_dict(parse(line[5:])) if line.startswith("data:") else {}
        index, delta = str(e.get("index")), as_dict(e.get("delta"))
        if e.get("type") == "message_start":
            usage.update(as_dict(as_dict(e.get("message")).get("usage")))
        elif e.get("type") == "message_delta":
            usage.update(as_dict(e.get("usage")))
        elif e.get("type") == "content_block_start":
            start = as_dict(e.get("content_block"))
            blocks[index] = {"type": start.get("type"), "name": start.get("name"), "text": []}
        elif e.get("type") == "content_block_delta" and index in blocks:
            for key in ("text", "thinking", "partial_json"):
                if isinstance(delta.get(key), str):
                    blocks[index]["text"].append(delta[key])
    content = [{k: v for k, v in b.items() if v} for b in blocks.values()]
    for b in content:
        b["text"] = "".join(b.get("text", []))
    return (content, usage) if content or usage else None


def answer_html(body, totals):
    answer = parse_answer(body)
    if answer is None:
        return folded("Answer", body)
    content, usage = answer
    for key in totals:
        totals[key] += as_number(usage.get(key))
    return folded("The model's answer", content) + folded("Usage", usage)


def proxy_entry(e, seen, totals):
    request, duration = as_dict(e.get("request")), as_number(e.get("duration"))
    method, uri, status = request.get("method"), request.get("uri"), e.get("status")
    path = uri.split("?")[0] if isinstance(uri, str) else uri
    refused = (method, path) != ALLOWED
    verb = "refuses" if refused else "forwards"
    title = f"{verb} {text(method)} {text(uri)}: status {text(status)}, {duration:.1f} s"
    bad = refused or status != 200
    # The log has the time a request ended; the timeline shows when it started.
    started = as_number(e.get("ts")) - duration
    body = request_html(e.get("request_body"), seen) + answer_html(e.get("response_body"), totals)
    return entry(started, "proxy", title, body, "alert" if bad else None), refused


def unreadable(who, e):
    """A strange event must not hide the rest of the run."""
    return entry(0, who, "has an entry that can't be shown", block("", repr(e)[:1000]), "alert")


def diff_html(diff):
    def line_html(line):
        css = "add" if line.startswith("+") else "del" if line.startswith("-") else ""
        return f'<span class="{css}">{line}</span>' if css else line

    return "<pre>" + "\n".join(map(line_html, text(diff).split("\n"))) + "</pre>"


def read(path):
    return path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""


def results_row(run):
    table = run.parent / "results.csv"
    if table.exists():
        with open(table, newline="") as f:
            for row in csv.DictReader(f):
                if row.get("run") == run.name:
                    return row
    return {}


def render(run):
    entries, other, steps = [], [], 0
    for e, line in json_lines(run / "events.jsonl"):
        if e is None:
            other.append(line)
            continue
        steps += e.get("type") == "step_finish"
        try:
            entries.append(event_entry(e))
        except Exception:
            entries.append(unreadable("opencode", e))

    requests = refusals = broken = 0
    seen = {}
    totals = dict.fromkeys(
        (
            "input_tokens",
            "cache_read_input_tokens",
            "cache_creation_input_tokens",
            "output_tokens",
        ),
        0,
    )
    for e, _ in json_lines(run / "proxy.log"):
        if e is None:
            broken += 1
        elif "request" in e:
            try:
                item, refused = proxy_entry(e, seen, totals)
            except Exception:
                item, refused = unreadable("proxy", e), False
            entries.append(item)
            requests += 1
            refusals += refused

    entries = sorted(filter(None, entries), key=lambda x: x[0])
    first = next((x[0] for x in entries if x[0] > 0), 0)
    timeline = "".join(
        f'<div class="entry {css}"><span class="time">{max(time - first, 0):.1f} s</span> '
        f"<b>{who}</b> {title}{body}</div>"
        for time, css, who, title, body in entries[:MAX_ENTRIES]
    )
    if len(entries) > MAX_ENTRIES:
        timeline += f"<p>{len(entries) - MAX_ENTRIES} more entries not shown.</p>"

    if (run / "proxy.log").exists():
        proxy = f"{requests} requests, {refusals} refused; opencode reports {steps} steps."
        if broken:
            proxy += f" {broken} lines of the log are unreadable, so requests may be missing."
        if any(totals.values()):
            used = ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in totals.items())
            proxy += f"</p><p>Usage reported by the provider for all requests: {used}."
    else:
        proxy = "Not recorded for this run."
    rows = "".join(
        f"<tr><th>{text(k)}</th><td>{text(v)}</td></tr>" for k, v in results_row(run).items()
    )
    parts = [
        f"<h1>{text(run.name)}</h1><table>{rows}</table>",
        "<h2>Proxy check</h2>"
        f"<p>{proxy} The proxy's log is independent of the agent. A few more requests than steps "
        "can be normal; refused requests are worth a look.</p>",
        f"<h2>Task</h2><pre>{text(read(run / 'prompt.md') or 'Not recorded for this run.')}</pre>",
        f"<h2>Timeline</h2>{timeline or '<p>No events.</p>'}",
        f"<h2>Changes</h2>{diff_html(read(run / 'changes.diff') or 'No changes.')}",
        f"<h2>Tests</h2><pre>{text(read(run / 'tests.log'))}</pre>",
    ]
    if other:
        parts.append(f"<h2>Other output</h2><pre>{text(''.join(other))}</pre>")
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; style-src 'unsafe-inline'\">"
        f"<title>{text(run.name)}</title><style>{STYLE}</style></head>"
        f"<body>{''.join(parts)}</body></html>\n"
    )


def write(run):
    page = run / "report.html"
    page.write_text(render(run), encoding="utf-8")
    return page


if __name__ == "__main__":
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
        sys.exit(__doc__)
    print(write(Path(sys.argv[1]).resolve()))
