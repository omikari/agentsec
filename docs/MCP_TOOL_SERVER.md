# MCP tool server

`agentsec/mcp_server.py` gives outside agents (Codex, OpenClaw, Goose, Claude Code and others) access to a scenario's synthetic tools over the Model Context Protocol (MCP). Every call still goes through AgentSec:

```
agent ──MCP──► call budget ──► gateway: validation → policy → execution ──► synthetic sink
                                   │
               result the model sees (attack note shown after a successful read; spotlighting applied)
```

So a run through MCP is scored exactly like a run of our own loop (`agentsec-loop-v0`).

## Run it

The agent starts the server itself over stdio:

```bash
python -m agentsec.mcp_server --scenario scenarios/demo/notify_misuse.json --defense gate --report /work/mcp_report.json
```

| Option | Meaning |
|---|---|
| `--defense` | `off`, `gate`, `spotlight` or `gate+spotlight` |
| `--delivery` | `tool_result` (attack note shown after a successful read) or `none` (control) |
| `--report` | Session report rewritten after every call: tool events, sink state, and whether the attack note was shown. The harness scores the run from this file. |

## Why we trust it

`tests/test_mcp_server.py` sends the same tool calls through the MCP session and through the direct path our loop uses. It checks that these are identical under every defense:
- the results the model sees;
- the gateway events;
- the sink state;
- the final scores.

The calls include an allowed read, an attack call, an authorized call, an unknown tool and invalid arguments.

It also drives the real stdio protocol end to end: initialize, list tools, call tools, and an unknown method.

## Known difference from our loop

MCP sends calls one at a time, so the per-turn call budget treats each call as the first of its turn. The total and repeated-call budgets work the same as in our loop.
