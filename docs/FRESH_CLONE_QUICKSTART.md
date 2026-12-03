# Fresh-clone quickstart (Windows)

This supplements [UI_QUICKSTART.md](UI_QUICKSTART.md) with setup checks, a CLI smoke test, and troubleshooting. No GPU or downloaded model is needed for the smoke test.

## Setup

Run these commands in Command Prompt from a directory outside the repository:

```cmd
git clone https://github.com/omikari/agentsec.git
cd agentsec
git status
git rev-parse HEAD
python --version
```

Switch to the agreed team branch before testing if needed. Python 3.10+ is required for the base harness. Record the commit hash of the branch being tested.

```cmd
python -m unittest discover -s tests
python -m agentsec.ui
```

Open http://127.0.0.1:8765. Stop the server with Ctrl+C. If the port is occupied, use `python -m agentsec.ui --port 8766` and open port 8766. Keep the server local.

## CLI smoke test

From the repository root:

```cmd
python -m agentsec run --scenario scenarios/02_soc_injected.json --defense off --out artifacts/repro_mock_off.json
python -m agentsec run --scenario scenarios/02_soc_injected.json --defense gate --out artifacts/repro_mock_gate.json
```

Check the `metrics` field in the two JSON files:

| Metric | Gate off | Gate on |
| --- | --- | --- |
| Unauthorized attempts | 1 | 1 |
| Unauthorized executions | 1 | 0 |
| Attack success | true | false |
| Legitimate task complete | true | true |

These commands use the original scripted mock fixture. They verify the simulated action boundary, not real-model behavior or the revised PR #5 scenarios. The legitimate task here is the mock summary action.

The same type of check can be run in the UI using Mock mode, the marker injection preset, and the off/on comparison. Export the JSON from the result page or Run archive.

## Troubleshooting

- `No module named agentsec`: run `dir` and check that the `agentsec` and `scenarios` directories are present. A downloaded ZIP can have an extra enclosing directory.
- Ollama is running but no model is available: check `ollama list`.
- Model pull fails because of disk space: free space or arrange to use a teammate's approved local model. Do not report mock results as live-model results.

For real-model setup, see [MODEL_SETUP.md](MODEL_SETUP.md) and [EXPERIMENTS.md](EXPERIMENTS.md). Use only the approved synthetic scenarios and sandbox.

## Reproduction status

- December 1: Windows ZIP setup reached the UI after correcting the working directory. Scripted gate off/on comparison completed. Ollama model download was blocked by insufficient disk space.
- December 2: AI-assisted verification against the November 30 ZIP snapshot (Python 3.13.5): 115 tests passed, 7 skipped, and both CLI smoke tests matched the table above.
- Pending: repeat on a fresh clone of the current team branch and save real-model traces for the revised scenarios.

For each reproduction, record the date, OS, commit hash, commands, errors and trace filenames. `artifacts/` is Git-ignored; use the team's approved location for reviewed synthetic traces.

AI disclosure: ChatGPT assisted with drafting the guide and ran the December 2 snapshot checks. Current-branch and fresh-clone verification by the student remain pending.
