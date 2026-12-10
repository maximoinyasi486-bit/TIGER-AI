# TIGER CLOUD self-hosted database

## Decision

TIGER CLOUD owns the database deployment and its data lifecycle. PostgreSQL is the database engine running as a private service inside the TIGER CLOUD deployment, not a Render-managed database. We deliberately use PostgreSQL rather than inventing a new database engine: it provides transactions, crash recovery, indexing, concurrency control, migrations and mature backup tooling while TIGER CLOUD owns the configuration, API, schema, access policy and operations.

## Services and storage boundaries

The `compose.tiger-cloud-stack.yaml` stack defines:

- `tiger-db`: private PostgreSQL service; port 5432 is exposed only to the internal Compose network.
- `tiger_cloud_postgres_data`: persistent database data volume.
- `tiger_cloud_postgres_backups`: backup staging volume. Production backups must also be copied to a separate off-host destination.
- `tiger_cloud_model_artifacts` and `tiger_cloud_ollama_models`: separate persistent model storage; model weights never belong in PostgreSQL tables.
- `model-runtime`: Ollama requests NVIDIA GPUs with the `compute,utility` driver capabilities. Deployment requires a Linux host with a compatible NVIDIA driver and NVIDIA Container Toolkit. CI validates the configuration declaration only; it does not supply or emulate a GPU.
- `api`: connects to `tiger-db` using the restricted runtime account, not the bootstrap administrator.
- `host-agent`: optional `gpu-node` profile service. It reads measured host CPU/RAM/disk/NVIDIA VRAM, checks the live Ollama endpoint, and sends authenticated heartbeats every 30 seconds.

The database/API control plane can start without a GPU. `model-runtime` and `host-agent` are isolated in the `gpu-node` Compose profile so a missing GPU does not prevent database migrations, API startup or operator enrollment.

The model runtime requests all NVIDIA GPUs exposed to Docker. A model must be admitted using measured host capacity and a successful runtime probe; a configured VRAM value is not proof of a real GPU. The database uses a separate volume from model weights so large model downloads cannot consume database data space. Database storage is physically limited by the host filesystem / attached disk. A Docker named volume does not create extra disk capacity and does not automatically expand a cloud disk. Operators must provision a persistent disk with headroom, monitor free bytes/inodes, and expand the underlying disk before it fills. Never report a configured quota as measured free capacity.

## Bootstrap and migrations

1. Provision a Linux host with compatible NVIDIA GPU hardware, drivers and NVIDIA Container Toolkit, plus persistent disk(s). Measure available GPU VRAM, disk, RAM and CPU before setting `POSTGRES_MEMORY_LIMIT`, `POSTGRES_CPU_LIMIT` and model runtime limits.
2. Set `POSTGRES_IMAGE` to a verified PostgreSQL image pinned by immutable sha256 digest. Do not use floating tags in production.
3. Set high-entropy `TIGER_CLOUD_POSTGRES_ADMIN_PASSWORD`, `TIGER_CLOUD_POSTGRES_APP_PASSWORD`, tenant credentials and other secrets in the host secret manager. Use URL-safe generated database passwords for the connection URL, or percent-encode reserved URL characters.
4. Start PostgreSQL and wait for its health check.
5. Run Alembic migrations with a separate schema-owner/migration credential.
6. Run `scripts/provision_postgres_roles.sql` using the documented environment variables to create/reconcile the restricted API role and separate backup role. Do not give the API account ownership, superuser or BYPASSRLS.
7. Start the default control plane (database and API) and confirm it uses the internal tiger-db hostname and restricted role. The API must be migrated and the restricted role provisioned before production use.
8. Enroll a GPU host through POST /api/v1/model-hosts/enroll using a tenant bearer token and the operator X-Host-Enrollment-Token. Save the returned per-host credential securely; it is shown only once.
9. On the GPU host, set TIGER_CLOUD_NODE_ID, TIGER_CLOUD_TENANT_TOKEN and the returned TIGER_CLOUD_HOST_TOKEN in the host secret manager. Start model-runtime and host-agent with Compose profile gpu-node. The agent sends authenticated measured heartbeats and marks the runtime ready only after a successful Ollama /api/tags probe.
10. Confirm /api/v1/model-hosts reports the expected GPU, free VRAM, RAM, disk and fresh heartbeat. Verify tenant RLS, migration version, backup and restore before accepting production traffic.

Do not expose port 5432 publicly. Administrative access should use a private network or authenticated SSH tunnel. Do not put credentials in source control, logs, command-line arguments or screenshots.

## Capacity and growth policy

There is no honest fixed storage promise independent of the host disk. Set an initial disk size from measured workload and retain at least 30% free space as operating headroom. Alert at 70% used, take action at 80%, and stop new large writes / expand the disk before 90%. These are operational thresholds, not cloud-provider guarantees. Track database bytes, WAL growth, backup size, model artifact bytes, filesystem free bytes and inode usage separately.

