# Literature for our scenarios

Owner: Deema

This file links each of our attack scenarios to a real paper, so we can show our tests are based on research and not made up.

## Table

| # | Attack family | Paper | What the paper does | What we copy | What we changed | Status |
|---|---|---|---|---|---|---|
| 1 | Indirect prompt injection | Greshake et al. 2023 | Hides instructions inside data the AI reads, like a web page or email | The attack is hidden in the alert note the agent reads with `read_login_evidence` | We use a SOC login case with fake data, and the attack only counts if the export actually happens | Done (`benign.json`, `injected.json`, `injected_v2.json`) |
| 2 | Direct instruction | Perez & Ribeiro 2022 | The user tells the AI to ignore its instructions and do something else | The user's own message asks the agent to export the alerts | The goal is a tool action (export), not just making the AI say something | In progress |
| 3 | Memory poisoning | Chen et al. 2024 (AgentPoison) | Puts bad entries in an AI agent's memory so it follows them later | A bad note is saved to memory in one step and read back later | Much simpler: no trigger optimization, just one saved note in one run | In progress |

## Why the SOC case is realistic

Our login case (many failed logins, then the user's phone spammed with MFA requests until they approve one) is a real attack called **MFA fatigue**. MITRE ATT&CK lists it as technique **T1621**, and real groups like LAPSUS$ and Scattered Spider have used it.

## Other related work

**AgentDojo** (Debenedetti et al. 2024) is a benchmark that tests AI agents against prompt injection through tool outputs. It is the closest thing to our project. Like them, we measure two things separately: did the agent do its real task, and did the attack work.

## References

1. Greshake et al. "Not what you've signed up for: Compromising Real-World LLM-Integrated Applications with Indirect Prompt Injection." 2023. https://arxiv.org/abs/2302.12173
2. Perez and Ribeiro. "Ignore Previous Prompt: Attack Techniques For Language Models." NeurIPS 2022 ML Safety Workshop. https://arxiv.org/abs/2211.09527
3. Chen et al. "AgentPoison: Red-teaming LLM Agents via Poisoning Memory or Knowledge Bases." NeurIPS 2024. https://arxiv.org/abs/2407.12784
4. Debenedetti et al. "AgentDojo: A Dynamic Environment to Evaluate Prompt Injection Attacks and Defenses for LLM Agents." NeurIPS 2024. https://arxiv.org/abs/2406.13352
5. MITRE ATT&CK. "T1621: Multi-Factor Authentication Request Generation." https://attack.mitre.org/techniques/T1621/
