FROM ghcr.io/astral-sh/uv:python3.15-trixie-slim AS base

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

COPY pyproject.toml uv.lock* ./
COPY README.md ./
RUN uv sync --frozen --no-dev --no-install-project || uv sync --no-dev --no-install-project

COPY . .
RUN uv sync --frozen --no-dev || uv sync --no-dev

RUN useradd --create-home --uid 10001 kuma && chown -R kuma:kuma /app
USER kuma

EXPOSE 8080
CMD ["uv", "run", "python", "bot.py"]
