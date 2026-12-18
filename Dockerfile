# Same image as backend/Dockerfile, kept at the repo root for hosts that build from the root (Render).
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend /app/backend
COPY data /app/data
COPY scripts /app/scripts
COPY evals /app/evals

RUN pip install --no-cache-dir -e /app/backend && \
    python -m spacy download en_core_web_md && \
    python -m spacy download fr_core_news_md && \
    (test -f /app/data/demo_seed.db || (echo "Run 'make demo-seed' (needs a model) before building" && exit 1))

# Hugging Face Spaces run the container as uid 1000, so the app's data dir must be writable by it.
RUN useradd -m -u 1000 user && chown -R user:user /app/data
USER user
ENV HOME=/home/user HF_HOME=/home/user/.cache/huggingface

# The hosted demo runs per-visitor sandboxes; docker-compose overrides this with "local".
# The CORS default lets the Vercel frontend (production and preview URLs) call this API.
ENV VERBATIM_MODE=hosted \
    VERBATIM_CORS_ORIGIN_REGEX="https://verbatim[a-z0-9-]*[.]vercel[.]app"
EXPOSE 7860

# Hosts such as Render pass the port in $PORT; Hugging Face Spaces use 7860.
CMD ["sh", "-c", "exec uvicorn verbatim.api.main:app --app-dir /app/backend --host 0.0.0.0 --port ${PORT:-7860}"]
