# TIGER CLOUD component inventory and verification matrix

This file decomposes every C1–C14 phase into independently checkable components. It is the component-level source of truth alongside `DEVELOPMENT_ROADMAP.md`. A listed component is a requirement, not a claim that it already exists.

## Status vocabulary

- **VERIFIED-CI** — implementation exists and the relevant automated CI evidence is recorded. This does not prove production deployment.
- **IMPLEMENTED-UNVERIFIED** — code or configuration exists, but required tests/live evidence are not yet recorded.
- **PARTIAL** — some sub-capabilities exist; the complete component is not accepted.
- **NOT-STARTED** — no implementation/evidence has been established in this audit.
- **BLOCKED-EXTERNAL** — implementation/testing requires an explicitly approved external prerequisite, such as a real remote node, GPU, domain or credentials.
- **LIVE-VERIFIED** — verified on the actual target deployment. No C1–C14 component is marked LIVE-VERIFIED in this initial audit.

Percentages are calculated from verified atomic acceptance criteria, not from the number of headings or lines of code. Regressions reopen completed items.

## C1 — Cloud core control plane

| Component | Required behavior / acceptance evidence | Initial audit |
|---|---|---|
| C1.1 API service and versioning | Stable versioned API, schema validation, liveness/readiness and compatibility tests | PARTIAL — FastAPI liveness/versioned routes plus fail-closed readiness/configuration and repository connectivity probe exist; platform dependency checks remain |
| C1.2 Control-plane authentication | Strong secret handling, fail-closed behavior, rotation, expiry and abuse protection | PARTIAL — tenant-bound token mapping, reader/operator/admin RBAC, fail-closed configuration and overlap-safe token rotation; token expiry, distributed rate limits and security review remain |
| C1.3 Service registry | Register, list, update, retire services; validate unique identity and lifecycle | PARTIAL — register/list/update/retire, duplicate handling, retired-service deployment guard and tenant-scoped node inventory endpoints exist; full node-agent lifecycle remains |
| C1.4 Node/service heartbeat | Authenticated periodic heartbeat, freshness, missed-heartbeat detection and stale-node handling | PARTIAL — persisted service/node heartbeat, one-time node token verification and stale-node status derivation; alerting, mTLS and automated drain/eviction remain |
| C1.5 Deployment state machine | Validated transitions, idempotency, concurrency control, terminal-state protection and recovery | PARTIAL — lifecycle transitions and invalid/terminal transition tests exist; execution/recovery integration remains |
| C1.6 Tenant and ownership boundary | Every record/action scoped to tenant/workspace; cross-tenant denial tests | VERIFIED-CI for control-plane SQL records — tenant identity derives from matched credentials, repository queries are tenant-filtered, PostgreSQL RLS is forced on services/deployments/audit events, and cross-tenant denial tests run in PostgreSQL CI; independent authorization review and production-role verification remain |
| C1.7 Quotas, admission and scheduler | CPU/RAM/GPU/disk/job/time limits; capacity admission; fair bounded scheduling; overload rejection | PARTIAL — tenant service/deployment/active-deployment quotas and PostgreSQL-serialized admission with HTTP 429; deterministic CPU/RAM/GPU best-fit placement primitive rejects stale/offline/draining nodes and accounts for declared reservations; durable reservation ledger, measured agent telemetry, fair queues and distributed scheduler remain |
| C1.8 Audit and config validation | Actor/action/resource audit, safe config schema, secret redaction, tamper controls and negative tests | PARTIAL — tenant-scoped mutation audit, monotonic SHA-256 hash chain, verification API and PostgreSQL append-only trigger; external chain anchoring and privileged-host tamper resistance remain |

**C1 exit evidence:** authenticated node/service registration and heartbeat, lifecycle integration tests, tenant isolation, quota/scheduler enforcement, audit/config tests and recovery tests.

## C2 — Persistent data and object storage