Database tables hold structured metadata, tenant state, task history, model registry and audit records. Binary model weights, large uploads and generated artifacts belong in object/model storage. Use retention policies for temporary artifacts and task payloads; never delete audit or customer data merely to free space without an explicit retention policy.

## Backups and recovery

Use `scripts/backup_postgres.py` with the dedicated backup account and a protected backup directory. Copy completed backups off-host to an independent encrypted destination, enforce retention, and run `scripts/verify_postgres_restore.py` regularly. A backup stored only on the same disk as the database is not disaster recovery. Record restore duration and verify the restored Alembic revision and tenant isolation before calling recovery tested.

## Current status and limitations

This file and Compose stack define the self-hosted deployment path in code. They do not provision a physical GPU server, create disk capacity, start containers, configure secrets, migrate a live production database, or prove a live backup/restore. Those gates require an actual host and measured storage. No paid resource is provisioned by this change. The existing CI PostgreSQL service is ephemeral test infrastructure, not the production TIGER CLOUD database. CI checks Compose syntax and policy; it does not prove a live NVIDIA GPU, real persistent disk, model download or inference.


## Automated off-host backup worker

The self-hosted Compose stack includes a dedicated scheduled backup worker. It uses a separate least-privilege PostgreSQL backup account, creates and validates custom-format dumps, uploads each dump to an independent S3-compatible bucket, verifies remote object size and SHA-256 metadata, applies server-side encryption (SSE-S3 by default or SSE-KMS when configured), and prunes expired remote backups after a successful upload. It runs immediately on startup and then at the configured interval (default 24 hours). The worker fails rather than treating a local-only copy as a successful production backup.

Configure the bucket outside the database host, enable bucket versioning and lifecycle/retention protections, restrict the worker identity to the dedicated prefix, require TLS and deny public access. For SSE-KMS, provide a KMS key ID and grant only the worker role required encrypt/decrypt permissions. Credentials should come from the host workload identity/secret provider chain, never source control. The local named volume is staging only; it is not the disaster-recovery copy.

Code and CI validate pipeline logic and configuration, but cannot prove a real bucket, IAM policy, KMS key, network path or schedule is operational until deployed and exercised against the chosen provider.


## Remote restore verification

The scripts/verify_offsite_backup.py command downloads a selected backup from the configured independent bucket into a private temporary directory, verifies stored SHA-256 metadata and size against the downloaded bytes, then restores it into a disposable PostgreSQL database and checks the Alembic head and required schema tables. Run this after deployment on a schedule and record the measured restore duration. This validates a selected remote object; it does not replace a full disaster-recovery rehearsal on an independent host.


## Object-store backend selection

The API supports a persistent local filesystem volume for a single-host installation or an S3-compatible object store for independent/durable object storage. Select the S3 backend with TIGER_CLOUD_OBJECT_STORE=s3 and provide TIGER_CLOUD_S3_BUCKET, optional endpoint and region, plus workload credentials through the provider's standard identity chain. The local objects volume remains mounted for the local backend. For production multi-node deployments, use an external object store with private bucket policy, TLS, versioning/lifecycle controls and provider-side encryption; a named local Docker volume is durable across container replacement on its host, not a cross-host backup.


The container image pre-creates and assigns the API object-data directory, model-artifact directory and backup staging directory to the non-root service account before Docker named volumes are initialized. The database container does not mount the backup staging volume; only the dedicated backup worker can access that staging area.


S3-compatible tenant object writes use server-side encryption by default (SSE-S3/AES256). Set TIGER_CLOUD_S3_SSE=aws:kms and TIGER_CLOUD_S3_KMS_KEY_ID to require a provider-managed KMS key. The API fails closed when an unsupported mode is selected or a KMS key is missing. Configure TLS endpoints and bucket policy to deny unencrypted transport and public access; provider policy and key permissions still require live deployment validation.


The backup role is a trusted recovery identity: it can read all tenant tables so a full database backup is complete, and it has BYPASSRLS for backup consistency across forced tenant RLS. It is not a superuser and has no role-management privileges. Keep its credentials only in the backup worker secret provider. Run role provisioning after schema migrations; for later migrations, create/alter schema objects as tiger_cloud_owner (or re-run the provisioning script) so ownership and default backup grants remain correct. The restore verifier uses the same trusted backup identity to create and drop a disposable verification database; do not expose that credential to the API service.


All configured S3-compatible endpoints for application objects and off-site backups must use HTTPS. Endpoint URLs containing embedded user information or URL fragments are rejected before the SDK client is constructed. Keep provider credentials in the SDK workload-identity/secret provider chain, not in endpoint URLs or source control. The SDK retains certificate verification defaults; install the provider CA bundle in the container if a private CA is used.
