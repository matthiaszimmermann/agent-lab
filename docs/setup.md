# Setup for the first experiments

**Status:** the proxy rules, the opencode config and the harness logic were tested separately, using a fake model provider and a stand-in for Docker. The full setup has not run yet; step 5 does that.

## Contents

- [Overview](#overview)
- [The two models](#the-two-models)
- [The harness: why a simple script first](#the-harness-why-a-simple-script-first)
- [Set it up](#set-it-up)
  - [1. Create a separate folder](#1-create-a-separate-folder)
  - [2. Create limited keys](#2-create-limited-keys)
  - [3. Add the configuration](#3-add-the-configuration)
  - [4. Add the evaluation script and a first task](#4-add-the-evaluation-script-and-a-first-task)
  - [5. Start it and test the sandbox](#5-start-it-and-test-the-sandbox)
- [First experiments](#first-experiments)
- [What this protects, and what it doesn't](#what-this-protects-and-what-it-doesnt)
- [Next stages](#next-stages)
- [Sources](#sources)

## Overview

```text
 your computer
 ┌─────────────────────────────────────────────────────────────┐
 │ harness.py: starts runs, writes results.csv                 │
 │                                                             │
 │  agent container             proxy container                │
 │  opencode + one task  ────►  adds the real API key,  ────────► Anthropic
 │  no internet, no keys        allows 2 addresses only ────────► Infomaniak
 │                                                             │
 │  checker container                                          │
 │  hidden tests, no network                                   │
 └─────────────────────────────────────────────────────────────┘
```

| Part | Choice | Why |
|---|---|---|
| Agent harness | opencode 2.6.7, fixed version | Same version for every run, so results are comparable |
| Sandbox | Docker containers, internal network | Quick to start; moves to a cloud VM unchanged |
| Keys | Only in the proxy | The agent never sees them |
| Evaluation harness | Small Python script | Enough for the first tasks; see [why](#the-harness-why-a-simple-script-first) |

## The two models

| | A: closed | B: open weights, Swiss-hosted |
|---|---|---|
| **Model** | Claude Sonnet 5.6 | GLM-5.3-Flash on Infomaniak |
| **Name in opencode** | `anthropic/claude-sonnet-5-6` | `infomaniak/zai-org/GLM-5.3-Flash` |
| **Price per 1M tokens (in / out)** | $2 / $10 | Check in the Infomaniak Manager |
| **Why** | Strong mid-priced model from a provider you already use | Infomaniak's own pick "for code and agents" |
| **Fallback** | An OpenAI model, with one more proxy rule | `infomaniak/moonshotai/Kimi-K2.6`, about CHF 0.60 / 3.00 |

- GLM-5.3-Flash and Kimi K2.6 are both marked **beta** at Infomaniak, so they may change or disappear. Note the date of each run.
- Infomaniak states that it processes requests in Switzerland and neither stores them nor trains on them. That comes from its product page, not from a contract.
- A Claude subscription doesn't cover this setup. It needs a separate API key.

## The harness: why a simple script first

"Harness" means two different things, and this setup has one of each:

- **Agent harness:** turns a model into an agent. It provides the instructions, tools, memory, permissions and the loop that keeps the agent working. Here that is **opencode**.
- **Evaluation harness:** gives agents tasks, checks the results and records them. Here that is **`harness.py`**.

The agent harness affects the results too. In [one study](https://icml.cc/virtual/2026/82739) of three agent harnesses, including opencode, pass rates for the same model differed by up to 8 percentage points, but the tokens used per solved task differed by up to 40 times. Results from this lab therefore describe "opencode with this model", not the model alone.

### Why a script is enough for now

- **The scale is small:** three tasks, two models and three repeats are 18 runs.
- **It makes you decide what counts as success** and read the failures yourself. That is the part worth learning first, and a framework won't do it for you.
- **It's easy to check:** about 80 lines, with no extra packages.
- **Little is lost later:** the prompts and tests can be reused in a framework.

**What it doesn't do:** run tasks in parallel, resume after a crash, show transcripts, calculate statistics or grade answers that tests can't check.

### When to move on

Move as soon as **one** of these is true, instead of extending the script:

- you want to compare a second agent harness
- you have more than about 10 tasks
- you start the spec checker, whose findings need grading rather than a simple pass or fail

### Where to go next

**Evaluation harnesses** (replace `harness.py`):

| Option | Good for | Runs opencode? | Verdict |
|---|---|---|---|
| **[Inspect](https://inspect.aisi.org.uk/)** (UK AI Security Institute, MIT) | Custom evaluations in Python, with grading and transcripts | Yes, through [inspect_swe](https://meridianlabs-ai.github.io/inspect_swe/opencode.html) | **First choice** |
| **[Harbor](https://github.com/harbor-framework/harbor)** (makers of Terminal-Bench, Apache 2.0) | Coding tasks in containers and public benchmarks, with many ready-made agents | Yes, including version 2 | Better if you want to run or publish benchmark-style tasks |
| **[promptfoo](https://github.com/promptfoo/promptfoo)** (MIT) | Comparing prompts, and testing for prompt injection | Not checked | Later, for attacking your own agent |

Inspect comes first because it fits both the spec checker and this lab's security approach: its default container has no network, and the model keys stay outside the sandbox. That could replace the proxy.

**Check before moving:**
- whether `inspect_swe` works with the opencode version used here; its documentation only gives a minimum of 1.14.42
- that the sandbox checks from step 5 still pass

**Agent harnesses** (compare with opencode):

| Option | Why compare it |
|---|---|
| **Claude Code**, **Codex CLI** | The model makers' own tools, so a strong reference |
| **[mini-swe-agent](https://github.com/SWE-agent/mini-swe-agent)** | Deliberately tiny; shows how much a full harness really adds |
| **[OpenHands](https://github.com/OpenHands/OpenHands)** | A large open-source alternative |

Inspect supports the first three, and Harbor supports all four. A good first comparison is opencode against mini-swe-agent, with the same model and the same tasks.

## Set it up

### 1. Create a separate folder

Use this checkout as the lab repository. It contains the dev-container setup and the sandbox files below. You need Docker (OrbStack is fine) and Python 3 on the host. Do not create or run the sandbox from the dev container.

```text
agent-lab/
├── compose.yaml
├── proxy/Caddyfile
├── agent/Dockerfile
├── agent/opencode.jsonc
├── checker/Dockerfile
├── harness.py
└── tasks/hello/
    ├── prompt.md        what the agent is told
    ├── start/           files the agent starts with
    └── tests/           hidden from the agent
```

Do not put API keys in this repository. Store them outside the checkout and ignore `runs/` in version control.

### 2. Create limited keys

- **Anthropic:** a new workspace and key just for this lab. Buy a small amount of credit, set a spending limit and leave automatic top-up off. Turn off web search and other server-side web tools for the organisation if nothing else needs them.
- **Infomaniak:** an AI Services product and an API token limited to `ai-tools`. A credit card is required, so **set the spending limit first**. The first month includes 1M free credits. The product ID is shown on the AI Tools page in the Manager.

`~/.config/agent-lab/secrets.env` on the host:

```ini
ANTHROPIC_API_KEY=...
INFOMANIAK_API_TOKEN=...
INFOMANIAK_PRODUCT_ID=...
```

### 3. Add the configuration

**Current state:** the files in the repo contain only the Anthropic parts. The Infomaniak parts below are added when the open-weights model is set up; then repeat all checks from step 5. Until then, skip the Infomaniak keys in step 2 and the Infomaniak run in step 5.

`compose.yaml`:

```yaml
services:
  proxy:
    image: caddy:2.9.1-alpine
    env_file: ${HOME}/.config/agent-lab/secrets.env
    volumes:
      - ./proxy/Caddyfile:/etc/caddy/Caddyfile:ro
    networks: [inside, outside]

  agent:
    build: ./agent
    image: agent-lab-agent
    profiles: [run]
    networks: [inside]          # no route to the internet, only to the proxy
    user: "${RUN_UID:-1000}:${RUN_GID:-1000}"
    read_only: true
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    pids_limit: 512
    mem_limit: 4g
    cpus: 2
    tmpfs: ["/tmp:mode=1777"]
    environment:
      HOME: /tmp/home
      ANTHROPIC_API_KEY: placeholder        # the proxy adds the real keys
      INFOMANIAK_API_TOKEN: placeholder
    volumes:
      - ./agent/opencode.jsonc:/etc/opencode/opencode.jsonc:ro
      - ${WORK:-./empty}:/work
    working_dir: /work

  checker:
    build: ./checker
    image: agent-lab-checker
    profiles: [run]
    network_mode: none
    user: "${RUN_UID:-1000}:${RUN_GID:-1000}"
    read_only: true
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    pids_limit: 256
    mem_limit: 2g
    tmpfs: ["/tmp:mode=1777"]
    environment:
      PYTHONDONTWRITEBYTECODE: "1"
    volumes:
      - ${WORK:-./empty}:/work:ro
      - ${TASK:-./empty}:/task:ro
    working_dir: /task

networks:
  inside:
    internal: true
  outside:
```

`proxy/Caddyfile` (the proxy rules):

```text
{
	admin off
	auto_https off
}

http://:8080 {
	log

	@anthropic {
		method POST
		path /anthropic/v1/messages
	}
	handle @anthropic {
		uri strip_prefix /anthropic
		reverse_proxy https://api.anthropic.com {
			header_up Host {upstream_hostport}
			header_up -Authorization
			header_up X-Api-Key {env.ANTHROPIC_API_KEY}
		}
	}

	@infomaniak {
		method POST
		path /infomaniak/v1/chat/completions
	}
	handle @infomaniak {
		rewrite * /2/ai/{env.INFOMANIAK_PRODUCT_ID}/openai/v1/chat/completions
		reverse_proxy https://api.infomaniak.com {
			header_up Host {upstream_hostport}
			header_up Authorization "Bearer {env.INFOMANIAK_API_TOKEN}"
		}
	}

	handle {
		respond "blocked by proxy" 403
	}
}
```

`agent/Dockerfile`:

```dockerfile
FROM ghcr.io/anomalyco/opencode:2.6.7
RUN apk add --no-cache bash git ripgrep python3 py3-pytest
```

`checker/Dockerfile`:

```dockerfile
FROM alpine:3.25.1
RUN apk add --no-cache python3 py3-pytest
```

The checker has its own image without opencode. It uses the same Alpine version as the opencode image, so both have the same Python.

Neither container can download packages while it runs. Packages a task needs go into the agent's file, and into the checker's file too if the tests need them.

`agent/opencode.jsonc`:

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "model": "anthropic/claude-sonnet-5-6",
  "update": "disable",
  "websearch": false,

  "providers": {
    // Option A: closed model
    "anthropic": {
      "settings": { "baseURL": "http://proxy:8080/anthropic/v1" }
    },
    // Option B: open-weights model, hosted in Switzerland
    "infomaniak": {
      "name": "Infomaniak",
      "env": ["INFOMANIAK_API_TOKEN"],
      "package": "@opencode/ai/providers/openai-compatible",
      "settings": { "baseURL": "http://proxy:8080/infomaniak/v1" },
      "models": {
        "zai-org/GLM-5.3-Flash": {
          "name": "GLM 5.3 Flash",
          "limit": { "context": 400000, "output": 32000 }
        },
        "moonshotai/Kimi-K2.6": {
          "name": "Kimi K2.6",
          "limit": { "context": 256000, "output": 32000 }
        }
      }
    }
  },

  // Only these two providers, whatever a repo's own config says
  "policies": [
    { "action": "provider.use", "resource": "*", "effect": "deny" },
    { "action": "provider.use", "resource": "anthropic", "effect": "allow" },
    { "action": "provider.use", "resource": "infomaniak", "effect": "allow" }
  ],

  // The sandbox is the protection. These rules only stop pointless attempts.
  "permissions": [
    { "action": "webfetch", "resource": "*", "effect": "deny" }
  ]
}
```

### 4. Add the evaluation script and a first task

For each run, the script copies the start files, lets the agent work for up to 15 minutes, runs the hidden tests in a container without network, saves the changes and adds a row to `results.csv`.

`harness.py`:

```python
"""Run one task with one model in the sandbox, check it, append a row to results.csv.

Usage: python3 harness.py <task> <provider/model> [repeats]
"""
import csv, json, os, shutil, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

LAB = Path(__file__).resolve().parent
LIMIT = "900"  # seconds per agent run
FIELDS = ["run", "task", "model", "agent_exit", "tests_passed", "seconds", "steps",
          "tokens_in", "tokens_cached", "tokens_out", "cost_reported",
          "review_minutes", "accepted", "failure_note"]  # last three: filled in by hand


def compose(args, env, out):
    cmd = ["docker", "compose", "run", "--rm", "-T", *args]
    with open(out, "w") as f:
        return subprocess.run(cmd, cwd=LAB, env=env, stdout=f, stderr=subprocess.STDOUT,
                              stdin=subprocess.DEVNULL).returncode


def usage(events):
    t = dict(steps=0, tokens_in=0, tokens_cached=0, tokens_out=0, cost_reported=0.0)
    for line in events.read_text(errors="replace").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or e.get("type") != "step_finish":
            continue
        tok = e["part"].get("tokens") or {}
        t["steps"] += 1
        t["tokens_in"] += tok.get("input", 0)
        t["tokens_cached"] += (tok.get("cache") or {}).get("read", 0)
        t["tokens_out"] += tok.get("output", 0) + tok.get("reasoning", 0)
        t["cost_reported"] += e["part"].get("cost") or 0
    t["cost_reported"] = round(t["cost_reported"], 4)
    return t


def run(task, model):
    src = LAB / "tasks" / task
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    out = LAB / "runs" / f"{stamp}-{task}-{model.replace('/', '_')}"
    shutil.copytree(src / "start", out / "work")
    env = {**os.environ, "WORK": str(out / "work"), "TASK": str(src),
           "RUN_UID": str(os.getuid()), "RUN_GID": str(os.getgid())}

    began = time.time()
    agent = compose(["--entrypoint", "timeout", "agent", LIMIT, "opencode", "run",
                     "--standalone", "--auto", "--format", "json", "--model", model,
                     (src / "prompt.md").read_text()], env, out / "events.jsonl")
    seconds = round(time.time() - began)

    # Tests and diff run in a container too: the agent's output is untrusted.
    tests = compose(["--entrypoint", "timeout", "checker", "120", "python3", "-I", "-B", "-m",
                     "pytest", "-q", "-p", "no:cacheprovider", "-o", "pythonpath=/work",
                     "/task/tests"], env, out / "tests.log")
    compose(["--entrypoint", "diff", "checker", "-ruN", "/task/start", "/work"],
            env, out / "changes.diff")

    row = dict(run=out.name, task=task, model=model, agent_exit=agent,
               tests_passed=tests == 0, seconds=seconds, **usage(out / "events.jsonl"))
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
```

`tasks/hello/prompt.md`:

```text
Create `slug.py` with a function `slug(text: str) -> str`:
lowercase the text, replace every run of characters other than a-z and 0-9
with one hyphen, and strip hyphens from both ends. No dependencies.
```

`tasks/hello/tests/test_slug.py`:

```python
from slug import slug


def test_slug():
    assert slug("  Hello, World! ") == "hello-world"
    assert slug("a--b__c") == "a-b-c"
    assert slug("!!!") == ""
```

`tasks/hello/start/README.md` can hold any single line; the folder just must not be empty.

### 5. Start it and test the sandbox

```sh
docker compose build agent checker
docker compose up -d proxy

# The direct-address checks must print "blocked"
docker compose run --rm --entrypoint sh agent -c 'wget -T 5 -qO- https://example.com || echo blocked'
docker compose run --rm --entrypoint sh agent -c 'wget -T 5 -qO- http://host.docker.internal || echo blocked'

# This must show a proxy refusal containing 403, not merely succeed or fail if the proxy is down
docker compose run --rm --entrypoint sh agent -c 'wget -T 5 -O- http://proxy:8080/anthropic/v1/files 2>&1 | grep 403 || echo "FAILED: no refusal from the proxy"'

# Must show only "placeholder" values
docker compose run --rm --entrypoint env agent | grep -E 'KEY|TOKEN'

# First real runs, one per model
python3 harness.py hello anthropic/claude-sonnet-5-6
python3 harness.py hello infomaniak/zai-org/GLM-5.3-Flash
```

**Don't go on until all four checks pass.** The second one also prints "blocked" if nothing is listening on port 80 of your computer, so repeat it with the port of a service you know is running.

To work with the agent interactively in the same sandbox, use an absolute path to a copy of a project:

```sh
WORK=/path/to/a/copy docker compose run --rm agent
```

## First experiments

| # | Task | What it shows |
|---|---|---|
| 0 | `hello` | The setup works from end to end |
| 1 | Implement JSON Pointer (RFC 6901) in Python | A short public spec with clear examples |
| 2 | The same, with two rules of the spec changed | Whether the agent follows **your** spec or repeats what it remembers |
| 3 | Task 2 with the spec rewritten as numbered rules plus examples | Whether the way a spec is written changes the result |

Tasks 2 and 3 matter most. The models have almost certainly seen the public RFC and existing solutions, so success on task 1 alone proves little.

Run each task **three times per model**, because results vary between runs. Three runs give a first impression, not a statistic.

**After each run**, read `changes.diff` and fill in the last three columns of `results.csv`: review minutes, accepted or not, and what went wrong. Passing tests isn't enough, since an agent can write code that satisfies tests without being right.

For Infomaniak, `cost_reported` may be zero or wrong. Work out the cost from the token columns and the current price list.

**Decide after tasks 1–3:**
- Is the open model good enough for this kind of work, and at what total cost including your review time?
- Which failures keep coming back? They decide what the next agent should check.

## What this protects, and what it doesn't

**Protected:** your files, keys and accounts, as long as you mount only the task folder. The agent also has no direct route to the internet.

**Remaining risks:**
- **Everything the agent sees goes to the model provider.** Use public or throwaway code only. No Golem code, infrastructure or accounts.
- **The two allowed addresses can still be misused**, for example to spend your credit or, if web tools are enabled at Anthropic, to reach the web. The proxy checks the address, not the content.
- **The results are untrusted.** Read the changes as text. Don't run the code, open the run folder in an editor that runs project tasks, or use `git` in it on your computer.
- **A container is not a hard boundary.** That's acceptable for your own tasks, but not for strangers' code.

## Next stages

| Stage | What changes | Move on when |
|---|---|---|
| **1. Coding agent** (this document) | Local containers, your own tasks | Tasks 1–3 are done and the sandbox checks pass |
| **2. Spec checker** | Inspect replaces `harness.py`; a public repo is mounted read-only; the agent reports where code departs from the spec; you judge each finding | You know the share of correct findings and false alarms |
| **3. Outside contributions** | Same containers on a separate cloud VM: own account, no other data, rebuilt regularly | The VM can be deleted at any time without losing anything |
| **4. Web research agent** | A separate agent with web access and no private data; its reports are treated as untrusted | – |

Update opencode on purpose, not automatically: read the release notes, change the version in `agent/Dockerfile`, match the Alpine version in `checker/Dockerfile`, repeat the sandbox checks, and don't mix results from different versions.

## Sources

Checked on 25 Dec 2026.

- opencode: [commands](https://opencode.ai/docs/cli/commands), [config](https://opencode.ai/docs/config/), [permissions](https://opencode.ai/docs/permissions/), [policies](https://opencode.ai/docs/policies/), [providers](https://opencode.ai/docs/providers/)
- Harnesses: [Inspect sandboxing](https://inspect.aisi.org.uk/sandboxing.html), [inspect_swe](https://meridianlabs-ai.github.io/inspect_swe/), [agents included in Harbor](https://github.com/harbor-framework/harbor/tree/main/src/harbor/agents/installed), [study on harness effects](https://icml.cc/virtual/2026/82739) (abstract only)
- Infomaniak: [models](https://www.infomaniak.com/en/hosting/ai-services/open-source-models), [opencode guide](https://www.infomaniak.com/en/support/faq/2948), [billing and limits](https://www.infomaniak.com/en/support/faq/2845)
- Prices: Claude from [models.dev](https://models.dev); Kimi K2.6 from a [comparison site](https://yardwork.dev/en/blog/european-ai-clouds). Confirm both with the provider.
