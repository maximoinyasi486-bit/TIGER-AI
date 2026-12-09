# Minimal dependency-pinned image for the opt-in TIGER AI Python test sandbox.
FROM python:3.12.8-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
    PIP_NO_CACHE_DIR=1

RUN python -m pip install --no-cache-dir --disable-pip-version-check \
    pytest==8.3.5 \
    pytest-asyncio==0.25.3 \
    fastapi==0.115.12 \
    uvicorn==0.34.0 \
    httpx==0.28.1 \
    pypdf==5.4.0 \
    python-docx==1.1.2 \
    openpyxl==3.1.5

WORKDIR /workspace
USER 65534:65534