| Component | Required behavior / acceptance evidence | Initial audit |
|---|---|---|
| C2.1 Repository abstraction | Stable repository contracts with independent adapters and contract tests | VERIFIED-CI — repository interface and SQL adapter are recorded |
| C2.2 PostgreSQL adapter | Production PostgreSQL schema, transaction semantics, connection handling and integration tests | VERIFIED-CI — PostgreSQL migrations/integration CI evidence recorded; production hosting not verified |
| C2.3 Schema migrations | Repeatable forward migrations, upgrade tests and safe deployment ordering | VERIFIED-CI — Alembic migration CI evidence recorded |
| C2.4 Durable object storage | S3-compatible or equivalent object API, metadata, multipart/resumable upload and integrity checks | PARTIAL — tenant-authenticated upload/download/delete API, immutable S3 revisions, SHA-256 verification and streamed multipart uploads; network retry/resume orchestration, live bucket and IAM/policy verification remain |
| C2.5 Tenant data isolation | Tenant-scoped database queries, object prefixes/buckets and cross-tenant denial tests | PARTIAL — PostgreSQL RLS on control-plane and object catalog tables, tenant-bound object keys, token-derived API authorization and cross-tenant denial tests; live bucket IAM/bucket policy verification remains |
| C2.6 Backup and restore | Automated encrypted backups, retention, point-in-time strategy where supported and clean-target restore drill | PARTIAL — opt-in pg_dump to S3-compatible storage, AES-256 server-side encryption request, SHA-256 verification, explicitly authorized pg_restore and tenant-scoped dry-run-first retention primitive; scheduler activation/alerts, isolated restore drills and RPO/RTO evidence remain |
| C2.7 Persistence/redeploy safety | Data survives process/container replacement, deployment rollback and node restart | PARTIAL — SQL persistence tests exist; production volume/object durability and destructive live tests do not |
| C2.8 Storage governance | Quotas, lifecycle/retention, encryption, integrity checks and low-space alerts | PARTIAL — upload size cap, tenant PostgreSQL object catalog, max_storage_bytes quota, immutable revisions, SHA-256 checks, server-side encryption request and dry-run-first backup retention; bucket lifecycle policies and low-space alerts remain |

**C2 exit evidence:** PostgreSQL and object storage persist across restart/redeploy; tenant tests pass; a backup restores into a clean target with integrity verified.

## C3 — Model engine and self-hosted inference

| Component | Required behavior / acceptance evidence | Initial audit |
|---|---|---|
| C3.1 Runtime/provider contract | Runtime-neutral load/unload/generate/stream/cancel/health contract | NOT-STARTED |
| C3.2 Model manifest and provenance | Model ID, publisher, revision, license, source, checksum, format, quantization and hardware requirements | NOT-STARTED |
| C3.3 License and supply-chain verification | License acceptance, source authenticity, checksum/signature validation and update policy | NOT-STARTED |
| C3.4 Runtime adapters | Tested llama.cpp/Ollama CPU path and/or vLLM supported NVIDIA GPU path | NOT-STARTED |
| C3.5 Model artifact cache | Secure download, resumability, persistent storage, disk quota, eviction and explicit deletion | NOT-STARTED |
| C3.6 Resource-aware model admission | Verify RAM/VRAM/disk/driver compatibility before loading; reject unsafe oversubscription | NOT-STARTED |
| C3.7 Inference API | Authenticated chat completion, streaming, timeout, cancellation, bounded context and safe errors | NOT-STARTED |
| C3.8 Evaluation and telemetry | Real prompt/coding smoke tests, model identity, latency, throughput, memory and failure metrics | NOT-STARTED |

**C3 exit evidence:** a licensed/checksummed model runs on a measured remote server and completes a real prompt plus coding test through a TIGER-owned endpoint.

## C4 — Agent runtime integration

| Component | Required behavior / acceptance evidence | Initial audit |
|---|---|---|
| C4.1 Planner connection | Real cloud inference drives the structured planner and synthesis path | NOT-STARTED |
| C4.2 Output validation | Typed schemas, bounded parsing, malformed-output rejection and prompt/version tracking | NOT-STARTED |
| C4.3 Model routing policy | Capability/resource-aware choice among explicitly enabled self-hosted models only | NOT-STARTED |
| C4.4 Task budgets | Token, time, step, tool-call, concurrency and resource budgets enforced end-to-end | NOT-STARTED |
| C4.5 Failure/cancellation | Timeouts, disconnect cancellation, model crash recovery and honest unavailable responses | NOT-STARTED |
| C4.6 No-paid-fallback guarantee | Paid external inference disabled by default; network/test evidence proves no silent provider calls | NOT-STARTED |
| C4.7 End-to-end agent evaluation | Task creation → model plan → approved tools → checkpoint → evidence-backed result; quality/recovery suite | NOT-STARTED |

