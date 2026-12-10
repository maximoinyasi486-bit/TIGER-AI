FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY tiger-cloud/pyproject.toml /app/pyproject.toml
COPY tiger-cloud/src /app/src
COPY tiger-cloud/migrations /app/migrations
COPY tiger-cloud/alembic.ini /app/alembic.ini
COPY tiger-cloud/scripts /app/scripts
RUN pip install --no-cache-dir '.[s3]'
RUN useradd --system --uid 10001 --create-home tiger \
    && mkdir -p /var/lib/tiger-cloud/models /var/lib/tiger-cloud/objects /var/backups/tiger-cloud \
    && chown -R tiger:tiger /var/lib/tiger-cloud /var/backups/tiger-cloud
USER tiger

EXPOSE 8001
CMD ["uvicorn", "tiger_cloud.app:app", "--host", "0.0.0.0", "--port", "8001"]
