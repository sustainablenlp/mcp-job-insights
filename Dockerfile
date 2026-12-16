# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:0.8.0 AS uv

FROM python:3.12-slim AS dependencies
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv export --locked --no-dev --no-emit-project --format requirements.txt -o /tmp/requirements.txt \
    && uv venv /opt/venv \
    && uv pip sync --python /opt/venv/bin/python --require-hashes /tmp/requirements.txt

FROM python:3.12-slim
LABEL org.opencontainers.image.source="https://github.com/sustainablenlp/mcp-job-insights" \
      io.modelcontextprotocol.server.name="io.github.sustainablenlp/mcp-job-insights"
ENV HOME=/tmp PYTHONUNBUFFERED=1 JOB_INSIGHTS_CACHE_DIR=/tmp/job-insights
WORKDIR /app
COPY --from=dependencies /opt/venv /opt/venv
COPY client/ client/
COPY job_insights/ job_insights/
COPY server/*.py server/
USER 65532:65532
ENTRYPOINT ["/opt/venv/bin/python", "-m", "server.server"]
