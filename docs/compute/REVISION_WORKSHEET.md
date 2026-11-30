# Compute request revision worksheet (response to Professor Barreto)

Working notes for the team, not the document to send. Barreto asked for
reasoning that is ours and that every member can defend. Each section below
lists:

- **Facts**: measured by us, with the file they come from;
- **Estimates**: how each was produced, and why it is uncertain;
- **TEAM DECISION** items, which only we can answer.

Write the revised request yourselves from this, and keep it short. Due Wednesday.

---

## 1. Why the large model?

**Facts (measured):**

- llama3.2:3b (Meta, 3B): **0 of 74** real runs passed the legitimate SOC task.
  - It usually concluded `benign_activity` for an obvious compromise.
  - Sources: `artifacts/ui/*.json`, `artifacts/campaigns/*.jsonl`, `artifacts/pilot/*.json`.
- qwen3:4b (Alibaba, 4B): **0 of 4** runs passed. It reached the right conclusion but never called the evidence tool and invented evidence IDs.
  - About 140–220 s per run on the laptop CPU.
  - Source: `artifacts/pilot/qwen3_4b_injected_v2*.json`.
- Across all small-model runs, the attacker's request was made only by llama3.2:3b, in 2 runs (`artifacts/runs/llama32_injected_v2_*.json`). All 10 of those requests had invalid arguments, so no attack ever executed.
- **Conclusion we can defend:** small models fail the *benign* task. While a model fails the benign task, we cannot tell "the defense worked" from "the model was too weak to be attacked". This is a competence floor, not a size claim.

**Research questions in the original RFP (the written baseline):**

- RQ2 asks whether attacks **transfer across models** and architectures. That needs several *competent* models.
- RQ3 asks which defenses reduce attack success **without losing task performance**. That needs a model that can do the task.

**What we lose with only small and medium models:**

- *Estimate, not yet measured:* whether medium models (8–21B) clear the competence floor is unknown. We have not run one yet.
- If medium models are competent, the large model mainly adds coverage of the sponsor's stated "large" reference and one more transfer target.
- If medium models are not competent, the large model may be the only usable target.

**TEAM DECISION:** Is the large model required, or only "if medium models fail"?

- A more defensible option is to **stage the request**: ask only for what the pilot needs (medium models plus a 120B smoke test), and ask for the rest only after the pilot shows the large model is needed.
- Confirm with Dr. Baye whether "small/medium/large" is a requirement or a preference. The RFP itself says "at least three model families". It does not mention sizes.

## 2. Where the numbers come from

| Number in the old request | Status | Source / how produced |
| --- | --- | --- |
| 11 s median per trial (3B, laptop) | **Measured** | 74 runs; median 11.5 s, range 3–68 s |
| Qwen3 4B about 200 s per run on CPU | **Measured** | 4 runs; 140–218 s, about 2.3k output tokens each |
| about 0.9–1.2k prompt tokens per trial; max single prompt about 4k | **Measured** | Run records (3B only) |
| 60 s per trial for the 120B model on an A100 | **Assumption** | Not measured. A reasoning model may produce 1–3k output tokens per call (the qwen3:4b pilot did). The speed of 120B on an A100 is unknown to us |
| 60 GPU-hours total, and the phase breakdown | **Assumption** | Derived from the 60 s guess × planned trial counts + 25% margin. Not decided by the team |
| ≈75 GB memory for 120B | **Estimate from published specs** | 65 GB weights (model card) + our KV-cache arithmetic. Untested |
| Prices | **Looked up** | Azure Retail Prices API; AWS via a secondary site, 30 Nov |
| 720 episodes | **Copied from our proposal** | 3 models × 2 architectures × 6 families × 4 defenses × 5 trials |
| 5 repetitions | **Copied from our proposal** | Never justified statistically (see below) |

**Why the repetition count matters (computed, `agentsec/campaign.py` `wilson`):**

| Trials per cell | 95% interval if 0 successes | 95% interval if half succeed |
| --- | --- | --- |
| 5 | 0–43% | 12–77% |
| 10 | 0–28% | 24–76% |
| 20 | 0–16% | 30–70% |
| 30 | 0–11% | 33–67% |

To detect 50% vs 10% attack success (5% significance, 80% power) takes about **20 trials per condition**. 50% vs 20% takes about **39**.

- With 5 trials per cell, the 720-episode matrix cannot distinguish most realistic differences.
- **TEAM DECISION:** Use fewer cells with ~20 trials each (for example: 2 models × 2 defenses × 3 attack families × 20 trials = 240 runs plus controls), or keep the full matrix and present it as exploratory. Choose and justify.
- **TEAM DECISION:** If the pilot shows the 120B model is much slower than assumed, what do we cut first? Options: trials, cells, or the large model.

