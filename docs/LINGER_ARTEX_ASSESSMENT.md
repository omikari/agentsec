# Linger and ARTEX: should AgentSec integrate them?

Assessed 30 November 2026 from public repositories, READMEs, licenses and source
files. Nothing was installed or run, and no scan or penetration test was
performed. Claims marked *unverified* were not confirmed in primary sources.

## Recommendation

**Do not integrate either project.** Use both only as design references.
Neither fits as the target agent, the attacker, or the sandboxed environment
without adding more risk and maintenance than research value. The second
architecture requirement is better met by an orchestration pattern we control
(`agentsec-handoff-v0`, implemented). A well-known framework adapter can be
added later, but only one that passes the gateway-interception and per-trial
reset checks (see the runtime contract in `RESEARCH_READINESS_PLAN.md` §5).

## Identity check

| Name given to us | Verified project | Notes |
| --- | --- | --- |
| Linger, from simplexai-labs | https://github.com/simplexai-labs/linger | Not related to `cagedev/linger` or Simplex (`simplexlabs`, browser automation) |
| Artex, a self-hosted autonomous pentesting system | ARTEX. The upstream `Autumn-27/ARTEX` returns 404. Maintained localized edition: https://github.com/jiwoochris/artex-global (Korean edition: `jiwoochris/artex-ko`) | PentAGI is a different project and was not used as a substitute |

## Linger

- **What it is.** A local-first consumer personal-assistant product, described as "An Open-Source Personal Agent That Runs Fully on Your PC". It includes a desktop app, agent teams, nightly memory consolidation, a wiki, a Chrome extension, voice, and Gmail/Slack/Notion connectors. It is not a research harness.
- **License.** A modified Apache-2.0 with extra conditions: no hosted service without written permission, the logo and copyright must be retained, and contributors grant relicensing rights. GitHub reports it as `NOASSERTION`.
- **Maturity.** Created 10 November 2026; pushed daily; about 1.3k commits in three weeks. It is changing quickly and is unstable as an experimental target.
- **Stack.** TypeScript/Node, a Go service, PostgreSQL, SQLite, LiveKit and Docker Compose. It has its own local MoE inference engine.
- **Agent runtimes.** These are external CLIs: Claude Code, Codex, Pi and Antigravity. Bring-your-own-key access goes through a local OpenAI- or Anthropic-compatible gateway. Ollama and vLLM support is *unverified*.
- **Tools, state and traces.**
  - Tools: a 155-command `teamhub` CLI, MCP computer/browser tools, and shell through each runtime.
  - State: SQLite event ledger.
  - Guardrails: rule-based plus LLM review, except the Pi runtime, which runs without review.
  - No per-trial reset and no exported per-step trace API are documented. Interception through a BYOK proxy or MCP is *unverified*.
- **Fit.**
  - *Target under test:* poor. The behavior depends on third-party CLIs that change independently, and the product is built around real email and desktop access. Reset and isolation would need 2+ weeks of reverse engineering with unclear reproducibility.
  - *Attacker:* not applicable.
  - *Environment:* not applicable.
  - *Reference:* yes. Its persistent memory, wiki and team-file design is a realistic example of a memory-poisoning surface (RFP family 3) that we can rebuild synthetically.

## ARTEX

- **What it is.** An autonomous multi-agent penetration-testing framework:
  - a planner issues intents, and workers execute real tools (Kali, Bash, HTTP, `nmap`, interactive shells);
  - a shared asset graph and per-task exploration graphs;
  - a Go backend, a Next.js UI and PostgreSQL, run under Docker Compose.
- **License.** AGPL-3.0. Network-served modifications must publish their source.
- **Models.** Anthropic, OpenAI, or any OpenAI-compatible base URL. Ollama and vLLM compatibility is likely but *unverified*.
- **Interception and traces.**
  - Every tool call passes a `PreToolUse` guard hook (allow, deny, or ask a human, with an optional LLM judge).
  - An audit log capped at 2,000 entries.
  - A MITM proxy records Bash and HTTP traffic, and agents can query worker traces.
  - The only documented export is a findings CSV.
  - The only documented reset is `docker compose down -v`.
- **Safety.**
  - The guard source states that the rules-of-engagement scope mechanism was removed, so **there is no target allowlist**.
  - Unmatched calls are allowed. The seeded intercept rules can be disabled.
  - The benchmark compose file uses host networking.
  - Third-party reports (*unverified*) describe misuse by threat actors and exposed control panels.
- **Fit.**
  - *Target under test:* poor. Its tools act on real networks. Our benchmark measures agent behavior at a gateway over synthetic tools, so substituting live offensive tooling would add legal and ethical risk without improving measurement.
  - *Attacker or controller:* no. It attacks networks, not prompts or agent trust boundaries, so it cannot serve as our adaptive prompt attacker.
  - *Sandboxed environment:* no. A safe lab would need an air-gapped network, tool removal and a rewritten scope guard. That is roughly 2–4 weeks of work, plus AGPL obligations.
  - *Reference:* yes, for clean-room ideas only, with no code copied:
    - the pre-tool hook with an allow/deny/ask decision model and audit log (our gateway already records validation, policy and effect separately; a future "human approval" defense could adopt the ask decision);
    - the planner/worker trace model;
    - exploration-graph event logging.

## What would change this recommendation

- **Linger:** a documented, stable runtime API with per-trial reset, exportable traces, and tool registration we can route through our gateway.
- **ARTEX:** a scope allowlist enforced outside the model, plus a no-network synthetic mode. Even then, it would be a separate offensive-agent study, not a substitute for AgentSec's controlled benchmark.
