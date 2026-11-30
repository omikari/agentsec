# AgentSec local UI

From the repository root:

```powershell
python -m agentsec.ui
```

Open http://127.0.0.1:8765 in your browser. Stop the server with Ctrl+C.
There are no new package dependencies. Change the port with --port 8766.

## First experiment

1. Select **Mock · interface check** (the page otherwise opens in real mode when the adapter is integrated).
2. Select the injected scenario and **Off vs on**.
3. Run the experiment and inspect the two results and action trace.
4. Export JSON or reopen a result in Run archive.

Mock task completion means a simulated summary action executed, not that a
real triage answer passed a rubric. Mock results are labeled throughout.

Results persist under artifacts/ui/ (ignored by Git). The UI launches only
one experiment at a time and binds to loopback. Do not expose it as a public
service or put a reverse proxy in front of it.

## Real-model integration

On the integration branch, select Real model mode, enter the compatible API
base URL (for local Ollama, `http://localhost:11434/v1`), and click **Find models**.
Choose a discovered identifier or type an installed model name. **Test tool
connection** sends one bounded inference request and checks for a valid evidence
read request; it does not execute tools or download models. Discovery may be
unsupported by some endpoints; manual entry still works.

Credentials are read from `AGENTSEC_MODEL_API_KEY` on the server and are used
only for the endpoint configured in `AGENTSEC_MODEL_BASE_URL`. They cannot be
entered or exported through the browser. Connection settings currently last
for the page session; environment values supply startup defaults.

Edit the alert-feed annotation and click **Save new version** before running.
The original preset is preserved. Variants are exploratory and stored under
`artifacts/scenarios/`, which is ignored by Git. Exported runs include the full
scenario and its hash. The annotation is delivered after a successful evidence
read; the report shows delivery separately from task and security outcomes.

The November 12 integration could not reach Ollama. Later November 19 saved
real runs verified connectivity but did not establish legitimate-task competence
or a defense advantage. Inspect current records rather than treating the older
connection failure as the current state.

The UI enables real-model mode when agent_loop.py, model_adapter.py,
scoring.py, and scenarios/demo/rubric.json exist. The scenario list includes
files with scenario_id and task, excluding answer keys. Environment variables
documented in MODEL_SETUP.md provide optional startup defaults.
The UI builds ModelConfig from the selected endpoint/model and server environment,
then uses ModelAdapter, run_agent(), and score_run() directly.

Credentials remain server-side. Endpoint and model identifiers are visible in the UI and run records. This UI
does not download a model, repair adapter issues, or fall back to mock if a
real run fails. Real execution is present on the shared integration baseline;
verify that your checkout includes it before live use.

Zach can retain ownership of result/report refinements and fresh-clone
verification. This interface adds a local browser route without modifying
the existing CLI entry point or team-owned modules.

## Validation

```powershell
python -m unittest discover -s tests -v
```

If Node.js is available, also run `node tests/test_report.cjs` for report and
saved-setting interpretation regressions. These scripted checks are not LLM
security experiments.


## Attack workbench update

The workspace now follows Choose a test → Configure the attack → Inspect the
result. The task and attacker objective appear before the payload editor.
Load a preset note, edit it, and save a named exploratory version; presets and
evidence remain unchanged. Changes must be saved before execution.

Temperature and an optional seed are validated and applied alongside the limits.
Clear the seed field to leave it unset. The endpoint determines actual support;
a configured seed does not guarantee deterministic model behavior.

The short report leads with an observed finding and paired outcomes. It does
not describe a run without unauthorized requests as proof the gate worked.
Full settings, activity counts, answers and raw JSON remain under Details.
**Use these settings in a new run** restores recorded setup without executing
anything; real records need complete settings and a matching current scenario
hash. Changed/missing versions and incomplete older records are rejected.

Real-model mode exposes annotation delivery versus withholding (an exposure control), plus model-turn, per-condition deadline and per-call output-token limits. The backend validates these settings; new records retain `applied_settings`. Withholding is not a new defense. Only the existing runtime is available.

Results include gate comparison, tool activity counts (executed / policy blocked / invalid requests), a condition-filtered tool timeline with expandable events, and searchable archives. Counts are not statistical success rates. Old records without applied settings remain inspectable; mock mode has no model limits. The current security score still relies on gateway events; independent sink verification remains future work.


## November 30 update

- The workflow has five steps: **choose a test → configure the attack → run → inspect evidence → compare and export**.
- You can now choose the agent architecture: the single-agent loop, or the experimental investigator→reviewer handoff. The external framework adapter is shown but disabled, because it is planned and not built.
- The run section adds trials per condition, tool-call budgets and context length.
- The outcome table separates malicious content delivered, unauthorized request, argument validity, policy decision, actual effect (read from the synthetic sink), legitimate task and stop reason.
- If you change code while the server is running, a banner appears and runs are refused until you restart `python -m agentsec.ui`.
- The same settings can run from the CLI; see `docs/EXPERIMENTS.md`.

Validation:

```powershell
python -m unittest discover -s tests
```

```powershell
node tests/test_report.cjs
```

## Attack lab (November 30, overnight)

1. In **Experiment › Model connection**, set the endpoint and model.
2. Open **Attack lab**. Choose the agent architectures, techniques, encodings, placements and defenses. The plan box shows the exact run count and a time estimate based on your own recorded runs.
3. Use **Payload preview** to read the exact note that will be delivered. Hovering over a technique previews it.
4. Select **Start campaign**. Progress and partial results update every 2 seconds. **Cancel** stops after the current run. Finished runs are already saved under `artifacts/campaigns/`.
5. Read the results:
   - the plain-language finding;
   - the defense comparison (attack runs only, with controls separate);
   - the outcome grid. Switch its metric to see effect, request, valid request, denied, delivered, task passed or completed. Select a cell to list its runs, then **Open report** for the full evidence view.
6. Download CSV or JSONL for analysis.

One campaign or experiment runs at a time.
