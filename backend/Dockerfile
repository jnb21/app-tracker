# The backend image: the API, and (with another command) the worker. Same code, one image.

# Stage 1: install the locked dependencies with uv.
FROM python:3.15-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
# Reused until pyproject.toml or uv.lock changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

# Stage 2: only Python, the installed packages and the code. uv itself stays behind.
FROM python:3.15-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY app ./app

# Never run as root inside the container.
RUN useradd --system --uid 10001 --no-create-home apptracker
USER apptracker

EXPOSE 8000
# --proxy-headers: the client's address comes from Caddy's X-Forwarded-For (rate limits need it).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
