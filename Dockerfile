FROM ghcr.io/astral-sh/uv:python3.15-trixie-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

COPY pyproject.toml uv.lock* ./
COPY README.md ./
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && (uv sync --frozen --no-dev --no-install-project || uv sync --no-dev --no-install-project) \
    && apt-get purge -y git \
    && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*

COPY . .

RUN useradd --create-home --uid 10001 kuma && chown -R kuma:kuma /app
USER kuma

EXPOSE 8080
CMD ["/app/.venv/bin/python", "bot.py"]
