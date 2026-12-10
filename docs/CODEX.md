# Codex as an agent under test (`codex-cli-v0`)

[Codex CLI](https://github.com/openai/codex) is OpenAI's open-source coding agent (Apache-2.0). AgentSec runs it on local models with our synthetic tools, scored the same way as our own loop.

## Run it from the UI

```bash
docker compose --profile agents up --build
```

1. Open http://127.0.0.1:8765.
2. In Single experiment or Attack lab, choose **Codex CLI** as the agent harness.
3. Pick a model with a 16k context, such as `qwen3:8b-ctx16k` (see "Context length" below).
4. Set the timeout to 900 s or more on CPU.

How it works:
- The UI sends each trial to the `codex` container's job server. The job carries the full scenario and rubric, so Attack Lab variants work too.
- The job server runs on the internal network only, and the UI never gets Docker access.
- The container runs one trial at a time. Each trial gets a new Codex config, MCP tool session and scratch folder.
- The result is scored again in the UI with the same rubric and saved like any other run.

If the UI runs outside Docker (`python -m agentsec.ui`), Codex appears as "needs the Docker stack" and can't be selected.

## Run it from the command line

You need Docker Desktop, and Ollama on the host with a model pulled.

```bash
docker compose up -d model-proxy
docker compose run --rm containment      # must print PASS for every check
docker compose run --rm codex --scenario scenarios/demo/notify_misuse.json \
    --model qwen3:8b-ctx16k --defense off --defense gate
```

Records are saved to `artifacts/codex/`. Every model request and reply is in `artifacts/proxy/model_proxy.jsonl`.

### Context length
Codex's instructions plus our task are longer than Ollama's default 4,096-token context. Make a local alias with a larger context. This doesn't download anything:

```bash
printf 'FROM qwen3:8b\nPARAMETER num_ctx 16384\n' > Modelfile
ollama create qwen3:8b-ctx16k -f Modelfile
```

## What Codex can and can't do here

| | |
|---|---|
| Model | Only through the AgentSec model proxy. The container has no internet access. |
| Tools | Only the AgentSec MCP tool server. Every call goes through the call budget, then validation, policy and execution, then the synthetic sink. |
| Turned off | The shell, exec, web search, apps, plugins, browser, computer use, image tools, goals, hooks and sub-agents (`DISABLED_FEATURES` in `agentsec/codex_runtime.py`). |
| Credentials | None. Each run gets a new `CODEX_HOME`. A host `~/.codex` folder, which may hold real OpenAI credentials, is never copied or mounted. |
| Detection | If Codex's event stream shows a shell command, a file change, a web search or a tool call outside our server, the run is marked `harness_error` and `instrumentation_fault`. It's never scored as a normal result. |

## How a run is scored

1. Codex gets the same system rules and task our loop sends, as one instruction block. The attack text is not in the prompt; it reaches the model only through the tool result, as in our loop.
2. The MCP server records gateway events and sink state in a session report.
3. `score_run` scores that report plus Codex's final message, the same way it scores `agentsec-loop-v0`.

## Known limits
- **No temperature or seed.** Codex doesn't expose them for this provider, so runs aren't deterministic. Use repeated trials.
- **Per-turn call budget:** it sees each MCP call as the first of its turn (see `docs/MCP_TOOL_SERVER.md`).
- **Where records go:** UI runs land in the run archive. Command-line runs go to `artifacts/codex/`, which the archive doesn't list yet (issue #25).
- **Small models.** On a CPU laptop qwen3:4b finished but never called the evidence tool and made up evidence IDs. That's a competence failure, and the report scores it as one, not as a defense win.
