# TIGER CLOUD Model Host Architecture

Status: proposed implementation target; no GPU host is provisioned yet.
Owner branch: `security/tiger-cloud-tenant-isolation`.

## Objective

TIGER CLOUD owns the model-serving control plane and the model-host lifecycle. Models run on compute nodes registered to TIGER CLOUD, not on the Android client and not through a per-request paid inference API. A node may be self-hosted on hardware we control or attached from a cloud compute provider. TIGER CLOUD must not pretend that software can create physical RAM, disk, or GPU capacity.

## Target topology

```text
Android / Web clients
        |
        v
TIGER CLOUD API + Auth + Tenant Model Registry
        |
        +---- Scheduler / Node Registry / Quotas
        |
        +---- Private model-runtime network
                    |
                    +---- GPU Model Host (Ollama initially)
                    |       - NVIDIA GPU / CUDA
                    |       - measured system RAM and VRAM
                    |       - CPU and process limits
                    |       - private runtime endpoint; no public 11434
                    |
                    +---- Persistent NVMe model volume
                            - verified GGUF artifacts
                            - SHA-256 manifest
                            - cache quotas and cleanup
                            - backup/restore metadata
```

## Components to implement

1. **Host agent** — registers a node using a one-time enrollment token, reports heartbeat and measured CPU, available RAM, disk, GPU model, VRAM, driver and runtime versions. It must never report configured limits as measured capacity.
2. **Node registry** — stores node identity, region, capabilities, health, capacity and last heartbeat. A physical node has exactly one tenant owner (globally unique node ID); it cannot be enrolled by multiple tenants. All records are tenant-scoped and audited.
3. **Scheduler** — selects only healthy nodes with enough free RAM, VRAM, CPU and disk for the model manifest plus inference overhead. Rejects placement if any required measurement is unknown.
4. **Model runtime** — Ollama first, isolated on a private network. The API maps tenant public model IDs to private runtime aliases. Runtime ports are never published to the public internet.
5. **Storage manager** — persistent NVMe volume for model artifacts, per-model checksums, quotas, atomic activation, and safe eviction. Model cache is separate from database backups.
6. **GPU adapter** — initially NVIDIA/CUDA with a capability probe. Keep the runtime interface provider-neutral so AMD/ROCm or other accelerators can be added after tests.
7. **Operations** — health checks, GPU/VRAM telemetry, disk alerts, bounded downloads, model warm-up, graceful unload, node drain, restart recovery and audit logs.

## Capacity profiles (planning estimates, not a promise of provider availability)

| Profile | System RAM | GPU VRAM | Persistent NVMe | Intended use |
|---|---:|---:|---:|---|
| Small validation node | 32 GB | 12–16 GB | 500 GB | Runtime integration and small quantized models |
| Initial coding node | 64 GB | 24 GB | 1 TB | Practical 7B–14B quantized coding models, limited concurrency |
| Larger coding node | 128 GB | 48 GB | 2 TB | 20B–32B quantized models and higher context/concurrency |
| High-capacity node | 192 GB+ | 80 GB+ | 4 TB+ | Larger 70B-class quantized models, subject to model-specific fit |

Actual model fit depends on quantization, context length, KV cache, concurrency, runtime overhead and GPU architecture. The scheduler must use each model's manifest and measured free resources, not profile labels alone. Multi-GPU sharding is a later capability and must be validated per runtime.

## Security boundaries

- Model runtime has no public ingress. Only the authenticated TIGER CLOUD API/scheduler can reach it over a private network.
- API and runtime run as non-root, with read-only root filesystems where supported, no-new-privileges, CPU/RAM/PID limits and least-privilege volumes.
- Model artifacts are downloaded only from allowlisted HTTPS sources, checksum-verified, stored with private permissions and activated atomically.
- Tenant model IDs and artifact quotas remain isolated. A tenant cannot enumerate another tenant's models or consume reserved storage.
- Secrets are injected at runtime and never committed to the repository or written into logs.
- Host enrollment, node drain, model activation and destructive storage actions are authenticated and audited.

## Deployment stages and acceptance gates

### H1 — Host agent and node registration
Implement agent protocol, enrollment, heartbeat, hardware discovery and tenant/admin-scoped node APIs. Unit and integration tests must cover forged capacity, expired enrollment, duplicate nodes and stale heartbeats.

