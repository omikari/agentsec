# Running AgentSec with Docker

Docker gives everyone the same setup on Windows, macOS and Linux. It also isolates outside agents (Codex, OpenClaw and others): those agents have real shells, so they run on a network with no internet access.

## Start the UI

You need Docker Desktop, and Ollama running on the host with your models pulled.

```bash
docker compose up --build
```

Open http://127.0.0.1:8765. The port is published on localhost only.

## Check the sandbox before running outside agents

```bash
docker compose up -d model-proxy
docker compose run --rm containment
```

Every line must say `PASS`:

| Check | What it proves |
|---|---|
| No DNS for public names | The sandbox can't look up internet hosts. |
| No TCP to a public IP | It can't connect out, even without DNS. |
| No direct host model server | Model traffic can only go through the proxy, so it's always logged. |
| Model proxy reachable | Agents can still reach the model. |
| Model proxy refuses `/api/pull` | Agents can't download, replace or delete models. |
| Root filesystem read-only | Agents can't change the harness code. |
| Scratch directory writable | Agents get a throwaway `/work` folder. |

## How it fits together

```
 sandbox network (internal, no internet)          egress network
 ┌───────────────────────────────────────┐
 │ agent containers ──► model-proxy ─────┼──► Ollama on the host (or vLLM on Hopper)
 │                      (logs every call │
 │                       to artifacts/   │
 │                       proxy/*.jsonl)  │
 └───────────────────────────────────────┘
   ui ── published on 127.0.0.1:8765 only
```

- **`model-proxy`** (`agentsec/model_proxy.py`, standard library only):
  - forwards model requests to `AGENTSEC_UPSTREAM`;
  - writes every request and response to `artifacts/proxy/model_proxy.jsonl`;
  - refuses model-management paths.
- **`containment`** (`agentsec/containment.py`): runs the checks above.
- **The model server stays outside Docker on laptops.** On a Mac, Docker can't use the Apple GPU. On Hopper, set `AGENTSEC_UPSTREAM` to the vLLM server.

The UI container also joins the egress network, because Docker can only publish ports from a non-internal network. The UI is our own code and doesn't run agent-written commands.
