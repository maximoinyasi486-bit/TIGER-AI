# TIGER AI Development Roadmap

The target is Manus + Codex capability, delivered in verifiable stages. A roadmap item is not complete merely because it is documented.

## Phase 0 — Foundation (current)
- [x] Create isolated development branch.
- [x] Establish agent safety and repository rules.
- [x] Document target architecture and roadmap.
- [x] Add runnable API health endpoint and tests.
- [x] Add CI workflow and verify it runs.
- [x] Record actual repository state and setup instructions.

**Exit criteria:** clean install, API starts, health test passes, CI is green.

## Phase 1 — Working task workspace
- [x] Mobile-first dashboard with auth, tasks, plans, events, approvals, authenticated SSE progress and workspace artifact upload/list/download; accessibility/device testing and deployed worker remain pending.
- [x] Task create/list/detail APIs.
- [x] Persistent task state and event history (SQLite single-process foundation).
- [x] Task lifecycle updated_at, cursor-paginated event history, durable checkpoint storage, failed-task resume and authenticated SSE event replay.
- [x] Cancellation endpoint, bounded runtime budgets, cooperative worker execution, lease heartbeats/fencing, expired-worker recovery, safe classified retries, checkpoint resume and cooperative cancellation of active tool coroutines (forceful termination of non-cooperative external processes remains a later sandbox gate).
- [x] Authentication and user/workspace isolation (development foundation; production hardening remains).
- [x] Opt-in same-process background worker for tasks with persisted plans (SQLite single-process only; external process supervision/shared DB pending).

**Exit criteria:** a user can create, monitor, cancel, and retrieve a task safely.

## Phase 2 — Agent brain and model routing
- [x] Provider interface and capability registry.
- [x] Capability-aware model router and configurable OpenAI-compatible local/self-hosted endpoint adapter (live connectivity and hosted quota verification remain).
- [x] Model-backed structured planner with dependency validation and workspace-scoped plan persistence (live model output evaluation remains).
- [x] Memory scoped by user/project with deletion and retention controls (authenticated CRUD, tenant isolation, 1–365 day retention, expiry cleanup, credential-like value rejection, bounded authenticated planner context and mobile dashboard controls; independent privacy review and export remain).
- [x] Graceful no-provider behavior returns an explicit unavailable response; no fake plan is generated.
- [x] Authenticated provider status endpoint reports configuration and registered capabilities without secrets; connectivity is labeled unverified and no probe is run.

**Exit criteria:** a task can be planned through a configured model adapter, with provider failures handled honestly.

## Phase 3 — Manus-like execution
- [ ] Research and source-verification agent (implemented increments: optional allowlisted DuckDuckGo search, bounded fetch/collect, dependency-scoped evidence dossier and optional model-backed cited synthesis; live proxy/model validation and independent source verification pending).
- [x] Read-only browser navigation foundation: `browser.open_page` uses the mandatory HTTPS research proxy and exact-host allowlist, with per-task bounded in-memory session history; no cookies, JavaScript, downloads or persistent profiles.
- [ ] Full interactive browser agent (JavaScript, click/form interaction, downloads, durable profile isolation, and live proxy validation) remains pending.
- [x] Bounded read-only PDF/DOCX/XLSX extraction plus authenticated workspace artifact upload/list/download; GitHub Actions run `48348463964` passed 151 tests. Generated report packaging, conversion/export and OCR remain pending.
- [x] Typed allowlisted tool gateway with Pydantic argument validation, bounded time/results, approval queue, redaction and authenticated decision API.
- [x] Progress streaming, durable checkpoints and approval-gated cited research-report publishing implemented; end-to-end live proxy/model task evidence remains pending.

**Exit criteria:** complete a bounded research/browser task and provide verifiable artifacts and citations.

## Phase 4 — Codex-like engineering
- [ ] GitHub OAuth/app integration with least-privilege scopes.
- [ ] Repository tree and instruction-file inspection.
- [ ] Issue/task analysis and implementation planning.
- [ ] Branch-scoped code editing.
- [ ] Sandboxed tests, linting, and static analysis.
- [ ] Diff review and pull-request creation.

**Exit criteria:** implement a small real issue on a branch, run tests, and open a reviewable PR without touching main.

## Phase 5 — Reliability and safety
- [ ] Multi-agent delegation with explicit roles and budgets.
- [ ] Retry policy, failure classification, resumable checkpoints.
- [ ] Security review, dependency scanning, and secret redaction.
- [ ] Evaluation suite for task success and tool correctness.
- [ ] Audit trail and user-visible approval queue.

**Exit criteria:** recover safely from representative tool/model/test failures and demonstrate tenant isolation.

## Phase 6 — Multi-user beta
- [ ] User accounts, workspace membership, quotas, and billing-ready usage accounting (no paid billing dependency initially).
- [ ] Background workers and durable queue.
- [ ] Backups, retention, monitoring, and incident procedures.
- [ ] Deployment documentation and reproducible environment.

**Exit criteria:** isolated beta users can run bounded tasks with observability and documented service limits.

## Phase 7 — Advanced capabilities
- [ ] Spreadsheet/data-analysis agent.
- [ ] Long-running project workflows.
- [ ] Scheduled tasks and notifications.
- [ ] Optional voice and image workflows.
- [ ] Plugin/tool marketplace with permission review.

**Exit criteria:** each advanced capability has independent tests, permissions, and resource budgets.

## Resource policy
Prioritize small models and remote inference where free access is available. Keep the Android 4GB device as a dashboard/control client. Do not promise unlimited free compute, permanent free hosting, or fully autonomous 24/7 operation.


## Verified checkpoint — 2026-12-09
The persistent task workspace API and SQLite event history passed GitHub Actions run `48311697485`. Authentication, tenant isolation, background execution, runtime budget enforcement, retries, and resumability remain open gates; do not expose this development API as a multi-user production service yet.


## Authentication checkpoint — 2026-12-09
- [x] Registration/login with salted PBKDF2 password hashes and signed expiring bearer tokens.
- [x] Authenticated task APIs scoped to a user's workspace.
- [x] Cross-user read, event, and cancellation isolation tests passed (CI runs `48312934865` and `48312941154`).
- [ ] Production auth hardening (rate limits, email verification/recovery, token revocation/refresh) and security review.
- [ ] Resume/checkpoint support, background workers, runtime budget enforcement, and dashboard remain open.

