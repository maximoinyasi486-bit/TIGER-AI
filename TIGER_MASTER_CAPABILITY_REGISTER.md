# TIGER AI + TIGER CLOUD Master Capability Register

This is the single inventory of product capabilities. It complements (does not replace) the phase roadmap and C1–C14 stage register. A checkbox means implementation evidence exists; it does not imply live production readiness.

## Status vocabulary

- `NOT_STARTED`: no implementation evidence.
- `IN_PROGRESS`: partial implementation or tests only.
- `CI_VERIFIED`: code and automated checks passed; no live production claim.
- `LIVE_VERIFIED`: exercised successfully against a real configured service/host.
- `BLOCKED`: cannot complete until a named dependency is available.
- `DEFERRED`: intentionally postponed, with reason recorded.

Every capability must have: owner/project, dependencies, implementation link, automated tests, operational acceptance test, evidence URL, and known limitations. No item may be marked LIVE_VERIFIED from mocks or CI alone.

## A. TIGER AI — core agent and task workspace

| ID | Capability | Current status | Acceptance evidence required |
|---|---|---|---|
| AI-01 | Goal intake, task create/list/detail | CI_VERIFIED | Authenticated end-to-end task from client |
| AI-02 | Structured planning and dependency validation | CI_VERIFIED | Live model-generated plan evaluation |
| AI-03 | Task events, SSE progress/replay | CI_VERIFIED | Multi-client live reconnect test |
| AI-04 | Durable checkpoints and resume | CI_VERIFIED | Kill worker mid-task; resume exact checkpoint |
| AI-05 | Cancellation, budgets, leases and retries | CI_VERIFIED | Kill/restart and non-cooperative process isolation tests |
| AI-06 | User/project memory, retention and deletion | CI_VERIFIED | Privacy review, export and deletion verification |
| AI-07 | Mobile dashboard, approvals and artifacts | CI_VERIFIED | Android device/accessibility and deployed API test |
| AI-08 | Multi-user production identity and account lifecycle | IN_PROGRESS | OAuth/identity integration, rate limits, recovery, revocation and abuse tests |
| AI-09 | Multi-agent delegation and role/budget controls | NOT_STARTED | Parallel agent evaluation, isolation and budget exhaustion tests |
| AI-10 | Evaluation suite for planning, tool correctness and task success | IN_PROGRESS | Versioned benchmark, repeatable scorecard and regression gate |

## B. TIGER AI — research, browser and documents

| ID | Capability | Current status | Acceptance evidence required |
|---|---|---|---|
| RS-01 | Allowlisted web search and bounded page collection | IN_PROGRESS | Live proxy test, source provenance and hostile-page tests |
| RS-02 | Source verification and cited synthesis | IN_PROGRESS | Independent corroboration, citation correctness and hallucination evaluation |
| BR-01 | Read-only HTTPS browser navigation | CI_VERIFIED | Live proxy/allowlist validation |
| BR-02 | Interactive browser: JavaScript, click, forms | NOT_STARTED | Disposable browser isolation, domain policy and interaction tests |
| BR-03 | Downloads, upload handling and browser profiles | NOT_STARTED | Malware scanning, quotas, profile isolation and cleanup tests |
| DOC-01 | Bounded PDF/DOCX/XLSX extraction | CI_VERIFIED | Representative real-file corpus and malformed-file tests |
| DOC-02 | OCR for scanned documents/images | NOT_STARTED | Accuracy benchmark, language coverage and resource limits |
| DOC-03 | Generate/export reports and office documents | NOT_STARTED | Format validation, round-trip and download tests |
| DATA-01 | Spreadsheet/data-analysis agent | NOT_STARTED | Sandboxed computation, formula/data correctness and reproducibility |
| MEDIA-01 | Optional image, voice and audio workflows | NOT_STARTED | Consent, content safety, cost/resource budgets and artifact tests |

## C. TIGER AI — Codex-like engineering workflow (C5 dependency)

| ID | Capability | Current status | Acceptance evidence required |
|---|---|---|---|
| CODE-01 | GitHub OAuth/App with least-privilege scopes | NOT_STARTED | Installation, token expiry/revocation and permission tests |
| CODE-02 | Repository tree, AGENTS.md and instruction discovery | NOT_STARTED | Monorepo/large-repo fixtures and path-boundary tests |
| CODE-03 | Issue analysis and implementation plan | NOT_STARTED | Traceable plan linked to issue and changed files |
| CODE-04 | Isolated branch/worktree checkout | NOT_STARTED | Concurrent workspace and cleanup tests |
| CODE-05 | File editing with patch/diff constraints | NOT_STARTED | Path traversal, symlink, binary and patch integrity tests |
| CODE-06 | Sandboxed tests, lint, static analysis | BLOCKED | Enforced container/VM boundary, CPU/RAM/disk/PID/time/network limits |
| CODE-07 | Test output capture and artifact retention | NOT_STARTED | Redaction, bounded logs and tenant access tests |
| CODE-08 | Diff review and risk classification | NOT_STARTED | Secret scan, dangerous-change and reviewer evaluation |
| CODE-09 | Pull request creation/update | NOT_STARTED | Branch-only PR flow; main remains untouched |
| CODE-10 | Autonomous repair loop (fail → diagnose → patch → retest) | NOT_STARTED | Bounded iteration count, no hidden approvals, complete audit trail |

