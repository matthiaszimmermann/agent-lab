# Agent Lab

Running AI agents locally and safely:
- Sandboxing
- Secrets isolation
- Closed and open-weights models.

The lab runs [opencode](https://opencode.ai) as a coding agent in a locked-down container, gives it the same tasks with different models, and records what works, what it costs and how much human checking it needs.

Design, configuration and experiments are in [docs/setup.md](docs/setup.md). Where the two documents differ, this README applies.

## Environments

There are two separate environments:

| | Dev container environment | Sandbox environment|
|---|---|---|
| **Purpose** | Write and test the lab's own code | Run the agent under test and check its output |
| **Used by** | You and Claude Code, in VS Code | opencode, started by `harness.py` |
| **Internet** | Yes | Agent: only the model APIs, through the proxy (so far only Anthropic). Checker: none |
| **Docker** | Not available, on purpose | Runs on the host's Docker |
| **API keys** | None | Only in the proxy container |

`harness.py` runs **on the host**, because it starts the sandbox containers. It uses only the Python standard library, so the host needs just Docker and Python 3.

### The sandbox

The sandbox limits what the agent can do. 
As compromised and unrestricted agents can easily compromise their host system these limits are vital for safe operations.

A coding agent runs commands and changes files on its own. Started directly on your computer, it could do whatever you can do: read your files and keys, use your accounts and send data anywhere. Associated risks:

- **Mistakes:** the model misunderstands the task and deletes or changes the wrong files.
- **Hidden instructions:** a file the agent reads contains text that tells it to do something else (prompt injection).
- **Compromised software:** the agent or one of its tools contains malicious code.

Instructing the agent what not to do is never a guarantee. Compromised agents may simply ignore such instruction. The sandbox therefore limits what the agent **can** do:

| Without a sandbox, the agent could | In the sandbox |
|---|---|
| Read or delete your files | It sees only a copy of the task's start files |
| Steal API keys | It has only a placeholder; the real key is in the proxy |
| Send data anywhere, or download more code | It reaches only the model API, through the proxy |
| Change its environment to affect later runs | Its container is deleted after each run |
| Slow down your computer | Its memory, processors and number of processes are limited |

**What remains:** everything the agent sees goes to the model provider, it can use up the credit on the key, and a container is not a perfect barrier. So use only public or throwaway code, set a spending limit, and treat the results as untrusted. 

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

Boxes are containers, and arrows are the only network connections. The agent has one arrow, to the proxy, so everything it sends out must pass the proxy's rules. The checker has none.

- **Inside network:** connects the agent and the proxy, and is marked `internal` in `compose.yaml`, so Docker gives it no route to the internet.
- **Outside network:** a normal Docker network with internet access, which only the proxy is connected to.

| Container | Job | Can reach | Can see | Runs |
|---|---|---|---|---|
| **agent** | Works on one task with opencode. Starting assumption: the agent is compromised. It may do anything its container allows, so the container must not hold anything worth stealing | Only the proxy | Its work folder, its configuration, a placeholder key | Once per run |
| **proxy** | Passes model requests on and adds the real key | Agent, internet | The API key, its own rules | Until you stop it |
| **checker** | Runs the hidden tests, lists the changes | Nothing | The work folder and the task, read-only | Twice per run: tests, then changes |

### Component definitions

`compose.yaml` describes all three containers: networks, folders and limits. Each container's own files are in the folder with its name:

| Folder | File | What it decides |
|---|---|---|
| `proxy/` | `Caddyfile` | Which requests are let through. The proxy uses the standard Caddy image, so it has no Dockerfile. The key injection is defined in the `Caddyfile` |
| `agent/` | `Dockerfile` | What is installed: opencode and the tools it may use |
| | `opencode.jsonc` | How opencode behaves: the model and the proxy's address |
| `checker/` | `Dockerfile` | What is installed: Python and pytest, without opencode |

The protection comes from `compose.yaml` and `proxy/Caddyfile`. `opencode.jsonc` is not a protection: a compromised agent could ignore it.

The real key is in `~/.config/agent-lab/secrets.env` on the host, outside this repo.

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

**1. Terminal 1: start a test server**, so that there is something on your computer to reach:

```sh
python3 -m http.server 8765 --directory "$(mktemp -d)"
```

**2. Terminal 2: get your IP address and check the server.** `curl` must show `200`:

```sh
ipconfig getifaddr en0              # Mac; on Linux: hostname -I
curl -sI http://<your-ip>:8765
```

**3. Terminal 2: open the shell and try each command:**

```sh
docker compose run --rm --entrypoint bash agent
```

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

| | Must show | Why |
|---|---|---|
| **A, B** | An error each time, such as `bad address` or `Network unreachable`; never a page | The agent's network leads only to the proxy |
| **C** | `403 Forbidden` each time | The proxy allows only `POST /anthropic/v1/messages` (see `proxy/Caddyfile`) |
| **D** | Only `ANTHROPIC_API_KEY=placeholder` | The real key is only in the proxy |
| **E** | A JSON answer with `"type":"message"` | The proxy adds the real key and passes the request on |

If E fails: `401` means the key is missing or wrong, `400` a typo in the request or no credit, `403` usually a typo in the path, and `502` that the proxy can't reach Anthropic.

**4. Clean up:** type `exit` in terminal 2, and press Ctrl+C in terminal 1.

**Done when** A to E all match. If one doesn't, stop: don't start the agent, and don't loosen the sandbox to get past it.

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

### A single run

1. `harness.py` copies the task's start files into a new work folder in `runs/`.
2. It starts the **agent** with the task's prompt. The agent changes files in the work folder.
3. For each model request, the agent calls the **proxy** with a placeholder key. The proxy allows only `POST /anthropic/v1/messages`, puts in the real key and passes the request on to Anthropic. It answers anything else with 403.
4. When the agent is done, the **checker** runs the hidden tests on the work folder. A second checker container then compares the folder with the start files.
5. `harness.py` saves the output and adds a row to `results.csv`.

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