Deployment requirement: configure `TIGER_AI_AUTH_SECRET` with a random secret of at least 32 bytes. SQLite remains single-process only; do not enable multi-worker production deployment until moved to a shared database.


## Session revocation checkpoint — 2026-12-09
- [x] Added logout with persistent account-wide bearer-token revocation and regression tests.
- [ ] Rate limiting, email verification/recovery, refresh-token rotation, and security review remain open.
- [ ] Event pagination, task lifecycle timestamps, durable checkpoints, and runtime budget enforcement remain open.


## Runtime budget foundation — 2026-12-09
- [x] Added a reusable execution-budget tracker that checks step, tool-call, retry, and accumulated wall-clock limits before operations.
- [x] Added JSON-safe budget snapshots and restore support so counters and elapsed time can be carried in durable checkpoints.
- [x] Added tests for exhausted limits, zero allowances, invalid checkpoint counters, and resumed elapsed-time enforcement.
- [x] GitHub Actions Backend CI run [48315310656](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48315310656) passed: 38 tests, 5 warnings.
- [ ] The tracker is not yet wired into a background worker; end-to-end execution, cancellation during an in-flight tool, worker retries and crash-safe resume remain open.


## Durable worker lifecycle foundation — 2026-12-09
- [x] Added atomic SQLite task claiming using a write transaction so concurrent workers do not claim the same queued task.
- [x] Added exact checkpoint lookup by checkpoint ID, scoped to the task owner and workspace.
- [x] Added a cooperative `TaskWorker` that transitions queued → planning → running → succeeded/failed, restores checkpoint state, and persists lifecycle events.
- [x] Added a task execution context for budget snapshots, bounded checkpoint writes, and owner cancellation checks between executor operations.
- [x] Added worker tests for successful execution, exact checkpoint resume after failure, cancellation, budget exhaustion, and duplicate claims.
- [x] Backend CI run [48316327692](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48316327692) passed: **43 tests, 5 warnings**.
- [ ] Production worker process supervision, leases/heartbeats, recovery of tasks stranded by process death, in-flight tool interruption, and automatic retry classification remain incomplete.
- [ ] No real model inference or built-in planner/tool adapter is claimed; the worker accepts an injected executor.


### Supervised polling loop — 2026-12-09
- [x] Added `TaskWorker.serve(stop_event)` to poll durable queued tasks until graceful shutdown is requested.
- [x] Poll interval is bounded (0.05–30 seconds); idle polling waits on the stop event rather than busy-spinning.
- [x] Added tests for polling execution, graceful shutdown and invalid poll intervals.
- [x] CI run [48316753254](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48316753254) passed: **45 tests, 5 warnings**.
- [ ] A process supervisor, lease/heartbeat, stale-claim recovery and a production executor factory are still required before calling this an always-on deployed worker.


### Worker leases and crash recovery — 2026-12-09
- [x] Added migration-safe lease owner, expiry and attempt-count columns to SQLite task records.
- [x] Queue claims now atomically assign a worker lease; active workers renew leases through heartbeat calls.
- [x] Worker lifecycle writes are fenced by lease ownership and expiry, preventing an expired worker from committing stale state.
- [x] Expired tasks with a durable checkpoint are re-queued against the exact latest checkpoint; expired tasks without a checkpoint fail closed instead of silently replaying unknown side effects.
- [x] Added regression tests for lease renewal, checkpoint-based stale recovery, no-checkpoint failure and stale-worker fencing.
- [x] Backend CI run [48318277339](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48318277339) passed: **48 passed, 5 warnings, 2.28 seconds**.
- [ ] Long-running executors must heartbeat during tool operations; a blocked external call cannot be forcibly stopped by this cooperative worker.
- [ ] Process supervision, production executor factory, shared multi-process database, classified retries and always-on deployment remain incomplete.


### Lease/checkpoint fencing follow-up — 2026-12-09
- [x] Normalized lease-expiry comparisons to UTC ISO timestamps and fenced checkpoint writes inside a write transaction.
- [x] Regression test confirms an expired worker cannot persist a checkpoint after recovery.
- [x] Backend CI run [48318704764](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48318704764) passed: **49 passed, 5 warnings, 2.24 seconds**.
- [ ] Lease safety remains cooperative; long-running executor adapters must heartbeat during tool calls and external side effects need idempotency controls.


### OpenAI-compatible inference adapter — 2026-12-09
- [x] Added an HTTPX-based chat-completions adapter with optional bearer token, bounded timeout, environment-based configuration and safe error redaction.
- [x] Supports base URLs with or without the standard /v1 path, including Ollama's OpenAI-compatible API.
- [x] Added tests for request payloads, model identity, token usage, unsupported capabilities, malformed responses, auth-header handling and missing configuration.
- [x] Backend CI run [48319350638](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48319350638) passed: **55 passed, 5 warnings, 2.59 seconds**.
- [ ] Live inference connectivity, real provider quota behavior and runtime planner integration are not yet verified. The adapter's mocked tests do not prove a remote model is reachable.


### Model-backed planner foundation — 2026-12-09
- [x] Added ModelBackedPlanner, which requests strict JSON plans from the configured ModelRouter and refuses malformed output.
- [x] Added dependency declarations to plan steps and validation for unique IDs, known dependencies, self-dependencies and dependency cycles.
- [x] Added tests for valid model output, malformed output and dependency graph failures.
- [x] Backend CI run [48319996956](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48319996956) passed: **59 passed, 5 warnings, 1.75 seconds**.
- [ ] Live model-generated planning, persisted plan state, step execution, approval queue integration and supervisor recovery remain incomplete.


### Persisted task planning API — 2026-12-09
- [x] Added workspace-scoped plan persistence and retrieval in SQLite, including task-plan lifecycle events.
- [x] Added authenticated POST and GET task-plan endpoints. Planning is allowed only while a task is queued; the task is not falsely marked executed.
- [x] No-provider configuration returns HTTP 503 rather than creating a fabricated plan; provider failures and invalid plans are mapped to explicit errors.
- [x] Backend CI run [48320551212](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48320551212) passed: **62 passed, 5 warnings, 2.73 seconds**.
- [ ] Live provider connectivity, planner output quality evaluation, supervisor step execution, approval queue and resume of partially executed plans remain incomplete.


