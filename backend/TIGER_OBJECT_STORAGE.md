# TIGER CLOUD persistent object storage

TIGER CLOUD now has an S3-compatible object-storage adapter. It is designed to connect to a self-hosted MinIO deployment or another S3-compatible provider without tying the application to a single vendor.

## What it provides

- Workspace-prefixed object keys: `workspaces/{workspace_uuid}/...`.
- Upload, download and delete operations through `S3ObjectStorage`.
- SHA-256 metadata on upload and integrity verification on download.
- A bounded 100 MiB object operation limit.
- Lazy client creation: importing or starting the API does not contact the object store.
- Secret-safe connectivity result (`reachable` or `unreachable`).
- No automatic bucket creation; bucket provisioning and access policy remain operator-controlled.

## Environment

Set these variables on the backend service:

- `TIGER_CLOUD_OBJECT_ENDPOINT_URL`: MinIO URL, e.g. `http://minio:9000`. Leave unset for AWS S3.
- `TIGER_CLOUD_OBJECT_BUCKET`: existing bucket name, e.g. `tiger-cloud-data`.
- `TIGER_CLOUD_OBJECT_ACCESS_KEY_ID`: access key.
- `TIGER_CLOUD_OBJECT_SECRET_ACCESS_KEY`: secret key.
- `TIGER_CLOUD_OBJECT_REGION`: optional; defaults to `us-east-1`.

Compatible aliases are also accepted: `TIGER_CLOUD_S3_ENDPOINT_URL`, `TIGER_CLOUD_S3_ENDPOINT`, `TIGER_CLOUD_S3_BUCKET`, `TIGER_CLOUD_S3_ACCESS_KEY` and `TIGER_CLOUD_S3_SECRET_KEY`. Standard AWS credential variables are accepted as a fallback.

Install backend dependencies with `pip install -r backend/requirements.txt`. The object-storage SDK is loaded only when an S3 client is first needed.

## Persistent deployment layout

For a self-hosted deployment, mount a durable disk at the MinIO data directory (for example `/data`) and configure MinIO to use that path. Keep PostgreSQL data on its own durable volume. Keep encrypted backups in a separate failure domain or off-host destination; a second folder on the same disk is not disaster recovery.

Do not place MinIO's data directory inside the application container's writable layer. Container replacement must not delete the mounted volume. Test restart, redeploy, backup and restore before treating the service as production-ready. The authenticated storage status API reports a persistent volume only when the operator sets `TIGER_CLOUD_OBJECT_PERSISTENT_VOLUME=true` after verifying the actual MinIO data mount; this flag is an explicit operator confirmation, not automatic proof.

## Current limits

This adapter is a storage foundation, not proof of a deployed storage service. When the four `TIGER_CLOUD_OBJECT_*` settings (endpoint optional for AWS S3, bucket, access key and secret key) are present at API startup, the authenticated workspace artifact upload/list/download API uses S3-compatible object storage. Without complete settings it retains the local workspace file store for development. If object storage is configured but unavailable, artifact operations fail rather than silently falling back to ephemeral local disk. The artifact API integration is covered by adapter and workspace-isolation tests; live MinIO connectivity, bucket policy, persistent volume, remote backup destination and production deployment are not provisioned or verified by this code change. The existing Render Free backend must not be treated as durable storage.
