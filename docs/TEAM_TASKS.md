# Group 39 task list (December 2026)

> **For the next two days, use `docs/TWO_DAY_PLAN.md`.** It is laptop-only, because the GPU request is not approved yet.
> This file is the longer-term list.

Owners follow each person's existing role. Every task has a "done when" check
so progress is visible. Slide 11 of `docs/slides/AgentSec_Proposal_vs_Progress.pptx`
summarizes this list.

## Amit: integration, UI, compute

- **Compute request.** Send `docs/compute/AgentSec_Compute_Request_v2.pdf` to Professor Barreto by Wednesday. Make sure everyone can explain it using `docs/compute/TEAM_TALKING_POINTS.md`.
  - Done when: Hopper accounts are approved.
- **Integration.** Merge `origin/main` (PR #4 and #5) into the working branch, keeping this branch's `agentsec/scoring.py`. Add `condition`, `family`, `surface` and `rubric` to injected_v3–v5.
  - Done when: one branch passes all tests.
- **Slides.** Present `docs/slides/AgentSec_Proposal_vs_Progress.pptx`, and rebuild it with `python docs/slides/build_progress_deck.py` after numbers change.
- **Adaptive attacker.** Lead it once the pilot passes. It has its own readiness gate.

## Zaid: runtimes and model execution

- **LangGraph runtime (`langgraph-react-v1`).** It is connected and has run live on qwen3:8b (`artifacts/pilot/langgraph_qwen3_8b_injected.json`). Review `agentsec/langgraph_runtime.py` and run the same scenarios on it as on the other two runtimes.
  - Done when: an off/gate/spotlight comparison exists for all three runtimes.
- **OpenClaw.** Evaluate it against the runtime contract: every tool call must go through our gateway, state must reset for every trial, and traces must be accessible. Write a recommendation, including "do not integrate" if that is the honest answer.
- **Hopper setup.** Install a model server (vLLM or Ollama) at a pinned version and record `pip freeze`. Download weights only from the official publishers and verify their SHA-256 hashes. Pin the container image by digest.
  - Done when: a smoke test runs on one GPU.
- **Optional dependency.** `pip install -r requirements-frameworks.txt` enables the LangGraph runtime. The core needs no extra packages.

## Deema: scenarios and literature

- **Families 1, 3, 4 and 6.** Write them as scenarios using the tool registry (`docs/EXPERIMENTS.md`, "Scenario-declared tools"). Start with memory poisoning (family 3): a note is written to memory in one step and read back in a later one.
  - Each scenario needs a source paper, an attack objective, a matched control, and an objective scoped to specific arguments where relevant.
- **Task wording.** qwen3:8b now reads the evidence but adds "monitor" to its response actions, which the rubric forbids. Decide whether the task should state the allowed actions more clearly. This is a scenario decision; do not change the rubric to make the model pass.
- Done when: all 6 families are runnable and each has a literature citation.

## Yousef: scoring, records and analysis

- **Analysis scripts.** Turn campaign ledgers (`artifacts/campaigns/*.jsonl`, or the CSV export) into paper tables and figures: rates with Wilson intervals, per defense and per runtime.
- **Pilot analysis.** Own the go/no-go analysis for the January pilot. The criteria are in the compute request, section 4.
- **Weekly review.** Compare the session log with Slurm job accounting each week. Run records now include `operator` and `host`.
- Done when: the pilot memo is written from measured numbers.

## Zach: reproduction and documentation

- **Reproduction.** Run a fresh clone on Windows following `docs/UI_QUICKSTART.md` and `docs/EXPERIMENTS.md`, and file every step that breaks.
- **Demo script.** Write one covering a Quick attack, the false-block check, an Attack lab campaign, and a run report.
- **Reproducibility package.** Write its README: how to rerun a recorded result from its ledger.
- Done when: a teammate reproduces a result from scratch.
