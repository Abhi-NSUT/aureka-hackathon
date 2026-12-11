# AU Saathi API + widget + admin console.
# On first start it indexes the bundled demo site (SAATHI_SEED_DIR); data lives in /data (mount a volume).
# Required at run time: SAATHI_ADMIN_TOKEN (or SAATHI_ADMIN_USERS); the server refuses the default token.

# Build stage: uv installs the locked dependencies and the app into /app/.venv.
FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

# Runtime stage: only the virtual environment and the demo pages, no build tools.
FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH" \
    SAATHI_DATA_DIR=/data SAATHI_SEED_DIR=/app/demo_corpus HOST=0.0.0.0 PORT=8000
WORKDIR /app
RUN useradd --system --uid 10001 saathi && mkdir /data && chown saathi /data
COPY --from=build /app/.venv /app/.venv
COPY demo_corpus ./demo_corpus
USER saathi
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s \
  CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('PORT','8000'))"
CMD ["sh", "-c", "exec saathi serve --workers ${SAATHI_WORKERS:-2}"]