**C4 exit evidence:** real end-to-end task completes with self-hosted inference and measured budget enforcement; tests prove paid fallback is not contacted.

## C5 — Codex sandbox and repository workflow

| Component | Required behavior / acceptance evidence | Initial audit |
|---|---|---|
| C5.1 GitHub identity and permissions | Least-privilege OAuth/App installation, repository selection and revocation | NOT-STARTED |
| C5.2 Isolated workspaces | Disposable per-task workspace, safe cleanup and no host Docker socket exposure | NOT-STARTED |
| C5.3 Execution sandbox | Process/filesystem isolation, non-root execution and syscall/container boundary review | NOT-STARTED |
| C5.4 Resource/network limits | CPU, RAM, disk, process, wall-clock and egress policy enforcement | NOT-STARTED |
| C5.5 Repository understanding/editing | Tree/instruction inspection, multi-file edits, branch-only changes and patch validation | NOT-STARTED |
| C5.6 Quality pipeline | Sandboxed tests, lint, type-check, static/security scans and captured logs | NOT-STARTED |
| C5.7 Review and PR workflow | Diff review, explicit approval, PR creation, no direct main writes | NOT-STARTED |
| C5.8 Side-effect safety | Approval for push/PR/destructive actions, idempotency and audit trail | NOT-STARTED |

**C5 exit evidence:** a real issue is edited and tested in an isolated, resource-limited workspace and a reviewable PR is opened without modifying main.

## C6 — Deployment and operations

| Component | Required behavior / acceptance evidence | Initial audit |
|---|---|---|
| C6.1 Reproducible builds | Pinned build inputs, versioned immutable images and build provenance | PARTIAL — independent TIGER CLOUD Docker image builds in CI; release provenance/signing not established |
| C6.2 Isolated build workers | Separate disposable build workers, restricted credentials/network and cleanup | NOT-STARTED |
| C6.3 Deployment executor | Pull image, configure service, deploy version, supervise process and report result | NOT-STARTED |
| C6.4 Health and readiness | Liveness/readiness probes, dependency checks and traffic admission | PARTIAL — API liveness exists; platform-wide readiness/traffic gating does not |
| C6.5 Logs and metrics | Structured logs, service/node metrics, retention and tenant-safe access | NOT-STARTED |
| C6.6 Release and rollback | Immutable release history, staged rollout, automatic/manual rollback and tests | NOT-STARTED |
| C6.7 Backup/incident operations | Runbooks, recovery drills and restart/failure tests | NOT-STARTED |
| C6.8 Cost controls | Resource metering, quotas, budget alerts and hard stop before unapproved billable use | NOT-STARTED |

**C6 exit evidence:** staging services deploy reproducibly, expose health/logs/metrics, survive restart and demonstrate rollback without unauthorized charges.

## C7 — TIGER Studio and developer experience

| Component | Required behavior / acceptance evidence | Initial audit |
|---|---|---|
| C7.1 Cloud overview | Node, service, deployment and overall cloud health dashboard | NOT-STARTED |
| C7.2 Model console | Catalog, model health, load/unload, selection and resource view | NOT-STARTED |
| C7.3 Task/project console | Project files, task lifecycle, streaming progress and artifact controls | PARTIAL — TIGER AI dashboard foundations exist, but TIGER CLOUD console integration is not verified |
| C7.4 Approval center | Pending actions, clear impact, approve/reject and audit history | PARTIAL — TIGER AI approval foundations exist; cloud operations integration is not verified |
| C7.5 Resource visibility | CPU/RAM/disk/GPU/VRAM, quotas, usage and deployment status | NOT-STARTED |
| C7.6 Android 4GB UX | Responsive mobile layouts, low bandwidth, bounded assets and no local heavy compute | NOT-STARTED — actual Android device verification absent |
| C7.7 Accessibility/reconnect | Keyboard/screen-reader checks, reconnect/resume and interrupted upload recovery | NOT-STARTED for the cloud console |
| C7.8 Operator documentation | Setup, configuration, deployment, backup, recovery and troubleshooting guides | PARTIAL — project README exists; production operations runbooks remain |

**C7 exit evidence:** the user can operate the cloud from Android and desktop, monitor remote resources and complete a self-hosted task without heavy phone-side work.

