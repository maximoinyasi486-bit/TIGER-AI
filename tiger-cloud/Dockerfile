FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY tiger-cloud/pyproject.toml /app/pyproject.toml
COPY tiger-cloud/src /app/src
COPY tiger-cloud/migrations /app/migrations
COPY tiger-cloud/alembic.ini /app/alembic.ini
RUN pip install --no-cache-dir .
RUN useradd --system --uid 10001 --create-home tiger \
    && mkdir -p /var/lib/tiger-cloud/models \
    && chown -R tiger:tiger /var/lib/tiger-cloud
USER tiger

EXPOSE 8001
CMD ["uvicorn", "tiger_cloud.app:app", "--host", "0.0.0.0", "--port", "8001"]