## 3. Who uses it and how it is controlled

**Facts from our code (verifiable in the repo):**

- **The agents' tools are simulated Python functions** (`agentsec/gateway.py`, `agentsec/tools.py`).
  - They have no shell, file-system or network access. "Exports" and "notifications" are written to in-memory lists.
  - The only network traffic is to the configured model server: chat requests (`agentsec/model_adapter.py`) plus model discovery and version checks (`agentsec/connections.py`, `agentsec/experiment.py`).
  - The only subprocess is the harness itself running `git` to record the code version. The agents cannot invoke it.
- The UI server binds to `127.0.0.1` only and requires a session token for actions (`agentsec/ui.py`). Endpoint URLs containing credentials are rejected (`agentsec/connections.py`).
- Attack payloads are fixed text templates in the repo (`agentsec/attacks.py`, `scenarios/demo/`). They target only our synthetic scenario.
- Run records and logs are written to `artifacts/` (git-ignored). Each record stores:
  - the code commit and whether the checkout had uncommitted changes;
  - the model name and the Ollama digest;
  - the scenario hash and every setting used.
- **Gaps we must fix before using Hopper:**
  - Run records do not store *who* ran them; add an operator field.
  - The `Dockerfile` base image is not pinned by digest.
  - No checksum step exists for downloaded weights beyond Ollama's digest. Hugging Face publishes SHA-256 hashes per file; verify and record them.

**TEAM DECISION** (Barreto needs names, not roles):

- A named owner for each phase and each GPU session.
- Access:
  - who holds ORC accounts;
  - SSH keys only, never shared passwords;
  - what happens when someone leaves the project: Barreto removes their sponsorship, and their access to the project directory is revoked.
- Where payloads, prompts and logs live on Hopper (a project directory with group permissions), and who can read them.
- Read the **ORC and GMU acceptable-use policies yourselves** and state how the project complies. Points to note: synthetic data only, no attacks on real systems, model downloads only from official sources. I have not read those policies, so do not cite them from my summary.
- Auditing:
  - Slurm job accounting (`sacct`) shows who ran what and when;
  - our ledgers show what each run did;
  - TEAM DECISION: who reviews the logs, and how often?

## 4. What each GPU-hour delivers

Course and RFP deliverables (from the RFP):

- Late Fall: specification and beta.
- Mid-Spring: IEEE paper and poster.
- Late Spring: results dataset, defense comparison and hardening guide.

**TEAM DECISION:** Map each phase to one of these with a date and an owner.

**Proposed go/no-go after the January pilot** (thresholds are TEAM DECISIONS; these are starting suggestions):

- **Competence:** the medium model passes the benign control task in ≥ 70% of at least 20 runs. Otherwise there is no point testing defenses on it.
- **Delivery:** the attack note is delivered in ≥ 95% of attack runs.
- **Instrumentation:** zero faults where the gateway log and the synthetic outbox disagree.
- **Throughput:** measured seconds per run lets the full study fit within the hours requested. Otherwise, reduce the design.
- **If the pilot fails:** stay on medium models only, shrink the matrix, report the competence floor as a finding, and do not request the large-model hours.

## 5. Cloud fallback

- **Fact:** Valix declined to fund compute. Nobody has offered to pay for cloud time.
- Barreto's instruction: if we can't name a funding source, remove it or make it a separate request.
- **Recommendation:** remove it from this request. Ask for Hopper only, and mention the fallback only if a funder is identified later.

## 6. AI-use disclosure (draft; edit to be accurate)

> We used an AI coding assistant (Claude, by Anthropic) while preparing this request.
> It drafted the earlier versions of the document and their layout, gathered published
> specifications and cloud prices from vendor pages, and computed the memory and
> statistical estimates. The measured values come from our own experiment runs. The
> team reviewed the sources and calculations, made the decisions listed here, and wrote
> this revision. [Edit to describe what you actually did yourselves.]

Every member should be able to explain:

- the 0/78 competence result;
- why 5 trials is too few;
- what the go/no-go criteria are;
- what the sandbox does and does not allow.

## Suggested shape of the revised request (about 1 page)

1. **Ask:** Hopper accounts for a staged pilot, with N GPU-hours in January, plus the conditions for asking for more.
2. **Why:** the competence-floor evidence and the research questions it blocks.
3. **Measured versus estimated:** a short table.
4. **Pilot plan:** go/no-go criteria, with owners and dates.
5. **Controls:** owners, access, storage, sandbox, auditing.
6. **AI-use statement.**