## C8 — Production hardening and release

| Component | Required behavior / acceptance evidence | Initial audit |
|---|---|---|
| C8.1 Threat model | Document trust boundaries, attack paths, assets and mitigations | NOT-STARTED |
| C8.2 Independent security review | Review control plane, node agent, storage, model gateway and sandbox | NOT-STARTED |
| C8.3 Supply-chain scanning | Dependency, container, secret and license scans in CI | NOT-STARTED |
| C8.4 Identity and tenant tests | Auth abuse, authorization boundaries, rate limits and cross-tenant regressions | NOT-STARTED |
| C8.5 Sandbox/network security | Escape regression tests, egress controls and isolation evidence | NOT-STARTED |
| C8.6 Load/capacity tests | Measured throughput, concurrency, saturation and failure behavior on target hardware | NOT-STARTED |
| C8.7 Model governance | License, provenance, checksum, revision and update/rollback validation | NOT-STARTED |
| C8.8 Release readiness | Blocker list, known limitations, runbooks, rollback and signed evidence bundle | NOT-STARTED |

**C8 exit evidence:** all critical security/release blockers closed with independent review and production-equivalent evidence.

## C9 — Remote server foundation and resource inventory

| Component | Required behavior / acceptance evidence | Initial audit |
|---|---|---|
| C9.1 Supported node targets | Document supported user-controlled and approved remote server profiles | PARTIAL — tenant-scoped node registration/API and CPU/RAM/GPU inventory contract; validated supported-node profiles and live targets remain |
| C9.2 Secure node agent | Authenticated registration, short-lived credentials, mutual trust and revocation | PARTIAL — one-time random per-node token, SHA-256 hash at rest and token-verified heartbeat; mTLS, expiry/rotation/revocation, signed agent package and attestation remain |
| C9.3 Hardware inventory | Verified CPU architecture/cores, RAM, disk/free space, GPU/VRAM, drivers and network | PARTIAL — node API persists reported CPU/RAM/GPU/VRAM fields; agent-side measured disk/driver/network data and cryptographic hardware attestation remain |
| C9.4 Resource admission | Reject deployment/model requests that exceed measured capacity | NOT-STARTED |
| C9.5 Quotas and hard limits | CPU/RAM/disk/GPU/job/time caps, disk watermarks and safe shutdown | NOT-STARTED |
| C9.6 Node lifecycle | Online/offline/maintenance/draining/decommissioning states and recovery | PARTIAL — online registration, heartbeat recovery and stale status derivation; maintenance/draining/decommissioning workflows remain |
| C9.7 Security/telemetry | Node identity, heartbeat, audit, metrics and credential rotation | PARTIAL — one-time per-node token hash, tenant-scoped heartbeat and audit; mTLS, credential rotation/revocation, metrics and alerting remain |
| C9.8 Real node proof | A real approved node registers and reports measured resources | BLOCKED-EXTERNAL — no remote server has been provisioned/authorized |

**C9 exit evidence:** a real approved node is securely enrolled and resource admission/limits are exercised against its measured hardware.

## C10 — TIGER application hosting and deployment engine

| Component | Required behavior / acceptance evidence | Initial audit |
|---|---|---|
| C10.1 Service specification | Versioned app/service manifests, immutable revisions and validation | NOT-STARTED |
| C10.2 Environment/secrets | Scoped configuration, secret injection at runtime and rotation without source leakage | NOT-STARTED |
| C10.3 Build pipeline | Isolated worker builds and image/dependency scanning | NOT-STARTED |
| C10.4 Service deployment | Separate frontend, API and worker services with probes and rollout | NOT-STARTED |
| C10.5 Internal networking | Private service discovery, network policy and secure service-to-service auth | NOT-STARTED |
| C10.6 Reverse proxy and TLS | Host/path routing, certificate automation, renewal and secure headers | NOT-STARTED |
| C10.7 Domains | Domain verification, lifecycle, routing and explicit cost approval | NOT-STARTED |
| C10.8 Releases and Git integration | Deployment history, staged rollout, rollback and least-privilege Git deploy trigger | NOT-STARTED |
| C10.9 Live hosted app | Sample frontend and API reachable over HTTPS on TIGER-managed node | BLOCKED-EXTERNAL — requires approved remote node/domain or verified equivalent target |

