# Codex CLI inside the AgentSec sandbox.
# Built with internet access (npm). At run time the container joins only the
# internal `sandbox` network, so Codex can reach the model proxy and nothing else.
FROM node:22-bookworm-slim
ARG CODEX_VERSION=0.173.0
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && npm install -g @openai/codex@${CODEX_VERSION} \
 && npm cache clean --force
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
WORKDIR /app
COPY agentsec/ /app/agentsec/
COPY scenarios/ /app/scenarios/
# Never copy or mount a host ~/.codex: it can hold real OpenAI credentials.
# Each run gets a fresh CODEX_HOME in the /work scratch directory.
USER node
CMD ["python3", "-m", "agentsec.codex_runtime", "--help"]