## D. TIGER CLOUD — control plane and tenant platform (C1/C2/C7/C8)

| ID | Capability | Current status | Acceptance evidence required |
|---|---|---|---|
| CLD-01 | Tenant-authenticated service/deployment registry | CI_VERIFIED | Live PostgreSQL tenant-isolation test |
| CLD-02 | PostgreSQL migrations, RLS and least-privilege roles | CI_VERIFIED | Production role rehearsal and independent review |
| CLD-03 | Append-only audit records | CI_VERIFIED | External immutable retention and tamper drill |
| CLD-04 | PostgreSQL backup and disposable restore verification | CI_VERIFIED | Encrypted off-host backup and timed restore drill |
| CLD-05 | Local/S3-compatible object-store adapters | CI_VERIFIED | Real persistent bucket integration |
| CLD-06 | Tenant storage quota, inventory and reconciliation | CI_VERIFIED | Crash-injection and drift recovery tests on live store |
| CLD-07 | Dashboard overview, model/host, deployments, audit and storage views | IN_PROGRESS | All APIs wired; independent panel failures handled; Android/browser QA |
| CLD-08 | Tenant/user administration, role-based access and quota controls | NOT_STARTED | Admin RBAC and cross-tenant penetration tests |
| CLD-09 | Settings/secrets lifecycle and rotation | NOT_STARTED | Secret manager integration, rotation and redaction tests |
| CLD-10 | Rate limiting, abuse controls and API quotas | NOT_STARTED | Load/abuse tests and documented limits |

## E. TIGER CLOUD — compute, model serving and GPU operations (C3/C4/C9/C12)

| ID | Capability | Current status | Acceptance evidence required |
|---|---|---|---|
| GPU-01 | Host enrollment, heartbeat and hardware reporting | CI_VERIFIED | Real host enrollment and host-loss recovery |
| GPU-02 | Durable resource scheduler and reservation leases | CI_VERIFIED | Multi-node concurrency/load/chaos tests |
| GPU-03 | NVIDIA driver/toolkit and GPU passthrough | BLOCKED | Real compatible GPU node; verify nvidia-smi in container |
| GPU-04 | GPU/VRAM telemetry, utilization and alerts | IN_PROGRESS | Live time-series metrics, thresholds and alert delivery |
| GPU-05 | Persistent model artifact and runtime-weight volumes | IN_PROGRESS | Reboot/redeploy persistence and checksum audit |
| MOD-01 | Tenant model catalog, manifests and licensing metadata | CI_VERIFIED | Operator license/provenance approval process |
| MOD-02 | Allowlisted model download and SHA-256 verification | CI_VERIFIED | Real approved upstream artifact acquisition |
| MOD-03 | Tenant-safe model activation and private Ollama runtime | CI_VERIFIED | Activation on real GPU host and restart recovery |
| MOD-04 | OpenAI-compatible API bridge to TIGER AI | CI_VERIFIED | Live planner request and streamed completion |
| MOD-05 | Model warm-up, unload, eviction and node drain | NOT_STARTED | Memory-pressure and graceful shutdown tests |
| MOD-06 | Model performance/evaluation (latency, tokens/sec, quality) | BLOCKED | Real model/host benchmark and repeatable task suite |
| MOD-07 | Multi-GPU sharding and non-NVIDIA adapters | DEFERRED | Per-runtime compatibility and distributed failure tests |

## F. TIGER CLOUD — deployment engine (C6/C10)

| ID | Capability | Current status | Acceptance evidence required |
|---|---|---|---|
| DEP-01 | Deployment metadata and lifecycle contract | CI_VERIFIED | State transitions tied to real execution |
| DEP-02 | Durable tenant deployment-job queue | CI_VERIFIED | Latest queue CI and PostgreSQL claim-race evidence |
| DEP-03 | Supervised worker polling, lease renewal and graceful shutdown contract | IN_PROGRESS | Configured worker daemon, trusted executor factory, PostgreSQL lease-renewal/recovery tests and crash drills |
| DEP-04 | Isolated source build executor | BLOCKED | Provisioned gVisor/Kata runtime, hostile-build isolation tests and no host Docker socket; policy contract: TIGER_CLOUD_BUILD_SANDBOX.md |
| DEP-05 | Tenant-scoped content-addressed artifact storage, SHA-256 verification, versioned HMAC keyring and durable tenant-scoped attestation metadata and authenticated read API | IN_PROGRESS | Managed secret-manager/KMS integration and rotation rehearsal, signed OCI provenance, immutable promotion and tenant-scoped registry API |
| DEP-06 | Container launch with resource/network policy | BLOCKED | Real isolated container host and policy enforcement |
| DEP-07 | Health-gated deployment activation | NOT_STARTED | Readiness/liveness checks and traffic switch test |
| DEP-08 | Rollback and failed-release recovery | NOT_STARTED | Revert to last known-good release under injected failure |
| DEP-09 | Deployment logs, artifacts and lifecycle audit | IN_PROGRESS | Tenant-safe streaming, retention and redaction |