## Supervisor and approval checkpoint — 2026-12-09
- [x] Dependency-aware supervisor executes only registered tools, enforces step/tool budgets, and checkpoints completed steps.
- [x] Approval-required steps pause before dispatch. Owners can approve to resume from an exact checkpoint or reject to cancel.
- [x] Approval arguments are redacted before persistence/display; workspace scoping and replay protection are covered by tests.
- [x] Supervisor CI run [48321996435](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48321996435) passed: 72 tests.
- [x] Approval workflow CI run [48323377847](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48323377847) passed: 75 tests.
- [ ] Production tool registrations, approval UI, live provider verification, process supervision, shared database, automatic classified retries, and deployment remain open.


### One-time approval and executor wiring — 2026-12-09
- [x] Added a canonical executor factory that binds workspace-scoped plan retrieval to exact, one-time approval consumption.
- [x] Approval payload matching uses canonical JSON arguments; successful use transitions the request to `consumed`, preventing replay.
- [x] CI run [48324415368](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48324415368) passed: **75 passed, 5 warnings, 3.94 seconds**.
- [ ] A supervised process entrypoint, live model endpoint, real tool registrations and production dashboard remain open.


### Bounded safe retries — 2026-12-09
- [x] Worker retries only an explicitly classified failure guaranteed to occur before side effects.
- [x] Retry attempts consume the configured budget and resume from a checkpoint containing the exact progress and budget counters.
- [x] Budget exhaustion fails closed; unknown exceptions and ambiguous timeouts are not retried.
- [x] Backend CI run [48325115757](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48325115757) passed: **78 tests, 5 warnings, 4.54 seconds**.
- [ ] Production adapters must implement the safe classification and idempotency policy before relying on retries for external actions.


### Mobile-first dashboard — 2026-12-09
- [x] Dashboard served at `/` supports registration/login/logout, task create/list/detail, event history, plan generation, cancellation and checkpoint resume.
- [x] Pending approvals can be explicitly approved or rejected from the dashboard.
- [x] CI run [48325908493](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48325908493) passed: **80 tests, 5 warnings, 6.67 seconds**.
- [ ] Live progress streaming, artifact workspace, accessibility/device testing and deployed worker integration remain.


### Workspace file tools — 2026-12-09
- [x] Added workspace-scoped text read/list/write tools with trusted server context.
- [x] Path traversal, absolute paths, symlinks, credential files and oversized text are blocked; writes require explicit approval.
- [x] CI run [48326652572](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48326652572) passed: **85 tests, 5 warnings, 3.49 seconds**.
- [ ] Upload/download, document parsing, artifact storage, browser automation and research tools remain.


### Opt-in worker and tool-catalog-aware planning — 2026-12-09
- [x] FastAPI can start/stop a cooperative worker in the same process with `TIGER_AI_ENABLE_WORKER=true`.
- [x] Plan workers claim only tasks whose plans have been persisted; tasks without plans remain queued.
- [x] Model-backed planner receives the registered tool catalog and rejects unregistered tool names.
- [x] CI run [48327821817](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48327821817) passed: **90 tests, 9 warnings, 4.18 seconds**.
- [ ] Separate process supervision and shared-database multi-worker deployment remain future gates.


### End-to-end approved workspace file task — 2026-12-09
- [x] Verified task creation → persisted plan → worker pause → explicit approval → one-time approval consumption → workspace file write → task success.
- [x] CI run [48328361786](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48328361786) passed: **91 tests, 9 warnings, 4.43 seconds**.
- [ ] Web research/browser, uploads/downloads, artifacts and live model inference remain separate milestones.


### Research tool foundation — 2026-12-09
- [x] Added typed `research.fetch_page` and `research.collect_sources` read-only gateway tools; collect_sources fetches up to five unique sources concurrently. Tools register only when an explicit HTTPS egress proxy and exact hostname allowlist are configured.
- [x] URL validation rejects non-HTTPS schemes, IP literals, local/internal hostnames, embedded credentials, non-standard ports and hosts outside the exact allowlist.
- [x] Redirects are rejected; only HTML/plain text is accepted; response bytes, extracted text and request time are bounded; scripts and embedded active content are not executed.
- [x] Returned evidence includes canonical URL, title, retrieval timestamp, stable citation ID, SHA-256 content hash and an explicit untrusted-content marker.
- [ ] The configured egress proxy must enforce DNS/IP egress restrictions for private, loopback, link-local, multicast and reserved IPv4/IPv6 ranges. This policy and live proxy connectivity have not yet been independently verified; no direct-network fallback is allowed.
- [ ] Multi-source synthesis, independent source verification, final cited reports, artifact storage and isolated browser automation remain incomplete.
- [x] Backend CI run [48333396725](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48333396725) passed: **106 tests, 9 warnings, 5.00 seconds**. An earlier run failed due to a missing `asyncio` import in the concurrency increment; the fix was applied and verified by the passing run.\n

### Document extraction checkpoint — 2026-12-09
- [x] Workspace document extraction for PDF, DOCX and XLSX passed CI run [48346227985](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48346227985): **138 passed, 9 warnings, 5.94 seconds**.
- [ ] Upload/download, persistent artifact storage and artifact delivery remain required for the Phase 3 exit criteria.


### Workspace artifacts checkpoint — 2026-12-09
- [x] Authenticated workspace upload/list/download APIs store files under per-workspace directories, enforce 10 MiB per-file and 100-file workspace limits, reject executable/active-content extensions and return downloads as attachments.
- [x] Mobile dashboard exposes file selection, upload, listing and authenticated download actions.
- [x] GitHub Actions Backend CI run [48348463964](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48348463964) passed **151 tests, 9 warnings, 6.95 seconds**.
- [ ] Device/accessibility testing, generated artifact packaging/conversion/export, OCR and deployed worker integration remain open.