**C10 exit evidence:** a sample frontend and API run on a real TIGER-managed node, reachable over HTTPS, and pass restart and rollback tests.

## C11 — Production data and persistent storage

| Component | Required behavior / acceptance evidence | Initial audit |
|---|---|---|
| C11.1 Production PostgreSQL | Managed lifecycle, secure network, migrations, connection pooling and monitoring | PARTIAL — PostgreSQL 16 self-hosted Compose service and persistent data volume are defined; production host, managed lifecycle, pooling/monitoring and live migration proof remain |
| C11.2 Persistent volumes | Provision, mount, expand, monitor and safely detach durable volumes | PARTIAL — named PostgreSQL and MinIO Docker volumes are defined; remote-host durability, expansion, snapshots and restart/redeploy proof remain |
| C11.3 Object/file storage | Durable tenant-scoped artifact storage, upload/download and integrity | PARTIAL — separate MinIO application and backup buckets, versioning, default SSE-S3, scoped credentials/policies and path-style client configuration are defined; live bucket/IAM and lifecycle tests remain |
| C11.4 Encryption and access | Encryption in transit/at rest, scoped keys and least-privilege access | PARTIAL — separate bucket-scoped MinIO users/policies, generated local secrets and SSE-S3 KMS configuration are defined; TLS, host-disk encryption, secret manager and live encryption verification remain |
| C11.5 Backup automation | Scheduled encrypted snapshots, retention and verification | PARTIAL — APScheduler daily UTC backup/retention service, dedicated backup credentials, pg_dump SHA-256 and encryption verification are implemented; live scheduler run and off-site replication remain |
| C11.6 Restore/disaster recovery | Clean-target restore, recovery objectives and periodic drills | PARTIAL — restore-drill CLI enforces tenant prefix, object tenant metadata, checksum and restore-test target plus table verification; actual clean-target restore and RPO/RTO evidence remain |
| C11.7 Persistence across lifecycle | Verify data survives redeploy, container replacement, rollback and node restart | PARTIAL — persistent Docker volumes are declared; no real-host restart/redeploy/loss simulation has been recorded |
| C11.8 Storage governance | Tenant quotas, lifecycle, low-space alerting and integrity checks | PARTIAL — tenant-prefix retention job defaults to dry-run and scoped object policy is defined; capacity alerts, live lifecycle policies and deletion proof remain |

**C11 exit evidence:** production data and artifacts survive destructive lifecycle tests and a clean backup restore.

## C12 — Self-hosted AI model fleet

| Component | Required behavior / acceptance evidence | Initial audit |
|---|---|---|
| C12.1 Model catalog | Searchable catalog with verified manifest and hardware/license metadata | NOT-STARTED |
| C12.2 Secure model acquisition | Trusted source, revision pinning, checksum, license and resumable download | NOT-STARTED |
| C12.3 Persistent model storage | Model cache/volume independent of ephemeral containers with quotas | NOT-STARTED |
| C12.4 Inference workers | Isolated vLLM/llama.cpp workers selected for actual hardware | NOT-STARTED |
| C12.5 Authenticated gateway | Internal auth, tenant/model permissions, streaming and request limits | NOT-STARTED |
| C12.6 Queue/cancel/concurrency | Bounded queues, cancellation, backpressure and per-model concurrency | NOT-STARTED |
| C12.7 Model lifecycle | Health, warm-up, load/unload, crash recovery and version rollback | NOT-STARTED |
| C12.8 Live quality/performance | Real chat completion and repeatable coding evaluation with resource/latency records | BLOCKED-EXTERNAL — no approved model-serving server is verified |

**C12 exit evidence:** at least one permitted self-hosted model serves a real TIGER AI task, with measured resources and proof no paid inference provider is contacted.

## C13 — TIGER AI migration and Render retirement

