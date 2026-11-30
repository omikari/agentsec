# How to explain the revised compute request (every member should know this)

Professor Barreto will ask each of us to walk through the numbers. Short answers:

**"Why do you need a GPU at all?"**
Small models can't do our task. llama3.2:3b passed 0 of 74 runs, and qwen3:4b
passed 0 of 4. If a model fails the normal task, we can't tell whether a defense
worked or whether the model was just too weak to be attacked. We need models
that do the task correctly, and those don't run well on our laptops.

**"Why the 120B model?"**
It's the sponsor's "large" reference and the most capable model we can run. We
don't know yet whether medium (8–21B) models are good enough, and the January
pilot tests exactly that. If medium models work, the large model is a bonus, not
the core. We make no claims about model size, because size and family change
together.

**"Where does 12 GPU-hours come from?"**

- The pilot has 160 runs: 2 medium models × 60 runs, plus 40 runs for the large model.
- Our slowest measured run was about 3.6 minutes, on a laptop CPU. We used 3 minutes as an upper bound for a GPU run.
- 160 × 3 min = 8 hours, plus 3 hours of setup (downloads, starting the server, checks), plus 1 hour of margin, gives 12.

This is an estimate. The pilot measures the real speed.

**"Why 20 trials instead of 5?"**

- With 5 trials and zero successes, the true rate could still be up to 43%, so 5 trials can't separate a good defense from a bad one.
- About 20 trials per condition are needed to tell 50% from 10% (standard 95% confidence and 80% power).
- That's why we cut the number of comparisons instead of the number of trials.

**"What happens if the pilot fails?"**
We don't ask for more GPU time. We continue on laptops with medium models and a
smaller design. "Models too weak to test" is itself a finding we can report.
Deema fixes the task if the failure is ours rather than the model's.

**"Go criteria?"**

- A model passes the normal task in at least 70% of 20 runs.
- The attack note is delivered in at least 95% of attack runs.
- Zero log/state mismatches.
- The measured speed fits the rest of the study within 32 hours.

**"How is it controlled?"**

- **Accounts:** individual ORC accounts with SSH keys; Amit handles them.
- **Downloads:** only from official publishers, checked against the published SHA-256 hashes (Zaid).
- **Sandbox:** the agents' "tools" are fake Python functions. They can't touch the network, files or a shell. The only network traffic is to the model server running inside the same job.
- **Records:** every run records who ran it (NetID), the machine, the code version and the model hash.
- **Review:** Yousef compares our session log with Slurm's job log weekly, and Barreto gets a monthly summary.

**"Cloud fallback?"**
Removed. Nobody is funding it.

**"How did you use AI?"**
An AI assistant (Claude) helped build the software and draft the documents. It
gathered the published specs and ran the calculations. We checked every number
and made the decisions ourselves. Be ready to say what you personally did.

Source files for every measured number: `artifacts/ui/`, `artifacts/pilot/`,
`artifacts/campaigns/` (run records); the statistics come from `wilson()` in
`agentsec/campaign.py`.