### Uploaded-document extraction integration — 2026-12-09
- [x] Registered typed read-only `workspace.artifact.extract` for uploaded PDF, DOCX and XLSX artifacts; it uses the same bounded parsers and marks extracted content untrusted.
- [x] Artifact download and extraction verify file size and SHA-256 against stored metadata before use.
- [x] Internal artifact storage is hidden from and blocked to generic workspace text-file tools.
- [x] CI run [48350600954](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48350600954) passed **156 tests, 9 warnings, 5.53 seconds**. The task tool gateway now exposes `workspace.artifact.create_text` for approval-gated Markdown, CSV and plain-text deliverables.


### Dashboard accessibility foundation — 2026-12-09
- [x] Added visible keyboard focus indicators for interactive controls, polite live announcements for key workspace status counters, and reduced-motion preferences.
- [x] Dashboard accessibility affordance test is included in CI run `48349986199` (**155 passed**).
- [ ] Full screen-reader, contrast, keyboard-flow and real Android device/browser testing remains outstanding.


### Approval-gated generated text deliverables — 2026-12-09
- [x] Registered `workspace.artifact.create_text` as a typed reversible tool requiring explicit user approval before saving a Markdown, CSV or plain-text artifact.
- [x] Generated text content is limited to 48 KiB and stored in the same integrity-checked workspace artifact library for dashboard download.
- [x] Regression test proves unapproved creation pauses with `ApprovalRequired`, approved creation stores the file and the artifact can be downloaded with integrity validation.
- [x] GitHub Actions run [48350600954](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48350600954) passed **156 tests, 9 warnings, 5.53 seconds**.
- [ ] PDF export, richer report rendering, spreadsheets generated from data and full task-to-report citation packaging remain open.


### Approval-gated cited research report publishing — 2026-12-09
- [x] Added `research.publish_report`, which packages a completed model synthesis with its completed evidence dossier into a downloadable Markdown artifact.
- [x] Validates that both inputs are completed declared dependencies, report citations exactly match dossier source IDs, and source URLs are HTTPS.
- [x] Includes source titles, URLs, retrieval timestamps, model identity and explicit verification limitations; artifact creation requires the normal user approval workflow.
- [x] Added regression coverage for successful packaging, approval enforcement, dependency scoping and citation validation.
- [ ] Live provider quality, independent fact-checking, real proxy egress validation and end-user Android accessibility testing remain outstanding.


### Research report publishing and phase-gate reconciliation — 2026-12-09
- [x] Added approval-gated `research.publish_report` to package a completed model synthesis and evidence dossier into a downloadable Markdown artifact; citations are checked against the dossier and source metadata/verification limits are included.
- [x] Backend CI run [48354174045](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48354174045) passed: **158 tests, 9 warnings, 7.74 seconds**.
- [x] Reconciled the canonical project blueprint and Manus capability coverage with the implemented artifact/report pipeline; current active delivery gate is Phase 3 Manus execution.
- [ ] Live egress-proxy DNS/IP policy and connectivity, live model inference/quota behavior, independent fact verification, and a complete real-world research-to-artifact run remain unverified.
- [ ] Codex Phase 4 must wait until the Phase 3 end-to-end exit criteria have verifiable evidence.


### Research egress client hardening — 2026-12-09
- [x] Shared strict HTTPS proxy validation across page fetching and DuckDuckGo search clients; normalized hostnames and exact allowlist entries.
- [x] Added regression tests for HTTP proxy URLs, embedded credentials, non-standard ports, query/fragment injection and hostname case/trailing-dot normalization.
- [x] CI run [48355536771](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48355536771) passed: **159 tests, 9 warnings, 10.41 seconds**.
- [ ] Verify actual deployed egress proxy DNS/IP enforcement, private/loopback/link-local/multicast/reserved address blocking, DNS rebinding resistance and live allowlisted HTTPS connectivity. MockTransport tests do not establish network-layer safety.


---

# TIGER CLOUD — Self-hosted infrastructure roadmap (2026-12-10)

This roadmap extends the existing TIGER AI Manus/Codex plan. It does not mark existing work complete a second time and does not replace the current backend. The goal is to own the orchestration, deployment, model-serving, storage interfaces, security policy, and user experience while using audited open-source components where appropriate.

## Product principles
1. **Self-hosted inference by default:** TIGER-controlled model runtime; no mandatory third-party inference API. Open-weight model licenses and redistribution terms must be checked per model.
2. **Free-tier-first, not free-compute fiction:** no paid resources, upgrades, purchases, or billable deployments without explicit user approval. Free tiers can sleep, impose quotas, change terms, or disappear. No unlimited-usage promise.
3. **Own the control plane, reuse safe components:** build TIGER orchestration and management code; use maintained components such as Docker, PostgreSQL, llama.cpp/Ollama, and S3-compatible storage rather than reimplementing container runtimes, databases, or GPU kernels.
4. **Separate control plane from compute plane:** cloud control APIs must not expose host Docker sockets or execute untrusted code on the public API host. Model inference and coding sandboxes are isolated services.
5. **Evidence before status:** a documented feature is planned, not implemented. A deployment is complete only after a live health check and task/inference smoke test.
6. **Preserve compatibility:** existing FastAPI backend and provider adapter remain usable; self-hosted model runtime is introduced behind a replaceable provider interface.
7. **Protect main:** all work occurs on feature branches and reviewable PRs. No direct pushes or automatic merges to main.

## Target architecture
- **TIGER Cloud Control Plane:** authenticated service registry, deployment records, configuration validation, health state, resource inventory, and operator dashboard.
- **TIGER Compute Plane:** separately hosted API, model runtime, background workers, and isolated code-execution workers. Each service has explicit CPU/RAM/disk/time budgets.
- **TIGER Model Engine:** model manifest/registry, license metadata, artifact integrity checks, download/cache lifecycle, runtime adapters, streaming inference, context limits, and evaluation harness.
- **TIGER Data Plane:** PostgreSQL as the transactional source of truth; object storage for files/artifacts; optional pgvector for retrieval. Supabase may be used as an initial managed PostgreSQL service, but the schema and repository layer must remain portable to self-hosted PostgreSQL.
- **TIGER Agent Plane:** existing task planner, tool gateway, approvals, memory, event stream, and task worker; progressively wired to verified model inference and sandboxed tools.
- **TIGER Codex Plane:** repository inspection, branch-scoped edits, diff review, tests and PR workflows; all code execution in disposable, resource-limited sandboxes.
- **TIGER Studio:** responsive web/mobile control surface; Android 4GB device remains a client, not the cloud model host.

