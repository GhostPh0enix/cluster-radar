# Jeden image pro web (spec 50): FastAPI vrací API na /api/* a sestavený frontend na /.
# CI ho pojmenuje podle adresáře: registry.gitlab.com/gh0stph0enix/cluster-radar/web:<sha>

FROM node:22-bookworm-slim AS frontend
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.9.7 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1 STATIC_DIR=/app/static
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/src ./src
RUN uv sync --frozen --no-dev
COPY --from=frontend /src/dist ./static
RUN useradd --system --uid 10001 --no-create-home app
USER 10001
ENV HOME=/tmp
EXPOSE 8080
CMD ["radar-web"]
