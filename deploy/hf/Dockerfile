# syntax=docker/dockerfile:1
# One container for a public demo (Hugging Face Spaces, Docker SDK): API + console on port 7860.
# Offline LLM mode unless GEMINI_API_KEY is set as a Space secret. Actions are simulated.

FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ .
ENV NEXT_PUBLIC_API_URL="" \
    API_PROXY_URL=http://127.0.0.1:8000 \
    NEXT_PUBLIC_DEMO_ACCOUNTS="operator:operator-demo,viewer:viewer-demo" \
    NEXT_TELEMETRY_DISABLED=1
RUN npx next build

FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libstdc++6 && rm -rf /var/lib/apt/lists/*
COPY --from=web /usr/local/bin/node /usr/local/bin/node
RUN useradd -m -u 1000 user && mkdir -p /home/user/app && chown user:user /home/user/app
WORKDIR /home/user/app
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
RUN pip install --no-cache-dir --timeout 120 --retries 10 -r requirements.txt
COPY --chown=user . .
USER user
ENV HOME=/home/user PYTHONPATH=src MLFLOW_DISABLE_AGENT_HINT=1
# Train the detector and warm the embedding model at build time, so the Space starts fast
RUN python scripts/download_data.py && python -m agentops_guard.ml.train \
    && python -c "from agentops_guard.rag.retriever import get_retriever; get_retriever()"
COPY --from=web --chown=user /web/.next/standalone ./web
COPY --from=web --chown=user /web/.next/static ./web/.next/static
COPY --from=web --chown=user /web/public ./web/public
# Demo accounts are set in start.sh (public, listed on the login page; no admin in the public demo)
ENV CONSOLE_DB_URL=sqlite:////tmp/console.db \
    COOKIE_SECURE=1 COOKIE_SAMESITE=none \
    GEMINI_MIN_INTERVAL=4.5
EXPOSE 7860
CMD ["bash", "deploy/hf/start.sh"]
