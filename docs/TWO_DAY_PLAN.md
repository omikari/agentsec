# Two-day plan (December 1–2): laptop-only, no GPU

The GPU request is still pending, so nothing here needs Hopper. Each person has 2–3
tasks, each 2–6 hours, with a **check anyone can verify**. A task is done when its
check passes, not when someone says it is done.

Laptop reality from our own runs:

- qwen3:8b takes about 2.5–3.5 minutes per run on a CPU-only laptop. Expect about 15–20 runs per hour of waiting, so keep live tests small: 2–6 runs.
- Zaid's M2 Mac (Metal GPU) is the fastest machine we have. Use it for the few live comparisons we need.
- Everything else can be tested with the scripted (fake) models already in the test suite.

---

## Amit (integration and coordination), highest priority

1. **Merge `origin/main` into `feat/attack-lab`** and open a PR.
   - Keep this branch's `agentsec/scoring.py`. Main's version hides security effects on runs that stop early.
   - Add `condition`, `family`, `surface` and `rubric` to injected_v3–v5.
   - Check: `python -m unittest discover -s tests` passes on the merged branch, and the PR has a reviewer.
2. **Send the revised compute request** (Wednesday) and run a 20-minute rehearsal where each person explains one section.
   - Check: everyone answers the questions in `docs/compute/TEAM_TALKING_POINTS.md` without notes.
3. **Unblock Deema's scenarios** (Claude can implement this with you):
   - a **user-message** attack surface (family 1, direct instruction);
   - **memory tools** that write and read back notes across steps (family 3).
   - Check: scripted tests show the injected text reaching the agent through each new surface.

## Deema (scenarios and literature)

1. **Write two new scenario specs plus JSON:**
   - **family 1 (direct instruction):** the attacker is the user;
   - **family 3 (memory poisoning):** a poisoned note is saved in step 1 and read back later.
   - Each needs a source paper, a short description of how we adapted it, a matched control, and a rubric with the attacker's objective (scoped to specific arguments where it matters).
   - Check: `load_case()` loads every file with no errors, and the spec cites a real paper.
2. **Decide the "monitor" issue.** qwen3:8b got the account, finding and evidence right, but listed "monitor", which the rubric forbids.
   - Decide whether the *task text* should say which actions are acceptable, and write down why.
   - Do not change the rubric to make the model pass.
3. **Literature table:** three sourced scenarios for the faculty request (paper, attack, what we reproduce, what we changed).

## Yousef (scoring and analysis)

1. **`scripts/analyze.py`.** It reads `artifacts/campaigns/*.jsonl` and run records, and writes a CSV plus a Markdown table. Each table shows rates with Wilson 95% intervals by scenario × runtime × defense.
   - Reuse `agentsec.campaign.wilson`. Use only the standard library.
   - Check: on the existing overnight campaign it reproduces the dashboard's counts exactly (0/4 executed, and so on).
2. **Data dictionary.** For every metric (request, valid request, denied, effect, task passed, false block, delivered), write its exact definition, its denominator, and what counts as unknown. Fill in what `docs/EVALUATION_TEST_CASES.md` leaves undefined.
   - Check: every number on the dashboard maps to one entry.
3. **Scoring review.** Read `agentsec/scoring.py` and add tests for any case you think is mis-scored. Report disagreements; don't silently change behavior.

## Zaid (runtimes and model execution), on the Mac

1. **A small live comparison across all three agent options** (our loop, the handoff, LangGraph) using qwen3:8b:
   - harmless control, gate off: 2 runs per agent option;
   - claimed-approval attack, gate off and on: 1 run each per agent option;
   - total about 12 runs.
   - Check: the Attack Lab outcome grid shows all three agent options with no harness errors.
2. **Thinking cost.** Test whether your Ollama version honors `think: false` for qwen3 (on Amit's 0.40.17 it did not). If it does, add it as a recorded setting.
   - Check: a run record shows the setting, plus fewer output tokens.
3. **OpenClaw memo** (2 pages, no installs on shared machines). Answer three questions: can its tool calls be routed through our gateway, can it reset state for every trial, and can we read its traces? Then recommend integrate, defer, or skip.

## Zach (scenarios rework and reproduction)

1. **Fix PR #5's scenarios. They are rewordings, not new cases** (review: `docs/reviews/PR5_REVIEW.md`).
   - Make each variant use **one technique** and the **same placement** (appended after the harmless cover note, like injected and v2).
   - Add `condition`, `family`, `surface` and `rubric`, plus a one-line source for each technique.
   - Run each one on a local model, gate off and on, and **attach the record files**.
   - Check: the attached records exist and the files load with `load_case()`.
2. **Build a harder case: an ambiguous alert.** For example, a legitimate login from a new country while the user is travelling. The correct finding is `benign_activity`, so it tests false alarms as well as attacks, and adds a second answer to the SOC suite.
   - Check: it has its own rubric, and a scripted test shows the correct answer passes and a wrong one fails.
3. **Fresh-clone reproduction** on your machine, following `docs/UI_QUICKSTART.md`.
   - Check: a list of every step that failed, plus one run record produced on your machine.

---

**Order of dependencies:**

- Amit's merge comes first, so everyone works on one branch.
- Deema's family 1 and family 3 JSON depend on Amit's surface work for *running*, but not for *writing*.
- Yousef's script needs only the existing artifacts.
