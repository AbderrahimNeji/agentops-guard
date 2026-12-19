# syntax=docker/dockerfile:1
FROM python:3.12-slim
WORKDIR /app
# CPU-only PyTorch (sentence-transformers dependency): avoids pulling CUDA wheels
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
# pip cache mount: a retried build resumes instead of re-downloading everything
RUN --mount=type=cache,target=/root/.cache/pip pip install --timeout 120 --retries 10 -r requirements.txt
COPY . .
ENV PYTHONPATH=src
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "agentops_guard.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