## Delivery phases and exit gates

### Cloud Phase C0 — Architecture and project controls
- [ ] Keep this roadmap, AGENTS.md, PROGRESS.md, and AUTONOMOUS_CHECKPOINT.json synchronized.
- [ ] Maintain a machine-readable cloud capability inventory with planned/in_progress/verified status.
- [ ] Document service boundaries, threat model, data classification, and free-tier assumptions.
- [ ] Record baseline repository/branch/CI state before infrastructure changes.
**Exit gate:** architecture reviewed; no contradictory status claims; branch and CI evidence recorded.

### Cloud Phase C1 — Cloud Core control plane
- [ ] Define typed service/deployment/resource models and versioned API contracts.
- [ ] Add authenticated service registry and health/heartbeat endpoints.
- [ ] Add deployment state machine (requested, validating, building, deploying, healthy, failed, rolled_back).
- [ ] Add resource quotas and bounded job scheduling; deny deployment when limits are unknown or exceeded.
- [ ] Add operator audit events and safe configuration validation.
- [ ] Add tests for auth, tenant isolation, invalid transitions, timeouts, quota enforcement and failure recovery.
**Exit gate:** local Docker Compose can run the control-plane services; integration tests prove service registration and health transitions. No public deployment is implied.

### Cloud Phase C2 — Persistent data and object storage
- [x] Introduce a database repository interface and PostgreSQL implementation (SQLAlchemy repository with PostgreSQL migrations).
- [x] Preserve SQLite only as a development/test adapter; explicitly prohibit multi-worker production on SQLite.
- [x] Create tenant-scoped migrations for external users, workspaces, tasks, events, checkpoints, approvals, model registry and deployment metadata.
- [x] Add object-storage interface with private local test adapter and S3-compatible implementation.
- [x] Add PostgreSQL backup, disposable restore verification, retention, tenant isolation and audit-integrity tests.
- [x] Keep Supabase optional through standard PostgreSQL connectivity; core data access uses standard PostgreSQL URLs.
**C2 complete — verified 2026-12-10:** CI passed PostgreSQL migrations for external users/workspaces/tasks/events/checkpoints/approvals/model registry, forced tenant RLS under the non-owner runtime role, append-only audit/event/checkpoint guards, composite cross-tenant foreign keys, local/S3 object-store contract tests, PostgreSQL backup and disposable restore verification, and Docker build. Latest runs: [48488589574](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48488589574) and [48488581883](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48488581883), **36 tests passed, 1 warning**. Exit gate satisfied for the C2 persistence/object-storage scope; no live S3 service, production deployment, or live model inference is claimed.

### Cloud Phase C3 — Model Engine and self-hosted inference
- [x] Define a provider/runtime protocol independent of a single inference server.
- [x] Add strict model manifest validation for model ID, pinned revision, license, format, quantization, context length, SHA-256 checksum, RAM/VRAM estimates, runtime and capabilities.
- [x] Implement the first Ollama HTTP runtime adapter with normalized responses, streaming, bounded timeouts, cancellation on stream close and sanitized errors.
- [x] Add authenticated generate and Server-Sent Events endpoints; endpoints stay disabled until a private runtime URL is configured.
- [x] Add deterministic mock-transport tests for generation, streaming, usage metadata and error redaction.
- [x] Add resource-aware model selection with configurable memory headroom and task-capability matching.
- [x] Add a tenant-scoped model artifact cache with streaming installation, total disk quota, SHA-256 verification, atomic replacement, private permissions and explicit deletion; exposed through authenticated upload/delete endpoints.
- [ ] Add a trusted upstream model acquisition/downloader with host allowlisting, license/provenance verification and resumable download.
- [ ] Run a small quantized open-weight coding/instruct model on a controlled host and measure actual RAM/VRAM, disk, cold-start and throughput.
- [ ] Add a reproducible coding-task evaluation set against a live model.
- [x] Keep model weights outside the API container; never assume a free CPU web service can host a large model.
**Exit gate:** a model is loaded on a controlled server and completes a real prompt plus a coding smoke test through TIGER's own endpoint; logs record model identity, latency and resource use without exposing secrets.

### Cloud Phase C4 — Agent runtime integration
- [ ] Connect verified model inference to the existing planner and synthesis adapters.
- [ ] Add structured output validation, prompt/version tracking and model failure handling.
- [ ] Add per-task token, time, step, tool and resource budgets.
- [ ] Add task-level model selection and fallback only to explicitly configured local models.
- [ ] Evaluate hallucination, refusal, tool-call correctness and recovery behavior.
**Exit gate:** end-to-end task creation → model planning → approved tool execution → checkpoint → evidence-backed result passes with live self-hosted inference.

### Cloud Phase C5 — Codex sandbox and repository workflow
- [ ] Finish least-privilege GitHub authentication and repository permission UX.
- [ ] Provide isolated ephemeral workspaces and sandboxed test execution; never mount a public API host Docker socket.
- [ ] Add CPU, RAM, disk, process, wall-clock and network-egress limits.
- [ ] Add branch-scoped multi-file editing, diff inspection, test/lint/type-check and PR creation.
- [ ] Add approval gates for writes, pushes, PR publication and destructive operations.
**Exit gate:** a real bounded repository task is edited and tested in isolation; a reviewable PR is created without touching main.

### Cloud Phase C6 — Deployment and operations
- [ ] Build reproducible Docker images and versioned deployment manifests.
- [ ] Add health/readiness/liveness probes, structured logs and metrics.
- [ ] Add deployment rollback, backup schedules and incident runbooks.
- [ ] Add cost/usage visibility and hard stop controls for any resource with possible charges.
- [ ] Test service restart, worker restart, model reload, backup restore and rollback.
**Exit gate:** a staging deployment survives restart and recovery tests, and no billable resource is enabled without explicit approval.

### Cloud Phase C7 — Studio and developer experience
- [ ] Expose cloud health, model status, task progress, project files and approvals in the responsive dashboard.
- [ ] Add model selection and resource visibility without exposing secrets.
- [ ] Add Android usability, accessibility, reconnect and low-bandwidth tests.
- [ ] Document setup, local development, deployment, backup and recovery.
**Exit gate:** user can manage projects and run a bounded self-hosted model task from Android and desktop.

