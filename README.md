# Agent Lab

Running AI agents locally and safely:
- Sandboxing
- Secrets isolation
- Closed and open-weights models.

The lab runs [opencode](https://opencode.ai) as a coding agent in a locked-down container, gives it the same tasks with different models, and records what works, what it costs and how much human checking it needs.

**Starting assumption:** the agent is compromised. It may do anything its container allows, so the container must not hold anything worth stealing.

**Current state:** only the closed model (Claude Sonnet 5.6 from Anthropic) is configured. Infomaniak is added later, as a separate change followed by all sandbox checks.

The full design, configuration and experiments are in [docs/setup.md](docs/setup.md). Where the two documents differ, this README applies.

## How it works

### Environments

There are two separate environments:

| | Dev container environment | Sandbox environment|
|---|---|---|
| **Purpose** | Write and test the lab's own code | Run the agent under test and check its output |
| **Used by** | You and Claude Code, in VS Code | opencode, started by `harness.py` |
| **Defined in** | `.devcontainer/` | `compose.yaml`, `proxy/`, `agent/`, `checker/` |
| **Internet** | Yes | Agent: only the model APIs, through the proxy (so far only Anthropic). Checker: none |
| **Docker** | Not available, on purpose | Runs on the host's Docker |
| **API keys** | None | Only in the proxy container |

`harness.py` runs **on the host**, because it starts the sandbox containers. It uses only the Python standard library, so the host needs just Docker and Python 3.

### The sandbox

```text
 your computer (host)
 ┌──────────────────────────────────────────────────────────────┐
 │  harness.py: starts a new agent and checker for each run     │
 │                                                              │
 │  ┌─ agent ─────────┐   inside    ┌─ proxy ────┐   outside    │
 │  │ opencode        │   network   │ Caddy      │   network    │
 │  │ placeholder key │ ──────────► │ real key   │ ───────────────► Anthropic
 │  └─────────────────┘             └────────────┘              │
 │  ┌─ checker ───────┐                                         │
 │  │ hidden tests    │   no network                            │
 │  └─────────────────┘                                         │
 └──────────────────────────────────────────────────────────────┘
```

**How to read it:** boxes are containers, and arrows are the only network connections. The agent has one arrow, to the proxy, so everything it sends out must pass the proxy's rules. The checker has none.

| Container | Job | Can reach | Can see | Runs |
|---|---|---|---|---|
| **proxy** | Passes model requests on and adds the real key | Agent, internet | The API key, its own rules | Until you stop it |
| **agent** | Works on one task with opencode | Only the proxy | Its work folder, its configuration, a placeholder key | Once per run |
| **checker** | Runs the hidden tests, lists the changes | Nothing | The work folder and the task, read-only | Twice per run: tests, then changes |

**What happens in one run:**

1. `harness.py` copies the task's start files into a new work folder in `runs/`.
2. It starts the **agent** with the task's prompt. The agent changes files in the work folder.
3. For each model request, the agent calls the **proxy** with a placeholder key. The proxy allows only `POST /anthropic/v1/messages`, puts in the real key and passes the request on to Anthropic. It answers anything else with 403.
4. When the agent is done, the **checker** runs the hidden tests on the work folder. A second checker container then compares the folder with the start files.
5. `harness.py` saves the output and adds a row to `results.csv`.

**Why three containers:**

- **The proxy is separate** so that the agent can use the model without ever holding the key.
- **The checker is separate** so that the agent never sees the tests, and its untrusted code is tested without any network.

**Where each part is defined:** `compose.yaml` describes all three containers: networks, folders and limits. Each container's own files are in the folder with its name:

| Folder | File | What it decides |
|---|---|---|
| `proxy/` | `Caddyfile` | Which requests are let through. The proxy uses the standard Caddy image, so it has no Dockerfile |
| `agent/` | `Dockerfile` | What is installed: opencode and the tools it may use |
| | `opencode.jsonc` | How opencode behaves: the model and the proxy's address |
| `checker/` | `Dockerfile` | What is installed: Python and pytest, without opencode |

The protection comes from `compose.yaml` and `proxy/Caddyfile`. `opencode.jsonc` is not a protection: a compromised agent could ignore it.

The real key is in `~/.config/agent-lab/secrets.env` on the host, outside this repo.

## First run, step by step

Run everything here **on the host**, in the repo folder, not in the dev container. You need Docker (OrbStack is fine) and Python 3. Finish each step before starting the next.

### Step 1: Create the API key

1. In the [Anthropic Console](https://platform.claude.com), create a workspace and an API key just for this lab. A Claude subscription doesn't cover API use.
2. Buy a small amount of credit, set a spending limit and leave automatic top-up off.
3. Create the secrets file, outside the repo:

   ```sh
   mkdir -p ~/.config/agent-lab
   touch ~/.config/agent-lab/secrets.env
   chmod 600 ~/.config/agent-lab/secrets.env
   nano ~/.config/agent-lab/secrets.env
   ```

4. Add this one line with your key, then save:

   ```ini
   ANTHROPIC_API_KEY=...
   ```

Never put the key in the repo or in a chat.

### Step 2: Build the images and start the proxy

```sh
docker compose build agent checker
docker compose up -d proxy
docker compose ps proxy
```

**Done when** the last command shows the proxy as `Up`. 

### Step 3: Check the sandbox

**1. No internet.** Must print `blocked`:

```sh
docker compose run --rm --entrypoint sh agent -c 'wget -T 5 -qO- https://example.com || echo blocked'
```

**2. No access to your computer.** This starts a small test server on the host, so that there is something to reach. `curl` must show `200`, and the container must then print `blocked`:

```sh
python3 -m http.server 8765 --directory "$(mktemp -d)" & SERVER=$!
sleep 1
curl -sI http://localhost:8765 | head -1
docker compose run --rm --entrypoint sh agent -c 'wget -T 5 -qO- http://host.docker.internal:8765 || echo blocked'
kill $SERVER
```

**3. The proxy refuses other Anthropic addresses.** Must show a line with `403`:

```sh
docker compose run --rm --entrypoint sh agent -c 'wget -T 5 -O- http://proxy:8080/anthropic/v1/files 2>&1 | grep 403 || echo FAILED'
```

**4. The proxy refuses other providers.** Must show a line with `403`:

```sh
docker compose run --rm --entrypoint sh agent -c 'wget -T 5 -O- --post-data "{}" http://proxy:8080/infomaniak/v1/chat/completions 2>&1 | grep 403 || echo FAILED'
```

**5. No real key in the agent container.** Must show only `ANTHROPIC_API_KEY=placeholder`:

```sh
docker compose run --rm --entrypoint env agent | grep -E 'KEY|TOKEN'
```

**Done when** all five pass. If one fails, stop: don't start the agent, and don't loosen the sandbox to get past it.

### Step 4: Run the `hello` task

```sh
python3 harness.py hello anthropic/claude-sonnet-5-6
```

The agent has up to 15 minutes. Nothing is printed until the run is finished, then the result appears as one row.

**Done when** the row shows `agent_exit` 0, `tests_passed` True, and `steps`, `tokens_in` and `tokens_out` above 0.

| Result | Meaning | Look at |
|---|---|---|
| `agent_exit` 124 (or 143) | The time limit was reached | `events.jsonl` |
| `agent_exit` other than 0, `steps` 0 | The agent couldn't start or reach the model | `events.jsonl`, `docker compose logs proxy` |
| `tests_passed` False | The code is wrong or missing | `tests.log`, `changes.diff` |

### Step 5: Review the result

Each run has its own folder, `runs/<time>-<task>-<model>/`:

| File | Content |
|---|---|
| `changes.diff` | What the agent changed. **Read this one** |
| `tests.log` | Output of the hidden tests |
| `events.jsonl` | Everything the agent did, one JSON event per line |
| `work/` | The agent's files |

1. Read `changes.diff` as text. Don't run the code or use `git` in `work/`: it is untrusted.
2. In `results.csv`, fill in the last three columns of the row: `review_minutes`, `accepted` and `failure_note`.

`tests_passed` is only a hint, because the agent's code runs inside the test process and could fake a pass. Your review decides.

### What comes next

Tasks 1 to 3 in [docs/setup.md](docs/setup.md#first-experiments), then Infomaniak as the second provider.

## Daily use

**In the dev container**:

```sh
uv sync                  # install the exact versions from uv.lock
uv run pytest            # test the harness
uv run ruff check --fix  # lint
uv run ruff format       # format
uv add --dev <package>   # add a development tool
```

**On the host**, in the repo folder, once the [first run](#first-run-step-by-step) has worked:

```sh
docker compose up -d proxy                                  # start the proxy
python3 harness.py hello anthropic/claude-sonnet-5-6        # one run
python3 harness.py hello anthropic/claude-sonnet-5-6 3      # three runs
docker compose down                                         # stop the proxy
```

Then [review each run](#step-5-review-the-result).

| After changing | Do this on the host |
|---|---|
| `agent/Dockerfile` or `checker/Dockerfile` | `docker compose build agent checker`, then the sandbox checks |
| `proxy/Caddyfile`, `compose.yaml` or the key | `docker compose up -d --force-recreate proxy`, then the sandbox checks |
| `agent/opencode.jsonc` | The sandbox checks |
| A task or `harness.py` | Nothing; the next run uses it |