## G. TIGER CLOUD — storage, reliability and operations (C11/C14)

| ID | Capability | Current status | Acceptance evidence required |
|---|---|---|---|
| OPS-01 | Persistent PostgreSQL and object storage | IN_PROGRESS | Live external durable targets and restart test |
| OPS-02 | Scheduled encrypted off-site PostgreSQL backup worker, S3-compatible streamed read-back verification and remote retention | IN_PROGRESS | Live independent bucket/IAM/KMS, remote restore drill and measured RPO/RTO |
| OPS-03 | Tenant object reconciliation, crash-injection recovery tests and fsync-backed local atomic storage | IN_PROGRESS | Full mutation-boundary fault matrix, scheduled live reconciliation and exact usage on a real persistent store |
| OPS-04 | Central metrics, logs, traces and dashboards | IN_PROGRESS | Correlated tenant-safe telemetry from live services |
| OPS-05 | Alert routing and incident response runbooks | NOT_STARTED | Simulated incidents and alert acknowledgement |
| OPS-06 | Security/dependency/container scanning | NOT_STARTED | CI gates, SBOM, image scanning and remediation policy |
| OPS-07 | Disaster recovery and regional recovery | NOT_STARTED | Documented and rehearsed recovery procedure |
| OPS-08 | Data retention, deletion and export | IN_PROGRESS | End-to-end tenant data lifecycle verification |
| OPS-09 | Capacity, cost and quota observability | IN_PROGRESS | Measured usage per tenant and budget alerts |

## H. Migration and product delivery

| ID | Capability | Current status | Acceptance evidence required |
|---|---|---|---|
| MIG-01 | Render-to-TIGER CLOUD service inventory and migration plan | NOT_STARTED | Inventory, data mapping and dependency report |
| MIG-02 | Data migration rehearsal and integrity comparison | NOT_STARTED | Repeatable dry-run with checksums and rollback |
| MIG-03 | Traffic cutover and DNS/TLS validation | BLOCKED | Explicit cutover approval and production readiness |
| MIG-04 | Rollback to existing service | NOT_STARTED | Tested rollback with measured recovery time |
| PROD-01 | Reproducible deployment and environment configuration | IN_PROGRESS | Clean-room deployment from documented secrets/config |
| PROD-02 | Android/mobile client acceptance | IN_PROGRESS | Device test on target Android hardware |
| PROD-03 | User documentation, support and incident procedures | NOT_STARTED | Published runbooks and tested support workflow |
| PROD-04 | Free-tier and paid-resource policy | CI_VERIFIED | Explicit approval for every billable resource; no unlimited-free claims |

## I. Explicit dependencies and blockers

1. **C5 / CODE-06 and DEP-04:** a secure execution boundary must exist before untrusted repository code or builds run. Never mount the public API's host Docker socket into a worker.
2. **C3/C4 / GPU-03 and MOD-06:** a real compatible host with measured RAM, VRAM, disk and persistent storage is required for live model activation and inference. Software cannot manufacture physical compute.
3. **C10 / DEP-03–DEP-08:** queue metadata is not a deployment engine. A supervised worker, isolated builder/launcher, health checks and rollback must be delivered and tested.
4. **C11 / OPS-01–OPS-03:** CI PostgreSQL and local filesystem tests do not prove production durability. Live external targets and crash injection are required.
5. **C13 / MIG-01–MIG-04:** migration remains last; retain the existing service as fallback until explicit cutover approval.
6. No paid GPU, storage, hosting or API resource may be provisioned without explicit approval of provider, region, pricing and expected recurring cost.

## J. Completion policy

- Do not merge PR #7 or update `main` as part of routine implementation.
- Every implementation change must include focused tests and a CI run; failed CI must be fixed before the item advances.
- A feature is not complete if its UI is a placeholder, its API is mocked, or its required external service is absent.
- Keep blocked work visible and continue on independent unblocked work.
- Update this register, `DEVELOPMENT_ROADMAP.md`, `PROGRESS.md` and `AUTONOMOUS_CHECKPOINT.json` together when status materially changes.
