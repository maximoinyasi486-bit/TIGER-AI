FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY backend/app /app/backend/app
RUN useradd --system --uid 10002 --no-create-home tiger-egress
USER tiger-egress
EXPOSE 8443
CMD ["python", "-m", "backend.app.egress_proxy"]