### Cloud Phase C8 — Production hardening and release
- [ ] Threat-model review and independent security review.
- [ ] Dependency and container image scanning; secret scanning.
- [ ] Tenant-isolation, auth abuse, rate-limit and sandbox escape regression tests.
- [ ] Load tests against measured hardware limits; publish actual concurrency and context limits.
- [ ] Verify model licenses, provenance, checksums and update policy.
- [ ] Produce release checklist, rollback plan and known-limitations document.
**Exit gate:** all release blockers closed, live inference and Codex workflows verified, backups restored successfully, and production readiness evidence attached to a PR.

## Initial service topology
- tiger-api: existing FastAPI application and authenticated public API.
- tiger-control-plane: deployment/service registry and resource management; separate privilege boundary.
- tiger-model-server: isolated self-hosted inference runtime; no public admin endpoint.
- tiger-worker: durable background task worker connected to PostgreSQL/queue.
- tiger-code-sandbox: disposable isolated test/edit execution environment, disabled unless its isolation is verified.
- tiger-postgres: transactional database.
- tiger-object-store: artifacts and model metadata; model weights may use a separate cache/volume.
- tiger-studio: web/mobile dashboard.

## Free-tier deployment strategy
- Develop and test locally/CI first; use free-tier services only for components that fit their memory, disk, runtime and sleep constraints.
- Keep Render as the existing backup until a replacement has passed live health and inference tests.
- A free database does not provide model compute. A free CPU application host is not assumed to have enough RAM/VRAM for a 9B model.
- Model weights are large artifacts; measure download size, disk quota, cold-start time and memory before choosing a host.
- Do not promise always-on availability, unlimited inference, or permanent free hosting.
- If no suitable free model host exists, keep the model server runnable locally or on an explicitly approved machine; do not silently switch to paid compute or a paid inference API.

## Global definition of done
A phase is complete only when implementation, unit/integration/security tests, documentation, live evidence where applicable, resource measurements, and checkpoint updates agree. A green mocked test suite does not prove live deployment or real inference. main is protected until the user authorizes a merge after review.


## Monorepo structure decision — independent TIGER CLOUD project

TIGER AI and TIGER CLOUD live in one Git repository but are separate projects with independent build/test/deploy boundaries.

- `backend/`, `tiger-ai/` and existing agent modules remain TIGER AI product code.
- `tiger-cloud/` is the independent TIGER CLOUD Python project, with its own `pyproject.toml`, `src/tiger_cloud/`, `tests/`, `Dockerfile`, and configuration.
- Cross-project communication uses versioned HTTP APIs and service authentication; no imports of internal modules across project boundaries.
- Each project can be built and deployed independently. Shared repository-level CI may orchestrate both, but project-specific test commands remain isolated.
- TIGER CLOUD's first scaffold exposes health/version endpoints and typed domain contracts only. Its registry is not yet persistent, and no real deployment orchestration or model serving is claimed.
- Future model runtime, database, scheduler and sandbox services remain separately isolated components, not bundled into the public control-plane process.

Recommended build context from repository root:
`docker build -f tiger-cloud/Dockerfile -t tiger-cloud:dev .`

Local development:
`cd tiger-cloud && pip install -e '.[dev]' && uvicorn tiger_cloud.app:app --reload --port 8001`


## TIGER CLOUD C3 verified checkpoint — 2026-12-10

- [x] Added allowlisted HTTPS model acquisition with strict host/redirect validation, bounded streaming, tenant-scoped cache and SHA-256 verification.
- [x] Added authenticated Ollama health/capability probe; raw runtime URLs and upstream error bodies are not exposed.
- [x] Added tenant-owned model registry APIs and durable SQL storage with tenant-unique public model identifiers.
- [x] Model generation/streaming now require tenant ownership, a declared coding/chat capability, and confirmation that the mapped runtime model is actually loaded.
- [x] Runtime model inventory is filtered to the requesting tenant's registered models.
- [x] Added an isolated model-runtime Compose template: Ollama port is not published, image digest must be supplied, and CPU/RAM limits are mandatory measured inputs.
- [x] GitHub Actions run [48501203413](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48501203413) passed **77 tests**, PostgreSQL migrations, least-privilege role provisioning, backup/restore and independent Docker image build.
- [ ] A production model host is not provisioned. No real model artifact has yet been activated on a controlled host, and live inference/coding quality/performance remain unverified.
- [ ] Next C3 gate: acquire and activate a license-verified quantized coding model on controlled hardware; record RAM/VRAM, disk, cold start and tokens/second before C4 integration.
- [ ] Keep PR #7 Draft and `main` unchanged until the live-model and remaining roadmap exit gates are satisfied.


### C3 artifact quota isolation — 2026-12-10
- [x] Added independent global and per-tenant model artifact cache quotas; a tenant cannot consume another tenant's per-tenant allowance.
- [x] Added regression tests for tenant quota enforcement and configuration bounds.
- [x] GitHub Actions run [48501677540](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48501677540) passed **79 tests**, PostgreSQL migrations, role provisioning, backup/restore and Docker build.
- [ ] Live model host, verified model activation and inference evaluation remain open.


### C3 verified tenant GGUF activation — 2026-12-10
- [x] Added `POST /api/v1/models/{model_id}/activate`: validates tenant ownership, re-hashes the tenant artifact, imports it through the private Ollama API and assigns a deterministic tenant-specific runtime alias.
- [x] Registry status becomes `ready` only after Ollama confirms model creation; generate/stream reject models that have not completed activation.
- [x] Shared the artifact volume read-only with Ollama and blocked symlink traversal across tenant cache paths.
- [x] GitHub Actions run [48503205253](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48503205253) passed **88 tests**, PostgreSQL migrations, least-privilege role provisioning, backup/restore and Docker build.
- [ ] No production model host or real upstream model artifact has been provisioned; live inference and coding-quality measurements remain open.


