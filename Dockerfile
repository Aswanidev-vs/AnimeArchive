# syntax=docker/dockerfile:1

# Python 3.12 with uv pre-installed (official Astral image)
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS base

# Compile .pyc files; copy from cache instead of hard-linking (cache is a volume)
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1

WORKDIR /app

# ---- Dependencies layer (cached unless pyproject.toml / uv.lock change) ----
FROM base AS deps
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project --no-dev

# ---- Final image ----
FROM base

# Reuse the venv built above
COPY --from=deps /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"

# Project source + package metadata, then install the project itself
COPY pyproject.toml uv.lock README.md ./
COPY . .
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

EXPOSE 8000
CMD ["uv", "run", "--no-sync", "python", "main.py"]
