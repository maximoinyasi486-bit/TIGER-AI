#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$ROOT_DIR/.env"
TENANT_ID="${1:-}"

if [[ ! "$TENANT_ID" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$ || "$TENANT_ID" == *".."* ]]; then
  echo "Usage: bash scripts/create-storage-env.sh <existing-tenant-id> (letters, digits, dot, underscore and hyphen only)" >&2
  exit 2
fi
if [[ -e "$ENV_FILE" ]]; then
  echo "Refusing to overwrite $ENV_FILE. Back it up or remove it intentionally first." >&2
  exit 1
fi
command -v openssl >/dev/null || { echo "openssl is required" >&2; exit 1; }

POSTGRES_PASSWORD="$(openssl rand -hex 32)"
MINIO_ROOT_USER="tigerroot$(openssl rand -hex 6)"
MINIO_ROOT_PASSWORD="$(openssl rand -hex 32)"
MINIO_KMS_KEY="$(openssl rand -base64 32 | tr -d '\n')"
S3_ACCESS_KEY="$(openssl rand -hex 12)"
S3_SECRET_KEY="$(openssl rand -hex 32)"
BACKUP_ACCESS_KEY="$(openssl rand -hex 12)"
BACKUP_SECRET_KEY="$(openssl rand -hex 32)"
API_TOKEN="$(openssl rand -hex 32)"

umask 077
cat > "$ENV_FILE" <<EOF
TIGER_CLOUD_HOST=0.0.0.0
TIGER_CLOUD_PORT=8001
TIGER_CLOUD_LOG_LEVEL=info
TIGER_CLOUD_API_TOKEN=$API_TOKEN
TIGER_CLOUD_TENANT_TOKENS={"$TENANT_ID":"$API_TOKEN"}
POSTGRES_DB=tiger_cloud
POSTGRES_USER=tiger_cloud
POSTGRES_PASSWORD=$POSTGRES_PASSWORD
MINIO_ROOT_USER=$MINIO_ROOT_USER
MINIO_ROOT_PASSWORD=$MINIO_ROOT_PASSWORD
MINIO_KMS_SECRET_KEY=minio-default-key:$MINIO_KMS_KEY
TIGER_CLOUD_DATABASE_URL=postgresql+psycopg://tiger_cloud:$POSTGRES_PASSWORD@postgres:5432/tiger_cloud
TIGER_CLOUD_OBJECT_ENDPOINT_URL=http://minio:9000
TIGER_CLOUD_OBJECT_REGION=us-east-1
TIGER_CLOUD_OBJECT_ADDRESSING_STYLE=path
TIGER_CLOUD_OBJECT_ACCESS_KEY_ID=$S3_ACCESS_KEY
TIGER_CLOUD_OBJECT_SECRET_ACCESS_KEY=$S3_SECRET_KEY
TIGER_CLOUD_OBJECT_BUCKET=tiger-cloud-objects
TIGER_CLOUD_BACKUP_ACCESS_KEY_ID=$BACKUP_ACCESS_KEY
TIGER_CLOUD_BACKUP_SECRET_ACCESS_KEY=$BACKUP_SECRET_KEY
TIGER_CLOUD_BACKUP_BUCKET=tiger-cloud-backups
TIGER_CLOUD_BACKUP_TENANT_ID=$TENANT_ID
TIGER_CLOUD_BACKUP_HOUR_UTC=2
TIGER_CLOUD_BACKUP_MINUTE_UTC=0
TIGER_CLOUD_BACKUP_RETENTION_DAYS=30
TIGER_CLOUD_BACKUP_CONFIRM_DELETE=false
EOF
chmod 600 "$ENV_FILE"
echo "Created protected environment file: $ENV_FILE"
echo "Secrets were generated locally and were not printed."
echo "The API token is bound to tenant: $TENANT_ID"
echo "Back up the MinIO KMS key securely; losing it can make encrypted objects unrecoverable."
