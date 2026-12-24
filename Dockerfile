FROM node:24-bookworm-slim AS web
WORKDIR /web
RUN npm install --global pnpm@11.25.0
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile --ignore-scripts
COPY frontend/tsconfig.json frontend/index.html frontend/vite.config.ts ./
COPY frontend/src ./src
RUN pnpm build

FROM python:3.13-slim-bookworm AS dependencies
WORKDIR /srv/backend
RUN pip install --no-cache-dir uv==0.14.0
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache

FROM python:3.13-slim-bookworm
WORKDIR /srv/backend
ENV PATH="/srv/backend/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=dependencies /srv/backend/.venv .venv
COPY backend/app ./app
COPY backend/alembic.ini .
COPY backend/migrations ./migrations
COPY --from=web /web/dist /srv/frontend/dist
USER 10001:10001
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && python -m app.catalog.importer --if-empty && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
