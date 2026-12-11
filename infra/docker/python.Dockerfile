# syntax=docker/dockerfile:1.12
# API and worker images. Build from the repo root with --target api | worker.
ARG PYTHON_IMAGE=python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.12@sha256:9a080616fc96583cc7014041433121eec66b0e00d255a25b4d9ba81397716fbb

FROM ${UV_IMAGE} AS uv

FROM ${PYTHON_IMAGE} AS build-base
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_FROZEN=1
WORKDIR /src
COPY pyproject.toml uv.lock ./
COPY apps/api/pyproject.toml apps/api/
COPY apps/worker/pyproject.toml apps/worker/
COPY apps/api/src apps/api/src
COPY apps/worker/src apps/worker/src

FROM build-base AS build-api
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_PROJECT_ENVIRONMENT=/opt/venv uv sync --no-dev --no-editable --package commerce-api

FROM build-base AS build-worker
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_PROJECT_ENVIRONMENT=/opt/venv uv sync --no-dev --no-editable --package commerce-worker

FROM ${PYTHON_IMAGE} AS runtime-base
# The base digest is pinned for reproducibility; Debian security fixes released since are
# applied here so Trivy's HIGH/CRITICAL gate stays green between digest bumps.
# pip is not needed at runtime: removing it shrinks the attack surface and the CVE count.
RUN apt-get update \
 && apt-get upgrade --yes --no-install-recommends \
 && rm -rf /var/lib/apt/lists/* \
 && python -m pip uninstall --yes pip \
 && groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
ENV PATH=/opt/venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

FROM runtime-base AS api
COPY --from=build-api /opt/venv /opt/venv
USER 10001:10001
EXPOSE 8000
# Worker count from WEB_CONCURRENCY; forwarded headers trusted only from FORWARDED_ALLOW_IPS.
CMD ["uvicorn", "commerce_api.main:create_app_from_env", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--no-server-header", "--timeout-graceful-shutdown", "20"]

FROM runtime-base AS worker
COPY --from=build-worker /opt/venv /opt/venv
USER 10001:10001
CMD ["arq", "commerce_worker.main.WorkerSettings"]