| Component | Required behavior / acceptance evidence | Initial audit |
|---|---|---|
| C13.1 Runtime inventory | Complete inventory of frontend, API, workers, database, files, secrets, domains and model endpoints | NOT-STARTED |
| C13.2 Frontend migration | Deploy and validate TIGER Studio/frontend on TIGER CLOUD | NOT-STARTED |
| C13.3 API/worker migration | Migrate API, durable workers, scheduler and queue with authenticated integrations | NOT-STARTED |
| C13.4 Data/file migration | Consistent database and artifact migration with integrity reconciliation | NOT-STARTED |
| C13.5 Model endpoint migration | Route agent inference to verified TIGER CLOUD self-hosted models | NOT-STARTED |
| C13.6 Mobile end-to-end | Android thin-client tests with remote execution, reconnect and artifact access | NOT-STARTED |
| C13.7 Cutover/rollback | Per-service cutover, DNS/traffic switch, rollback and data consistency plan | NOT-STARTED |
| C13.8 Render retirement gate | Remove Render only after all replacement services pass production-equivalent gates and user authorizes | BLOCKED-EXTERNAL — migration gates are not met; do not retire Render |

**C13 exit evidence:** the complete TIGER AI runtime operates on TIGER CLOUD with repeatable recovery and no production Render dependency.

## C14 — Operations, security and availability

| Component | Required behavior / acceptance evidence | Initial audit |
|---|---|---|
| C14.1 Observability | Node/service metrics, logs, traces where useful, dashboards and retention | NOT-STARTED |
| C14.2 Alerting/on-call | Actionable alerts, escalation, incident ownership and runbooks | NOT-STARTED |
| C14.3 Identity/RBAC | Operator/admin/user roles, least privilege, session lifecycle and audit | NOT-STARTED |
| C14.4 Secrets/TLS/rate limits | Secret rotation, TLS lifecycle, abuse controls and safe defaults | NOT-STARTED |
| C14.5 Network isolation | Private control/data planes, egress rules and service identity | NOT-STARTED |
| C14.6 Backup/DR assurance | Verified backup jobs, restore drills, RPO/RTO and disaster recovery | NOT-STARTED |
| C14.7 Security maintenance | Image/dependency scanning, patching, vulnerability response and regression tests | NOT-STARTED |
| C14.8 Load and availability | Load/failure tests, capacity limits, recovery and published SLO/limitations | NOT-STARTED |
| C14.9 Production readiness | Evidence-based review across C1–C13 and documented operational ownership | NOT-STARTED |

**C14 exit evidence:** operational/security review passes with real monitoring, incident, security, recovery and load evidence.

## Cross-phase dependencies and correctness rules

1. C1 identity, service lifecycle and admission control are prerequisites for safely operating C9–C12.
2. C2 durable PostgreSQL/object storage is required before production task, artifact, model-cache or deployment state is trusted.
3. C9 must provide verified hardware inventory before C3/C12 can promise model capacity or C10 can admit workloads.
4. C5 sandbox isolation must be independently reviewed before untrusted repository code/builds are enabled.
5. C6 deployment/rollback and C14 observability/security are required before C10/C13 production cutover.
6. C7 is a client/control surface; it must never move inference, database, build or worker workloads onto the Android 4GB phone.
7. C13 is last-mile migration, not a shortcut around C1–C12; Render remains available as a migration safety net until all gates pass.
8. No phase can pass by calling another incomplete phase "assumed". Cross-phase integration tests must exercise the actual API and service boundary.
9. No paid node, GPU, volume, domain or other billable resource may be created without explicit user approval.
10. A green unit or mocked CI suite is not live deployment evidence. Record environment and evidence type for every claim.

## Audit snapshot — 2026-12-10

This is an initial repository/documentation audit, not a claim that the whole platform has been live-tested. The inspected TIGER CLOUD project currently documents and contains a FastAPI control-plane foundation, bearer-token protected service/deployment endpoints, service update/retirement, persisted service heartbeat, readiness checks, lifecycle transitions, SQLAlchemy repository, PostgreSQL/Alembic migration and audit events. The current C1/C2 increment adds an S3-compatible immutable object-storage adapter with checksum verification and tests. PROGRESS.md records successful CI runs 48483194508 and 48483203465 for PostgreSQL initialization/migrations, tests and Docker image build.

The inspected `tiger-cloud/README.md` explicitly says tenant-scoped audit visibility, database-level tamper protection, quotas, deployment scheduling/execution, model runtime orchestration, backup/restore drills and production deployment remain incomplete. No live node, model inference, object-store, production app deployment or Render migration is evidenced by this audit. Therefore no C phase is marked 100% and no component is marked LIVE-VERIFIED.

Update this matrix whenever implementation changes. A component becomes VERIFIED-CI or LIVE-VERIFIED only after its evidence is linked in PROGRESS.md.
