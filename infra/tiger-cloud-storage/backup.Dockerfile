FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir "boto3>=1.35,<2.0"

WORKDIR /app
COPY backend/scripts/backup_postgres_to_s3.py /app/backend/scripts/backup_postgres_to_s3.py

CMD ["sh", "-c", "sleep 60; while true; do python /app/backend/scripts/backup_postgres_to_s3.py || echo 'TIGER CLOUD off-site backup failed; inspect previous error line'; sleep \${TIGER_CLOUD_BACKUP_INTERVAL_SECONDS:-86400}; done"]
