# syntax=docker/dockerfile:1.7
#
# OPDly's three server images, built from one file (D-0019):
#
#   docker build --target backend    -t opdly-backend .     # Django + Ninja under Uvicorn
#   docker build --target extraction -t opdly-extraction .  # the extraction service
#   docker build --target web        -t opdly-web .         # Caddy: HTTPS, the web app, the proxy
#
# Local development doesn't use Docker (D-0007). CI builds these, and the
# deploy workflow pushes them to the registry the server pulls from.

ARG PYTHON_VERSION=3.14.7
ARG NODE_VERSION=24
ARG UV_VERSION=0.13.5
ARG CADDY_VERSION=2

FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

# ---------------------------------------------------------------------------
# Python, with one package's dependencies from the workspace lock file.
FROM python:${PYTHON_VERSION}-slim AS python
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH
COPY --from=uv /uv /usr/local/bin/uv
RUN useradd --system --create-home --home-dir /home/opdly --uid 10001 opdly
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY backend/pyproject.toml backend/pyproject.toml
COPY extraction/pyproject.toml extraction/pyproject.toml

# ---------------------------------------------------------------------------
FROM python AS backend
# Pango draws the prescription PDFs (WeasyPrint). Noto has the fonts the print
# template asks for, Devanagari included, for names written in Hindi.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-noto-core \
    && rm -rf /var/lib/apt/lists/*
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package opdly-backend
COPY backend/ backend/
WORKDIR /app/backend
# The admin panel's CSS and scripts, which the web image serves. Collecting them
# needs settings to load, not a database.
RUN DJANGO_SECRET_KEY=collectstatic-only DATABASE_URL=postgres://x@localhost/x \
    REDIS_URL=redis://localhost python manage.py collectstatic --noinput
USER opdly
EXPOSE 8000
# Uvicorn, because live updates hold a stream open (D-0016). The workers come
# from WEB_CONCURRENCY. A deploy waits a few seconds for open streams, then
# ends them: the screens reconnect to the new server by themselves.
CMD ["uvicorn", "config.asgi:application", "--host", "0.0.0.0", "--port", "8000", \
     "--timeout-graceful-shutdown", "5", "--no-server-header"]

# ---------------------------------------------------------------------------
FROM python AS extraction
# Tesseract reads photographed scans (D-0017).
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package opdly-extraction
COPY extraction/ extraction/
WORKDIR /app/extraction
USER opdly
EXPOSE 8100
CMD ["uvicorn", "opdly_extraction.main:app", "--host", "0.0.0.0", "--port", "8100", \
     "--no-server-header"]

# ---------------------------------------------------------------------------
FROM node:${NODE_VERSION}-slim AS web-build
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY web/ ./
RUN npm run build

FROM caddy:${CADDY_VERSION}-alpine AS web
COPY deploy/Caddyfile /etc/caddy/Caddyfile
COPY --from=web-build /web/dist /srv/web
COPY --from=backend /app/backend/staticfiles /srv/static