### C3 measured hardware activation gate — 2026-12-10
- [x] Activation requires an operator-supplied measured RAM budget and rejects manifests whose RAM/VRAM requirements exceed the configured host budget.
- [x] The isolated Compose template requires the model host RAM budget and allows explicit VRAM budget configuration.
- [x] GitHub Actions run [48503681608](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48503681608) passed **90 tests**, PostgreSQL migrations, least-privilege role provisioning, backup/restore and Docker build.
- [ ] Host inventory: Render currently has only the older `tiger-ai-api-free` service on `feature/backend-ollama-deployment` and no Postgres instance; Railway has no connected projects. No suitable model host is provisioned.
- [ ] Next C3 exit gate remains real host provisioning, verified model acquisition/activation, and measured live inference/coding evaluation.


### C4 OpenAI-compatible TIGER AI bridge — 2026-12-10
- [x] Added tenant-authenticated `GET /v1/models` and `POST /v1/chat/completions`, including streaming SSE.
- [x] Model discovery returns only tenant-owned models that have passed verified activation.
- [x] The request/response contract matches TIGER AI's existing `OpenAICompatibleProvider` and `ModelBackedPlanner`; configuration is documented in `tiger-cloud/OPENAI_COMPATIBLE_INTEGRATION.md`.
- [x] GitHub Actions run [48504349925](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48504349925) passed **96 tests**, PostgreSQL migrations, least-privilege role provisioning, backup/restore and Docker build.
- [ ] Live end-to-end planning is not verified because no suitable model host or activated production model is available.


- [x] Re-ran the complete CI after checkpoint/roadmap integration: [48504665132](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48504665132) passed **96 tests**, migrations, role provisioning, backup/restore and Docker build.


### C4 bridge integration checkpoint — 2026-12-10
- [x] Revalidated the latest branch head `d4706c78d922390bea894813e322f84aa0a28cf5`.
- [x] Full GitHub Actions run [48504957551](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48504957551) passed: TIGER CLOUD tests, PostgreSQL migrations, least-privilege runtime-role provisioning, backup/restore verification and independent Docker image build.
- [x] Updated `AUTONOMOUS_CHECKPOINT.json` with the latest verified commit and CI evidence.
- [ ] Live end-to-end planner inference remains unverified: no production model host or activated coding model is available. Do not treat the mock CI bridge as proof of live inference.
- [ ] Continue C4 contract and planner integration work while keeping the real-host inference gate explicit; no paid compute is provisioned without approval.


### C3 host availability audit — 2026-12-10
- [x] Re-audited connected infrastructure: Render workspace contains only `tiger-ai-api-free` (free web service); no dedicated model runtime or PostgreSQL instance is present.
- [x] Railway account connection currently exposes zero projects.
- [x] Latest branch CI [48510296613](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48510296613) passed for `e34c407e6b1ee99fd25baa13a3111c9484ec29cf`; this validates code and mocked contracts only, not live inference.
- [ ] C3 remains the active phase. No host with verified RAM/VRAM and persistent model storage is connected, so live artifact activation, inference and performance measurements are blocked.
- [ ] Do not deploy a coding model to the existing Render free web service: its available plan is not a verified model-serving host and it has no measured resource budget/persistent model volume.
- [ ] No paid compute or paid inference API may be substituted. Resume C3 deployment when a user-owned or otherwise explicitly approved machine with measured resources is available.


## TIGER CLOUD extension phases C9–C14

These phases extend the original C0–C8 plan. They are separate acceptance gates, not assumed complete because related code exists.

### Cloud Phase C9 — Remote server and resource management
- [x] Tenant-authenticated host enrollment with one-time host credential issuance and hashed credential persistence.
- [x] Authenticated host heartbeat with tenant/node binding and measured RAM, CPU, disk, GPU/VRAM and runtime-readiness reporting.
- [x] Durable host registry, tenant ownership and global physical-node uniqueness.
- [x] Capacity-aware model placement with PostgreSQL-backed reservations, host locking, leases, expiry and renewal.
- [x] Read-only host preflight and cgroup-aware resource measurement; CI regression tests.
- [ ] Register and verify a real operator-controlled remote node; prove heartbeat freshness and measured resources from that node.
- [ ] Verify node loss, stale-heartbeat rejection, lease expiry/release and recovery against a live host.
**Exit gate:** at least one real host is enrolled, reports verified capacity and runtime readiness, and passes failure/recovery tests. No paid host may be provisioned without explicit approval.

### Cloud Phase C10 — Application and backend hosting engine
- [x] Typed service/deployment contracts, authenticated tenant-scoped registry and deployment lifecycle foundation.
- [x] Durable deployment metadata and tenant-scoped deployment listing.
- [ ] Implement an isolated build/launch worker that consumes durable deployment jobs.
- [ ] Add reproducible image build, artifact provenance, environment/secret injection and health-gated activation.
- [ ] Add rollback, idempotent retries, cancellation, logs and bounded CPU/RAM/disk/time/network budgets.
- [ ] Verify a real non-billable sample deployment end to end on an approved host.
**Exit gate:** a tenant deploys a sample service through the API; it becomes healthy, survives restart, and rolls back safely. Registry state alone is not hosting.

### Cloud Phase C11 — Database and persistent storage
- [x] PostgreSQL migrations, tenant RLS, least-privilege runtime role, tenant foreign keys and append-only audit/task records.
- [x] Backup and disposable restore verification in CI.
- [x] Local and S3-compatible object-store adapters, tenant object APIs, bounded listing and pagination.
- [x] Durable tenant quota accounting, object-level/tenant-level mutation locks, usage reconciliation endpoint and dashboard control.
- [x] Separate persistent Compose volumes for PostgreSQL, backups, object data, model artifacts and Ollama model weights; Compose fail-closed policy checks.
- [ ] Configure and verify a real persistent PostgreSQL and object-store target with restore evidence; no live S3 bucket is currently claimed.
- [ ] Perform a real remote S3-compatible upload/read-back/restore drill with production IAM/KMS policy and measure RPO/RTO.
- [x] Add a remote backup verification command that downloads an off-host dump, hashes actual remote bytes and restores into a disposable PostgreSQL database.
- [ ] Verify off-host backup schedule, IAM/KMS permissions and remote restore against a real independent bucket; measure RPO/RTO.
- [x] Add a dedicated scheduled PostgreSQL backup worker with off-host S3-compatible uploads, remote size/SHA-256 verification, server-side encryption and remote retention pruning (provider deployment remains unverified).
- [x] Add an in-process periodic tenant object-usage reconciliation loop at API startup, with bounded interval, per-tenant isolation, retry-on-next-cycle logging and tenant-wide mutation locking.
- [ ] Verify the periodic reconciler on a live persistent object store; add explicit lifecycle/retention enforcement and storage capacity alerting.
- [x] Add crash-injection tests for quota reservation, object write and object delete boundaries; reconciliation restores exact inventory-based quota usage.
- [x] Fsync local object-store parent directories after atomic rename/delete.
- [ ] Exercise the same recovery process on a live persistent object-store target and verify restart durability.
**Exit gate:** live persistent database and object storage survive restart, tenant boundaries hold, backup restore is proven, and crash-recovery reconciliation is exercised.

