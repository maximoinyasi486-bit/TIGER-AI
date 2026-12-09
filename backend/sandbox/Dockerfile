# Minimal, dependency-pinned image used only by the opt-in Docker test sandbox.
FROM python:3.12.8-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
    PIP_NO_CACHE_DIR=1

RUN python -m pip install --no-cache-dir --disable-pip-version-check pytest==8.3.5

WORKDIR /workspace
USER 65534:65534
