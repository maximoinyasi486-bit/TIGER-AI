FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY backend /app/backend
RUN mkdir -p /var/lib/tiger-ai && useradd --system --uid 10001 --create-home tiger && chown -R tiger:tiger /var/lib/tiger-ai
USER tiger

ENV TIGER_AI_DATABASE_PATH=/var/lib/tiger-ai/tiger_ai.sqlite3
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--app-dir", "/app/backend", "--host", "0.0.0.0", "--port", "8000", "--limit-concurrency", "100", "--timeout-keep-alive", "5"]