### Cloud Phase C12 — Self-hosted AI model fleet
- [x] Provider-neutral runtime, Ollama adapter, tenant model registry, strict manifest and capability validation.
- [x] Allowlisted HTTPS model download, SHA-256 checks, per-tenant/global artifact quotas and private artifact permissions.
- [x] Tenant-specific GGUF activation, measured RAM/VRAM gate and ready-only inference exposure.
- [x] OpenAI-compatible model discovery/chat/SSE bridge and CI contract tests.
- [ ] Connect a real host with measured GPU/VRAM or explicitly accepted CPU capacity and persistent disk.
- [ ] Download a license-verified coding model, activate it and run live inference/coding evaluations.
- [ ] Add multi-model queueing, model lifecycle operations, health-aware placement and measured throughput/concurrency.
**Exit gate:** real model inference and coding tests pass on a controlled host with published measured capacity and model provenance.

### Cloud Phase C13 — Migrate TIGER AI from Render
- [ ] Inventory all TIGER AI routes, workers, environment variables, persistent data, scheduled tasks and external dependencies on Render.
- [ ] Reproduce required TIGER AI services on TIGER CLOUD without importing internal modules across project boundaries.
- [ ] Add data export/import, checksum verification, secrets migration and rollback rehearsal.
- [ ] Run shadow/staging traffic and compare health, task behavior, latency and persistence.
- [ ] Switch production traffic only after explicit user approval and a tested rollback path.
- [ ] Keep Render available as fallback until the new deployment is proven.
**Exit gate:** TIGER AI runs on TIGER CLOUD with verified data integrity, live health and rollback evidence. No migration or DNS cutover is implied by code completion.

### Cloud Phase C14 — Security, monitoring and production operations
- [x] Tenant authentication, forced PostgreSQL RLS, least-privilege roles, append-only audit controls and tenant isolation tests.
- [x] Private model-runtime networking, immutable image-digest policy, non-root/read-only API container, resource limits and no-new-privileges checks.
- [x] Tenant audit-event API and dashboard visibility.
- [ ] Centralized structured logs, metrics, traces, service-level indicators and alert routing.
- [ ] Security/dependency/container scanning, threat-model review and independent penetration review.
- [ ] Incident response, key rotation, restore drills, disaster recovery objectives and operational runbooks.
- [ ] Load, abuse, isolation and recovery tests on measured production-like infrastructure.
**Exit gate:** operational/security evidence and live recovery drills are complete; a green unit-test suite alone is not production readiness.

## C1–C14 status register — 2026-12-10

| Stage | Verified software foundation | Still blocks 100% |
|---|---|---|
| C1 Cloud core | Tenant auth, service/deployment registry, lifecycle, audit, host heartbeat/registration APIs | Full control-plane runtime integration, rate limits, live node and failure/recovery evidence |
| C2 Persistent data | PostgreSQL/RLS, backups, object adapters/APIs, quotas, inventory and reconciliation | Live persistent DB/object store, automated reconciliation/retention and crash-injection proof |
| C3 Model engine | Runtime, downloader, registry, activation, resource gates, isolated Compose | Real controlled host, model load and live inference/coding evaluation |
| C4 Agent integration | OpenAI-compatible bridge and TIGER AI adapter contract tests | Live inference-driven planner/tool task and end-to-end evaluation |
| C5 Codex sandbox | Repository/agent interfaces exist outside cloud sandbox | Isolated ephemeral execution, resource/network limits, branch edit/test/PR workflow |
| C6 Deployment/operations | Docker image, self-hosted Compose and deployment metadata | Real build/launch worker, health-gated rollout, rollback and live staging proof |
| C7 Studio | Responsive dashboard with live host/model/deployment/storage/audit views | Complete operational controls, Android/accessibility/reconnect and live end-to-end use |
| C8 Production hardening | RLS, role separation, append-only audit, Compose security policy and CI checks | Independent review, scanning, abuse/load/sandbox tests and release sign-off |
| C9 Remote servers | Enrollment, heartbeats, host registry, capacity reservations/leases, preflight | Real connected host and node-loss recovery |
| C10 App/backend hosting | Tenant deployment records and lifecycle foundations | Actual isolated build/launch/rollback engine |
| C11 Database/storage | PostgreSQL, object storage, quota/inventory/reconcile code and CI backup/restore | Live persistent targets, scheduled reconciliation and crash recovery |
| C12 AI model fleet | Registry, downloader, activation, Ollama bridge and hardware gates | Real GPU/CPU model host, live inference and model fleet operations |
| C13 TIGER AI migration | Independent API boundary documented | Migration rehearsal, data integrity, staging, cutover and rollback |
| C14 Security/operations | Tenant isolation, audit and container controls | Central monitoring/alerts, independent security review, DR and live ops evidence |

Status labels are evidence-based: "foundation" does not mean the phase is 100% complete. Any unchecked live-host, production or independent-review item keeps its phase open.


## Master capability inventory — 2026-12-10

The full cross-project feature inventory is maintained in [TIGER_MASTER_CAPABILITY_REGISTER.md](TIGER_MASTER_CAPABILITY_REGISTER.md). It enumerates TIGER AI research/browser/documents/Codex/evaluation features and TIGER CLOUD control-plane/GPU/model/deployment/storage/operations/migration features with explicit status and acceptance evidence. Use it as the completeness checklist; the phase roadmap remains the implementation sequence. A CI-tested foundation is not a live production capability.