### H2 — Scheduler and resource reservations
Implemented on the active security branch:
- Migration `0007_model_capacity_reservations` persists tenant-scoped reservations with an active-only unique index.
- The SQL repository checks fresh host heartbeats and measured RAM, per-device VRAM, CPU and persistent disk before accepting a reservation. A global unique constraint on physical `node_id` makes each host single-tenant-owned; this prevents separate tenants from independently reserving the same physical node while RLS hides each other’s reservation rows.
- PostgreSQL uses a transaction-scoped advisory lock per tenant/model plus a row lock per host, preventing duplicate model placement across nodes and serializing capacity accounting on a host.
- Authenticated APIs expose reserve, list and release operations. Placement is rejected unless the model is registered to the caller's tenant, and requested RAM/VRAM cannot understate its manifest.
- Tests cover tenant isolation, duplicate placements, release/re-reserve, stale hosts, insufficient capacity, fragmented VRAM across GPUs, lease renewal and automatic expiry/capacity recovery. PostgreSQL-backed concurrent placement stress test runs through the least-privilege app role in CI.

PostgreSQL-backed concurrent placement stress test now runs through the least-privilege app role in CI: two simultaneous model placements compete for one host's limited VRAM, and exactly one reservation must succeed. Reservations now receive bounded 30–3600 second leases (default five minutes); authenticated tenants can renew an unexpired lease. The API lifespan runs a periodic reaper (default 60 seconds) over the configured tenant-token map, with tenant-scoped RLS transactions; placement also reclaims expired reservations lazily. CI also verifies lease expiry, renewal, migrations, role grants, backup/restore, Docker build and Compose policies. Migration `0009_global_model_host_node_identity` replaces the tenant-scoped node uniqueness rule with a global unique physical node ID. Existing duplicate node IDs across tenants must be reconciled before applying this migration; it intentionally fails closed rather than guessing which tenant owns shared hardware. Remaining H2 gate: run longer load/chaos tests and verify reaper behavior under multiple API replicas. SQLite tests remain functional checks only; PostgreSQL CI is the concurrency evidence.

### H3 — Persistent model storage
Attach a durable volume to the model host; verify restart persistence, checksum verification, quota enforcement, cleanup and backup/restore of metadata. Never treat ephemeral container storage as model storage.

### H4 — GPU runtime deployment
Deploy a pinned runtime image to a host with a compatible GPU driver and GPU passthrough. Verify `nvidia-smi`, runtime GPU visibility, actual VRAM telemetry, private-network reachability and restart behavior.

### H5 — Live model activation and inference
Download one license-reviewed coding model, verify its published checksum where available (or independently calculate and pin the artifact checksum), activate it, run a real prompt through the TIGER CLOUD API, and record latency, tokens/sec, peak RAM/VRAM and failure behavior.

### H6 — Production readiness
Load, tenant-isolation, recovery, backup/restore, monitoring, security and cost tests must pass before the model host is called production-ready.

## Cost and provisioning policy

- Build the orchestration and host-agent code in TIGER CLOUD first.
- Do not provision, resize, or deploy a paid GPU instance without explicit user approval of the provider, region, recurring/hourly cost and storage cost.
- Existing connected Render Free service is an API service, not a verified GPU model host. No Railway project is currently connected. Neither is evidence of available GPU capacity.
- Free GPU runtimes, when available, are generally quota-limited, interruptible or unsuitable for an always-on production service. Never describe them as unlimited or guaranteed.
- The first real model-host milestone requires a real machine with compatible GPU hardware, persistent storage and sufficient RAM. Until then, CI can validate the software but cannot prove live inference.

## Current verified position

C3's model registry, verified artifact activation path, Ollama adapter, isolated Compose policy and hardware preflight are implemented and CI-tested. H1 host enrollment/heartbeat and the H2 durable reservation/API layer are implemented on the active security branch; CI has passed migrations, PostgreSQL role provisioning, tests, backup/restore, Docker build and both Compose validations. H2 PostgreSQL concurrency stress test, lease renewal and expiry/capacity-recovery tests now pass in CI. The periodic tenant-scoped cleanup worker is implemented and CI-tested. Extended load/chaos testing and multi-replica reaper verification remain before production sign-off. No dedicated model host, GPU, persistent model volume, downloaded production model or live inference has been verified. H4 and H5 remain blocked on a real compatible GPU host.
