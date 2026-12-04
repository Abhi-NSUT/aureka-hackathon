# AU Saathi API + widget + admin console.
FROM python:3.13-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 SAATHI_DATA_DIR=/data
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY demo_corpus ./demo_corpus
RUN uv sync --frozen --no-dev && useradd --system --uid 10001 saathi && mkdir /data && chown saathi /data
USER saathi
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/healthz')"
CMD ["uv", "run", "--no-sync", "saathi", "serve", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
