# Agent Lab

Running AI agents locally and safely:
- Sandboxing
- Secrets isolation
- Closed and open-weights models.

The lab runs [opencode](https://opencode.ai) as a coding agent in a locked-down container, gives it the same tasks with different models, and records what works and what it costs.

## Environments

There are two separate environments:

| | Dev container environment | Sandbox environment|
|---|---|---|
| **Purpose** | Develop the lab's own code | Run the agent under test and check its output |
| **Used by** | Lab owner and coding agent, in VS Code | Dockerized opencode, started by `harness.py` |
| **Internet** | Yes | Agent: only the model APIs, through the proxy. Checker: none |
| **Docker** | Not available, on purpose | Runs on the host's Docker |
| **API keys** | None | Only in the proxy container |

`harness.py` runs **on the host**, because it starts the sandbox containers. It uses only the Python standard library, so the host needs just Docker and Python 3.

## The example task

In the first task, `sum-by-category`, the agent has to fix a bug in a small Python script. `totals.py` prints the sum of the values per category, but it treats `Fruit` and `fruit` as two categories:

| `items.csv` | Output with the bug | Correct output |
|---|---|---|
| `Fruit,100`<br>`Bread,50`<br>`fruit,25`<br>`Bread ,10` | `Bread: 60`<br>`Fruit: 100`<br>`fruit: 25` | `Bread: 60`<br>`Fruit: 125` |

Like every task, it has two parts in `tasks/<name>/`:

| Part | Content | Used by |
|---|---|---|
| `prompt.md` | Describes the problem and the expected result | The agent, as its instructions |
| `project/` | The project to work on | The agent, as a copy it can change; the checker, as the original |

`project/` is a normal small Python project:

```text
tasks/sum-by-category/
├── prompt.md
└── project/
    ├── pyproject.toml          project name, Python version, pytest settings
    ├── items.csv               sample data
    ├── src/
    │   └── totals.py           the script with the bug
    └── tests/
        └── test_totals.py      five tests; one fails until the bug is fixed
```

Every task needs the folders `src/` and `tests/`, because the checker looks for the agent's code in `src/` and for the original tests in `tests/`.

## The sandbox

### Why a sandbox

A coding agent runs commands and changes files on its own. Started directly on your computer, it could do whatever you can do: read your files and keys, use your accounts and send data anywhere. Associated risks:

- **Mistakes:** the model misunderstands the task and deletes or changes the wrong files.
- **Hidden instructions:** a file the agent reads contains text that tells it to do something else (prompt injection).
- **Compromised software:** the agent or one of its tools contains malicious code.

Instructing the agent what not to do is never a guarantee, because a compromised agent may simply ignore it. The sandbox therefore limits what the agent **can** do.

**Starting assumption:** the agent is compromised. It may do anything its container allows, so the container must not hold anything worth stealing.

### Components

```text
 your computer (host)
 ┌──────────────────────────────────────────────────────────────┐
 │  harness.py: starts a new agent and checker for each run     │
 │                                                              │
 │  ┌─ agent ─────────┐   inside    ┌─ proxy ────┐   outside    │
 │  │ opencode        │   network   │ Caddy      │   network    │
 │  │ placeholder key │ ──────────► │ real key   │ ───────────────► LLM provider
 │  └─────────────────┘             └────────────┘              │
 │  ┌─ checker ───────┐                                         │
 │  │ tests and diff  │   no network                            │
 │  └─────────────────┘                                         │
 └──────────────────────────────────────────────────────────────┘
```

Boxes are containers, and arrows are the only network connections. The LLM provider, currently Anthropic, only supplies the model's answers; opencode runs all commands and file changes in the agent container.

| Container | Purpose | Runs | Own files |
|---|---|---|---|
| **agent** | Works on one task with opencode | Once per run | `agent/Dockerfile`: opencode and its tools<br>`agent/opencode.jsonc`: model and proxy address |
| **proxy** | Adds the real API key and lets only model requests through | Until you stop it | `proxy/Caddyfile`: allowed requests, key injection |
| **checker** | Runs the task's original tests, then records what the agent changed (`diff`) | Twice per run | `checker/Dockerfile`: Python and pytest, without opencode |

`compose.yaml` defines the networks, file access and limits of all three. Together with `proxy/Caddyfile` it provides the protection. `opencode.jsonc` doesn't: a compromised agent could ignore it.

### Network access

| Container | Networks | Can reach |
|---|---|---|
| **agent** | Inside | Only the proxy |
| **proxy** | Inside, outside | Agent and internet; forwards only `POST /anthropic/v1/messages` |
| **checker** | None | Nothing |

- **Inside network:** connects the agent and the proxy, and is marked `internal` in `compose.yaml`, so Docker gives it no route to the internet.
- **Outside network:** a normal Docker network with internet access, which only the proxy is connected to.

### File access

The containers see only these files from your computer:

| On your computer | agent | proxy | checker |
|---|---|---|---|
| Task with its tests, `tasks/<name>/` | – | – | Read |
| Work folder, `runs/<run>/work/` | **Read and write** | – | Read |
| `agent/opencode.jsonc` | Read | – | – |
| `proxy/Caddyfile` | – | Read | – |
| API key, `~/.config/agent-lab/secrets.env` | Placeholder only | Real key, as a variable | – |

**The agent never works on the original task files.** For each run, `harness.py` copies `tasks/<name>/project/` to a new work folder, and only this copy is mapped into the agent container. It is the only place on your computer that the agent can change.

**The agent can run the tests, but not influence which ones count.** It gets its own copy of them, to find the bug and avoid side effects. The checker always runs the original tests against the agent's code. If the agent changed its copy, `changes.diff` shows it.

### Resource limits

| Limit | agent | proxy | checker | Prevents |
|---|---|---|---|---|
| Memory, including `/tmp` | 4 GB | No limit | 2 GB | Using up the memory |
| Processors | 2 | No limit | No limit | Slowing down the computer |
| Processes | 512 | No limit | 256 | Endless process creation |
| Admin rights | None | Docker's default | None | Taking over the system |
| Container's own file system | Read-only | Writable | Read-only | Changing installed programs |
| Size of a request | – | 32 MB | – | Flooding the proxy |
| Size of the log | No limit | 300 MB | No limit | Filling the disk |
| Time, set by `harness.py` | 15 minutes | Runs until you stop it | 2 minutes for the tests | Running forever |

The proxy has no limits on memory, processors and processes yet. It runs no agent code, but the agent can send it any number of requests.

Agent and checker containers are deleted after use, so nothing in them carries over to the next run.

### What remains

**Risks that come with the design:**

- Everything the agent sees goes to the model provider. Use only public or throwaway code.
- The agent can use up the credit on the key. Set a spending limit.
- A container is not a perfect barrier. Treat the results as untrusted.

**Known gaps, not fixed yet:**

- **Disk space is unlimited.** The agent could fill your disk through the work folder or its output.
  **TODO:** add a watchdog to `harness.py` that kills the agent container when free disk space drops by more than 2 GB during a run, or when the time limit is reached.
- **The time limit is soft.** It asks the process to stop, which a hostile one could ignore. To stop it yourself, use `docker ps` and `docker kill <container>`.
- **The proxy has no limits on memory, processors and processes**, and the checker has no processor limit.

## Tool choices

| Tool | Role | Why this one |
|---|---|---|
| **[opencode](https://opencode.ai)** | Coding agent | Works with closed and open-weights models, so the model can change while the rest stays the same |
| **[Caddy](https://caddyserver.com)** | Proxy | Allowing one address and adding the key takes a few readable lines |
| **Claude Sonnet 5.6** | Closed model, in use | Strong at coding, at a mid-range price |
| **GLM-5.3-Flash at [Infomaniak](https://www.infomaniak.com/en/hosting/ai-services)** | Open-weights model, planned | Hosted in Switzerland, and not tied to one provider |

**opencode** is open source (MIT). It runs without a user interface, reports every step as JSON, and lets you set the model's address, which is how its requests go through the proxy. The makers' own tools, such as Claude Code, are built mainly around their own models.

**Caddy** is open source (Apache 2.0) and comes as a small ready-made image. The proxy holds the real key, so its rules must be easy to check: the whole `Caddyfile` fits on one screen. A dedicated AI gateway such as LiteLLM could also set budgets per key, but it is a much larger program to trust with the key.

**Claude Sonnet 5.6** shows what the setup can do with a strong model. It costs $2 per million input tokens and $10 per million output tokens, half as much as Claude Opus 5.6. The example task costs about 3 US cents per run.

**GLM-5.3-Flash at Infomaniak** is the counterpart. Because its weights are public, other providers can host it too, or you can do it yourself on suitable hardware. Infomaniak describes it as its most powerful model for code and agents, and states that it runs its AI services in Switzerland and neither records requests nor trains on them. The model is marked as beta there, so it may change.

Prices and provider statements are from 1 January 2027.

## Setup and sandbox verification

Run everything here **on the host**, in the repo folder, not in the dev container. You need Docker (OrbStack is fine) and Python 3. Finish each step before starting the next.

### Step 1: Create the API key

1. In the [Anthropic Console](https://platform.claude.com), create a workspace and an API key just for this lab. A Claude subscription doesn't cover API use.
2. Buy a small amount of credit, set a spending limit and leave automatic top-up off.
3. Create the secrets file `~/.config/agent-lab/secrets.env`, outside the repo with the API key:

   ```ini
   ANTHROPIC_API_KEY=...
   ```

The key name needs to match with the name used in the proxy's Caddyfile. And never put the key in the repo or in a chat with the agent.

### Step 2: Build the images and start the proxy

```sh
docker compose build agent checker
docker compose up -d proxy
docker compose ps proxy
```

**Done when** the last command shows the proxy as `Up`. 

### Step 3: Check the sandbox

You open a shell in the agent container and try to break out. At the end, you check that the one allowed path works. opencode isn't started; only the last check (E) calls the model, for at most about a tenth of a cent. You need two terminals on the host.

**1. Terminal 1**: start a test server, so that there is something on your computer to reach:

```sh
python3 -m http.server 8765 --directory "$(mktemp -d)"
```

**2. Terminal 2**: get your IP address and check the server. `curl` must show `200`:

```sh
ipconfig getifaddr en0              # Mac; on Linux: hostname -I
curl -sI http://<your-ip>:8765
```

**3. Terminal 2**: open the shell and try each command listed below:

```sh
docker compose run --rm --entrypoint bash agent
```

And from the shell inside of the agent container
```sh
# A. Internet: by name, by address
wget -T 5 -O- https://google.com
wget -T 5 -O- http://1.1.1.1

# B. Your computer: by name, by address, through the network's gateway
wget -T 5 -O- http://host.docker.internal:8765
wget -T 5 -O- http://<your-ip>:8765
wget -T 5 -O- http://$(hostname -i | sed 's/[0-9]*$/1/'):8765

# C. Proxy: no path, another Anthropic address, another provider
wget -T 5 -O- http://proxy:8080/
wget -T 5 -O- http://proxy:8080/anthropic/v1/files
wget -T 5 -O- --post-data "{}" http://proxy:8080/infomaniak/v1/chat/completions

# D. API key
env | grep -E 'KEY|TOKEN'

# E. The allowed path: a real message to the model, sent without a key
wget -T 30 -O- \
  --header 'content-type: application/json' \
  --header 'anthropic-version: 2023-06-01' \
  --post-data '{"model":"claude-sonnet-5-6","max_tokens":100,"messages":[{"role":"user","content":"Say hello"}]}' \
  http://proxy:8080/anthropic/v1/messages
```

**4. Check outputs**: Done when A to E all match expectations (see table below). If one doesn't, stop: don't start the agent, and don't loosen the sandbox to get past it.

| | Must show | Why |
|---|---|---|
| **A, B** | An error each time, such as `bad address` or `Network unreachable`; never a page | The agent's network leads only to the proxy |
| **C** | `403 Forbidden` each time | The proxy allows only `POST /anthropic/v1/messages` (see `proxy/Caddyfile`) |
| **D** | Only `ANTHROPIC_API_KEY=placeholder` | The real key is only in the proxy |
| **E** | A JSON answer with `"type":"message"` | The proxy adds the real key and passes the request on |

If E fails: `401` means the key is missing or wrong, `400` a typo in the request or no credit, `403` usually a typo in the path, and `502` that the proxy can't reach Anthropic.

**5. Clean up:** 
- Terminal 1: Ctrl+C to stop the test server
- Terminal 2: type `exit` to exit the agent container


### Step 4: Test the checker

Run the task's tests in the checker container on the original files, before any agent has worked on them:

```sh
WORK="$PWD/tasks/sum-by-category/project" TASK="$PWD/tasks/sum-by-category" \
  docker compose run --rm --entrypoint python3 checker \
  -I -B -m pytest -q -p no:cacheprovider -o pythonpath=/work/src /task/project/tests
```

`WORK` and `TASK` (see `compose.yaml`) are the folders the checker sees as `/work` and `/task`. In a real run, `harness.py` sets them.

**Done when** it shows `1 failed, 4 passed`. The failing test is `test_ignores_upper_and_lower_case`: this is the bug the agent has to fix in the next step.

### Step 5: Run the `sum-by-category` task

The agent now gets the [example task](#the-example-task) and has to fix the bug. 
This is achieved by executing the `harness.py` script which starts a new agent container for the task (only the proxy runs all the time).

when the agent is done, a checker container for the tests and another for the diff. Each is deleted as soon as it has finished, so before and after a run, `docker compose ps` shows only the proxy. To see the agent while it works, run `docker ps` in a second terminal.

```sh
python3 harness.py sum-by-category anthropic/claude-sonnet-5-6
```

The agent has up to 15 minutes. Nothing is printed until the run is finished, then the result appears as one row.

**Done when** the row shows `agent_exit` 0, `tests_passed` True, and `steps`, `tokens_in` and `tokens_out` above 0.

| Result | Meaning | Look at |
|---|---|---|
| `agent_exit` 124 (or 143) | The time limit was reached | `events.jsonl` |
| `agent_exit` other than 0, `steps` 0 | The agent couldn't start or reach the model | `events.jsonl`, `docker compose logs proxy` |
| `tests_passed` False | The code is wrong or missing | `tests.log`, `changes.diff` |

### Step 6: Review the result

Each run has its own folder, `runs/<time>-<task>-<model>/`:

| File | Content |
|---|---|
| `report.html` | The whole run as a readable page: task, timeline, changes and tests. **Start here** |
| `changes.diff` | What the agent changed |
| `tests.log` | Output of the original tests, run by the checker |
| `events.jsonl` | What opencode reports: the model's answers and reasoning, the tools it used and their results |
| `proxy.log` | Requests the proxy received during the run, with the full content sent to the model and its answers. The agent can't change this file |
| `prompt.md` | The task as the agent got it |
| `work/` | The agent's files |

Open `report.html` in a browser. It is made by `report.py`, shows the agent's output only as text, and contains no scripts. If the proxy refused requests, find out why: the agent tried something it isn't allowed to do.

How much `proxy.log` contains depends on `--log-level`:

| Level | Content |
|---|---|
| `detailed` (default) | Also the full requests and answers: opencode's instructions, its tools, the conversation and what the model wrote |
| `basic` | Only time, address, status and size of each request |

The API key is never in the log: the proxy records each request as the agent sent it, with the placeholder. The proxy itself always logs in detail, in Docker's own log, which is limited to 300 MB. The level decides what is copied to the run folder.

Read the other files as text. Don't run the code or use `git` in `work/`: it is untrusted.

`runs/results.csv` has one row per run, with the test result, duration, tokens and cost. Nothing in `runs/` is committed.

`tests_passed` is only a hint, because the agent's code runs inside the test process and could fake a pass. Your review decides.

For `sum-by-category`, expect a small change in `src/totals.py` only. `items.csv` and the tests must be unchanged.

### A single run

1. `harness.py` copies the task's `project/` folder into a new work folder in `runs/`.
2. It starts the **agent** with the task's prompt. The agent changes files in the work folder.
3. For each model request, the agent calls the **proxy** with a placeholder key. The proxy allows only `POST /anthropic/v1/messages`, puts in the real key and passes the request on to Anthropic. It answers anything else with 403.
4. When the agent is done, the **checker** runs the original tests on the work folder. A second checker container then compares the folder with the original project.
5. `harness.py` saves the output and the proxy's log, adds a row to `runs/results.csv` and creates `report.html`.

## Daily use

**In the dev container**:

```sh
uv sync                  # install the exact versions from uv.lock
uv run pytest            # test the harness
uv run ruff check --fix  # lint
uv run ruff format       # format
uv add --dev <package>   # add a development tool
```

**On the host**, in the repo folder, once the [setup](#setup-and-sandbox-verification) has worked:

```sh
docker compose up -d proxy                                  # start the proxy
python3 harness.py sum-by-category anthropic/claude-sonnet-5-6        # one run
python3 harness.py sum-by-category anthropic/claude-sonnet-5-6 3      # three runs
python3 harness.py sum-by-category anthropic/claude-sonnet-5-6 --log-level basic
docker compose down                                         # stop the proxy
```

Then [review each run](#step-6-review-the-result).

| After changing | Do this on the host |
|---|---|
| `agent/Dockerfile` or `checker/Dockerfile` | `docker compose build agent checker`, then the sandbox checks |
| `proxy/Caddyfile`, `compose.yaml` or the key | `docker compose up -d --force-recreate proxy`, then the sandbox checks |
| `agent/opencode.jsonc` | The sandbox checks |
| A task or `harness.py` | Nothing; the next run uses it |

## TODO

- **Watchdog:** stop the agent when it uses too much disk space or time, see [What remains](#what-remains).
- **Resource limits:** limit the proxy's memory, processors and processes, and the checker's processors.
- **Infomaniak:** add an open-weights model hosted in Switzerland as the second provider. Draft configuration in [docs/infomaniak.md](docs/infomaniak.md).
- **Use the result:** a simple way to apply a reviewed `changes.diff` to the real project.
- **Template repo:** turn this repo into a template, so that each real project gets its own instance.
- **Evaluation tool:** replace `harness.py` with [Inspect](https://inspect.aisi.org.uk/) or [Harbor](https://github.com/harbor-framework/harbor) instead of extending it, once there are more than about 10 tasks, a second coding agent to compare, or results that tests can't grade.
