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
- [ ] Introduce a database repository interface and PostgreSQL implementation.
- [ ] Preserve SQLite only as a development/test adapter; explicitly prohibit multi-worker production on SQLite.
- [ ] Create migrations for users, workspaces, tasks, events, checkpoints, approvals, model registry and deployment metadata.
- [ ] Add object-storage interface with local test adapter and S3-compatible implementation.
- [ ] Add backup, restore, retention, tenant isolation and integrity tests.
- [ ] Keep Supabase optional through standard PostgreSQL connectivity; never make Supabase-specific APIs mandatory for core data access.
**Exit gate:** PostgreSQL integration tests pass; data survives service restarts; backup restore and cross-tenant access tests pass.

### Cloud Phase C3 — Model Engine and self-hosted inference
- [ ] Define a provider/runtime contract independent of a single inference server.
- [ ] Add a model manifest: model ID, revision, license, format, quantization, context length, checksum, minimum RAM/VRAM, runtime compatibility and provenance.
- [ ] Implement a first local runtime adapter (llama.cpp or Ollama) with streaming, bounded timeouts, cancellation and safe error redaction.
- [ ] Add model download/cache controls, disk quota checks, checksum verification and explicit model deletion.
- [ ] Add model selection based on available CPU/RAM/VRAM and declared task capabilities.
- [ ] Add deterministic smoke tests and a small coding-task evaluation set.
- [ ] Test a small quantized open-weight coding/instruct model first; select larger models only after measuring actual available memory and throughput.
- [ ] Do not embed model weights in the API container or assume a free CPU web service can host a large model.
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
- Target zero permanent Render runtime dependency: migrate each TIGER AI service to TIGER CLOUD and retire Render only after that service passes live health, persistence/restart, backup-restore and end-to-end inference/task tests. Temporary overlap is allowed only as a migration safety gate.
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


---

# User-critical requirements — TIGER CLOUD owns TIGER AI hosting (2026-12-10)

These requirements are mandatory across all cloud phases. They clarify the product target; they do not claim that unfinished infrastructure is already deployed.

## Non-negotiable device constraint

The user currently has only an Android phone with 4GB RAM. The phone is a **thin client only**. TIGER CLOUD must perform remote compute and hosting. Do not make local phone RAM, storage, battery, or CPU a prerequisite for model inference, builds, database operation, background jobs, or deployment.

Required mobile behavior:
- Responsive, lightweight dashboard for chat, project controls, deployment, logs, approvals and resource monitoring.
- Server-side execution with progress streaming/reconnect and durable task state.
- Low-bandwidth behavior, bounded downloads, resumable uploads and clear errors.
- No requirement to install Docker, Kubernetes, GPU drivers, Python environments or model weights on the phone.

## TIGER CLOUD is the hosting platform, not only an AI model host

The final platform must host and operate the complete TIGER AI stack:
1. Web frontend / TIGER Studio.
2. TIGER AI backend and authenticated API.
3. Durable background workers, scheduler and job queue.
4. PostgreSQL database and schema migrations.
5. Persistent object/file storage for user data, artifacts, backups and model assets.
6. Self-hosted model servers and model artifact cache.
7. Deployment/build services, reverse proxy, TLS/domain routing, health checks, logs, metrics and rollback.
8. Identity, secrets handling, access controls, audit events, quotas and resource monitoring.

The services must be independently deployable and isolated. The public control plane must not expose a host Docker socket or execute untrusted builds/code in its own process. Build and code execution must use disposable, resource-limited workers/sandboxes with explicit network and filesystem policies.

## No mandatory paid AI inference API

- TIGER AI's normal inference path must route to model servers operated by TIGER CLOUD.
- Support open-weight models only after checking each model's license, source, revision, checksum and redistribution/hosting conditions.
- Start with a model that fits measured server RAM/VRAM; do not assume a 9B or larger model fits a small free CPU instance.
- Use a model runtime such as vLLM for suitable NVIDIA GPU servers, or llama.cpp for supported quantized CPU/GPU deployments. Select based on measured hardware and compatibility.
- External paid inference providers must be disabled by default and must never be selected as a silent fallback. When local models are unavailable, return a clear unavailable state.
- Keep model download, storage, inference and usage controls in TIGER CLOUD; do not put model weights on the Android phone.

## Render exit requirement

The desired production architecture has no permanent Render dependency. TIGER CLOUD must replace Render's roles for TIGER AI: frontend hosting, backend/API hosting, worker hosting, database, persistent storage, model serving and deployment operations.

Migration must be service-by-service. Do not remove the old deployment before the replacement is proven. Render retirement is permitted only after:
- All required services are deployed on TIGER CLOUD and pass live readiness/health checks.
- Database and uploaded artifacts survive service restarts and redeployments.
- Backup restoration is demonstrated on a clean target.
- Authentication, tenant isolation, secrets handling and TLS/domain routing pass tests.
- A real TIGER AI task completes through a model served by TIGER CLOUD, with evidence of the selected model and resource usage.
- Rollback and recovery procedures are tested.
- No production code path requires Render-specific APIs, storage or runtime behavior.

## Delivery addendum — cloud hosting phases

### C9 — Remote server foundation and resource inventory
- [ ] Define supported deployment targets: user-controlled bare-metal/server or explicitly approved remote compute host.
- [ ] Add a secure node agent that registers a server with TIGER CLOUD using short-lived credentials and mutual authentication.
- [ ] Inventory CPU architecture/cores, RAM, disk capacity/free space, GPU model, VRAM, driver/CUDA compatibility and network limits.
- [ ] Add resource admission checks so deployments/models are rejected when measured capacity is insufficient.
- [ ] Add hard quotas, disk watermarks, job timeouts and safe shutdown behavior.
- [ ] Document that software ownership does not supply free hardware, power, internet or uptime.
**Exit gate:** a real remote node registers securely and reports verified hardware/resources; no billable node is created without explicit approval.

### C10 — TIGER application hosting and deployment engine
- [ ] Implement versioned application/service definitions, environment configuration and immutable deployment records.
- [ ] Build images in isolated build workers; scan images and dependencies before release.
- [ ] Deploy frontend, FastAPI backend and workers as separate services with health/readiness checks.
- [ ] Add internal service networking, reverse proxy, TLS certificate automation and custom-domain lifecycle.
- [ ] Add release history, staged rollout, rollback and deployment logs.
- [ ] Add Git-based deployment integration with least-privilege repository access; secrets are injected at runtime and never committed.
**Exit gate:** a sample web application and API are deployed to a remote TIGER-managed node, reachable over HTTPS, and recover after restart/rollback tests.

### C11 — Production data and persistent storage
- [ ] Make PostgreSQL the durable source of truth for cloud control-plane and TIGER AI production data.
- [ ] Add persistent volume/object-storage provisioning, tenant boundaries, encryption and integrity checks.
- [ ] Add automated backups, retention policy, restore automation and scheduled restore drills.
- [ ] Verify files and model artifacts survive container replacement, deployment rollback and node restart.
- [ ] Add storage quotas, lifecycle policies and low-space alerts.
**Exit gate:** destructive restart/redeploy tests and a clean-environment backup restore pass without data loss.

### C12 — Self-hosted AI model fleet
- [ ] Add model catalog/manifest, license review, provenance, checksum, revision and hardware requirements.
- [ ] Add secure model download/cache and persistent model storage separate from ephemeral containers.
- [ ] Deploy isolated model-serving workers; use vLLM on supported GPU nodes and/or llama.cpp for compatible quantized workloads.
- [ ] Add authenticated internal inference gateway with streaming, queueing, cancellation, concurrency limits and per-model resource caps.
- [ ] Add model health checks, load/unload controls, warm-up, crash recovery and model-version rollback.
- [ ] Verify actual chat-completion inference and a repeatable coding evaluation on the selected server hardware.
**Exit gate:** TIGER AI completes a real task using a model served by TIGER CLOUD; tests prove no paid third-party inference API is contacted.

### C13 — TIGER AI migration and Render retirement
- [ ] Inventory every TIGER AI runtime dependency currently hosted outside TIGER CLOUD.
- [ ] Migrate frontend, API, workers, database, files/artifacts and model endpoint individually.
- [ ] Validate authentication, data migration, persistence, domain/TLS, logs, monitoring and rollback for each service.
- [ ] Run end-to-end mobile tests from the Android 4GB phone while all compute remains remote.
- [ ] Remove Render-specific dependencies and configuration only after successful production-equivalent validation.
- [ ] Retire Render deployment only after all migration exit checks pass and the user has a clear rollback path.
**Exit gate:** TIGER AI runs entirely on TIGER CLOUD with a documented, repeatable deployment and recovery procedure.

### C14 — Operations, security and availability
- [ ] Add node/service monitoring, alerting, structured logs, audit trail and resource usage dashboards.
- [ ] Add identity and role-based access, secret rotation, TLS, rate limits and abuse protection.
- [ ] Add database/object-store backup verification, disaster recovery and tested rollback.
- [ ] Add network isolation, sandbox hardening, image/dependency scanning and security regression tests.
- [ ] Publish measured service limits, model throughput, concurrency and known failure modes.
**Exit gate:** production readiness review includes passing security, recovery, load and live inference evidence.

## Resource and cost rules

- The 4GB Android phone is never treated as the compute host.
- No paid AI inference API is required for normal TIGER AI operation.
- No paid compute, GPU, storage, domain, upgrade or other billable resource is provisioned without explicit approval.
- Free-tier resources are optional development conveniences only; their quotas, sleep behavior, memory, disk and availability must be verified at the time of use.
- A self-hosted model still consumes real CPU/GPU, RAM/VRAM, disk, power and network capacity. Do not claim unlimited free compute or guaranteed zero operating cost.
- If available resources cannot run a requested model, report the limitation and keep the service safe; do not silently fall back to a paid API.

## Acceptance evidence required before calling the target complete

- [ ] Remote node hardware inventory recorded and resource admission tested.
- [ ] TIGER Studio/frontend, TIGER AI API and workers deployed on TIGER CLOUD.
- [ ] PostgreSQL and persistent object storage survive restart and redeployment.
- [ ] Backup restore and rollback demonstrated.
- [ ] At least one licensed self-hosted model completes live inference through TIGER CLOUD.
- [ ] TIGER AI completes a real coding/reasoning task with that model and records model/resource evidence.
- [ ] Network/test evidence confirms no paid external inference API is required or contacted.
- [ ] Android 4GB phone can manage and use the remote system without local heavy compute.
- [ ] Render-specific production dependencies are removed only after all above checks pass.
- [ ] CI, security checks, operational runbooks and recovery evidence are attached to a reviewable PR.

These are target requirements and pending acceptance gates until implementation and evidence are recorded in PROGRESS.md. Do not mark them complete based on documentation alone.


---

# C1–C14 100% completion policy (mandatory)

**Directive:** TIGER CLOUD is not considered complete until **every phase C1, C2, … C14 independently reaches 100%**. Work must proceed in dependency order, while safe independent work may be parallelized. Do not stop at a percentage target, a scaffold, a mock, a passing unit-test suite, or a documentation-only milestone. Do not mark a checkbox complete until its implementation and evidence exist.

## How phase percentages are calculated

For each phase, convert every checklist item and every exit-gate assertion into a separately verifiable acceptance criterion. Record each criterion in PROGRESS.md with: status (not_started, in_progress, verified, or blocked), implementation/file or deployment reference, exact test/CI run or live evidence, date, and any limitation. Calculate progress as:

**Phase progress = verified acceptance criteria ÷ total acceptance criteria × 100.**

- A criterion counts only when its implementation is present and its required tests/evidence pass.
- A mock, stub, placeholder, TODO, unexecuted test, documentation statement, or unverified external service counts as **0** for that criterion.
- If an exit-gate requirement is not met, the phase cannot be called complete even if a simple checklist average appears to be 100%; add the missing gate as an acceptance criterion and recalculate.
- Blocked work remains incomplete. Record the exact external dependency (for example, approved remote hardware, GPU, domain, credentials or user authorization) and continue all safe work that does not depend on it. Never bypass the blocker or incur a charge.
- Re-run relevant regression tests after changes. A later regression reopens the affected criterion and phase.
- Report percentages as evidence-backed estimates only; never fabricate precision or claim background work continues when no execution is running.

## Universal definition of 100% for every C phase

A phase reaches 100% only when all of the following apply in addition to its specific exit gate:
1. All phase checklist items are implemented; no TODO/stub/mock is being counted as production functionality.
2. Unit, integration, negative-path, failure-recovery and security tests appropriate to the phase pass in CI.
3. Required live tests are performed on the actual target environment; mocked/local-only results are clearly distinguished from live evidence.
4. Authentication, authorization, tenant boundaries, secret handling and resource limits are tested wherever relevant.
5. Restart, persistence, rollback, backup/restore and failure behavior are verified wherever relevant.
6. Resource measurements and operational limits are recorded; no unsupported capacity or free/unlimited hosting claims are made.
7. Documentation, runbooks, configuration examples and PROGRESS.md match the actual implementation.
8. A reviewable PR contains the implementation, tests and evidence. Protected main is not changed without the user's authorization.

## Phase-by-phase completion gates

The existing C1–C14 checklists above remain the required implementation scope. Use these explicit final gates to prevent partial work being reported as complete:

| Phase | Required proof before 100% |
|---|---|
| C1 Cloud control plane | Authenticated service registration and heartbeat; valid/invalid deployment state transitions; tenant isolation; quota/admission and scheduling enforcement; audit/config validation; timeout and recovery integration tests. |
| C2 Persistent data/storage | PostgreSQL migrations and production repository; object storage; tenant-isolation/integrity tests; restart persistence; automated backup and successful clean-target restore. |
| C3 Model engine | Verified model license/provenance/revision/checksum; persistent cache and quota controls; compatible runtime on measured hardware; real prompt and coding smoke test through TIGER-owned endpoint; latency and RAM/VRAM measurements. |
| C4 Agent integration | Real self-hosted inference connected to planner/synthesis; validated structured outputs; budgets and cancellation; no silent paid-provider fallback; end-to-end task evidence and evaluation results. |
| C5 Codex sandbox | Least-privilege GitHub auth; disposable isolated workspace; CPU/RAM/disk/time/network limits; real branch edit, tests and diff; reviewable PR; proof main was untouched. |
| C6 Deployment/operations | Reproducible images/manifests; isolated builds; readiness/health probes; logs/metrics; staged rollout and rollback; restart/recovery tests; explicit cost guardrails. |
| C7 Studio | Dashboard for cloud, projects, tasks, models, approvals and resources; Android 4GB usability, accessibility, reconnect and low-bandwidth tests; all heavy compute remains remote. |
| C8 Production hardening | Threat model and security review; dependency/container/secret scans; tenant and sandbox regression tests; load tests on measured hardware; model license review; release and rollback evidence. |
| C9 Remote node | A real approved remote node securely registers; authenticated inventory verifies CPU/RAM/disk/GPU/VRAM/network; admission, quotas and hard limits are exercised. No billable node without approval. |
| C10 App hosting | A real sample frontend and API build in isolated workers, deploy as separate services, become reachable over HTTPS through TIGER routing, and pass restart, release-history and rollback tests. |
| C11 Production storage | Production PostgreSQL and persistent object/file storage; encryption and tenant boundaries; artifacts/data survive container replacement, redeploy and node restart; scheduled backup and clean restore drill pass. |
| C12 Model fleet | At least one permitted model is downloaded and verified, stored persistently, served by an isolated worker and used for live chat plus repeatable coding evaluation; gateway auth/streaming/cancellation/quotas and no-paid-inference test pass. |
| C13 Render migration | Every frontend/API/worker/database/file/model dependency is inventoried and migrated; end-to-end Android use, persistence, TLS, backup, rollback and live inference pass; Render is retired only after all gates and user approval. |
| C14 Operations/security | Monitoring/alerts/logs/audit/RBAC/secrets/TLS/rate limits/network isolation; security scans; backup and disaster-recovery drills; rollback/load tests; measured service limits and production-readiness review. |

## Required execution and reporting loop

For each phase: inspect the current repository and deployed state → select the next unmet criterion → implement the smallest complete change → add positive and negative tests → run targeted tests and full relevant CI → inspect failures and fix them → run required live verification when infrastructure is available → record exact evidence in PROGRESS.md → update the checklist and percentage → proceed to the next unmet criterion. Repeat until C1–C14 are each independently 100%.

At every checkpoint, report: per-phase percentage, verified criteria/total, exact passing test or deployment references, remaining blockers, and whether evidence is local, CI, staging or production. Never represent a CI pass as proof of production deployment. Never claim all C1–C14 are complete while any required live gate is blocked or unverified.

**External prerequisites are real gates:** code cannot create remote CPU/RAM/GPU/VRAM, storage, bandwidth, power, domains or uptime. If a phase requires hardware or a billable service, prepare and test the software path first, record the blocker, and wait for explicit approval before provisioning. Keep the Android phone as a thin client only.


## Component-level implementation and verification index

The exhaustive component inventory for every C1–C14 requirement is maintained in [TIGER_CLOUD_COMPONENT_MATRIX.md](TIGER_CLOUD_COMPONENT_MATRIX.md). That matrix decomposes each phase into atomic components, records the initial audit state, states the exact acceptance evidence, and documents cross-phase dependencies. Treat it as part of this roadmap: every component must be individually implemented and verified; phase completion is blocked while any required component or exit gate is incomplete. Update the matrix and PROGRESS.md in the same delivery increment as the relevant implementation and tests.


## TIGER CLOUD self-hosted AI delivery track — mandatory

This track is part of the product's completion criteria, not an optional future idea. Track each item in `TIGER_CLOUD_COMPONENT_MATRIX.md` and update `PROGRESS.md` with links to test runs and live evidence. Do not mark an item complete because a design or mock exists.

### Track A — Durable model storage
- [ ] Implement a durable S3-compatible (or equivalent) object-storage adapter and metadata registry.
- [ ] Add resumable/multipart model downloads, checksum verification, publisher/revision/license manifests and integrity tests.
- [ ] Enforce tenant-scoped object access, quotas, retention, encryption and explicit deletion.
- [ ] Prove model files and metadata survive API/container restart and redeployment.
- [ ] Implement encrypted backup and a clean-target restore drill.

### Track B — Remote compute and GPU node management
- [ ] Implement authenticated node registration, heartbeat, revocation and stale-node handling.
- [ ] Inventory measured CPU architecture/cores, RAM, disk/free space, GPU/VRAM, drivers, runtime versions and health.
- [ ] Add resource admission, quotas and hard limits for CPU, RAM, disk, VRAM, jobs and wall-clock time.
- [ ] Reject model loads and deployments when measured capacity is insufficient; test oversubscription and node-loss cases.
- [ ] Keep phone-side controls lightweight; do not treat Android GPU/RAM as cloud compute.
- [ ] Integrate only explicitly approved remote compute. No billable GPU/server/storage provisioning without explicit user approval.

### Track C — Model runtime and inference API
- [ ] Define and test a runtime-neutral load/unload/generate/stream/cancel/readiness/health contract.
- [ ] Add model manifests containing source, publisher, revision, license, checksum, format, quantization and hardware requirements.
- [ ] Implement and test compatible runtime adapters (evaluate vLLM for supported NVIDIA GPUs and llama.cpp/Ollama for suitable CPU/GPU targets).
- [ ] Add model artifact download/cache lifecycle, persistent storage, disk quotas and safe eviction.
- [ ] Build an authenticated, versioned inference API with streaming, bounded context/output, timeouts, cancellation and redacted errors.
- [ ] Add model evaluation and telemetry for identity, load time, RAM/VRAM, latency, throughput and failures.

### Track D — TIGER AI connection and no-paid-fallback guarantee
- [ ] Connect TIGER AI's provider/router to the TIGER CLOUD inference API using the existing OpenAI-compatible adapter or a documented compatible contract.
- [ ] Verify real planner and agent tasks use the self-hosted model rather than only passing mocked adapter tests.
- [ ] Disable paid third-party inference fallback by default and test that provider outage/unavailability never contacts a paid API.
- [ ] Return explicit unavailable errors when no approved self-hosted model is ready; never fabricate plans or results.
- [ ] Verify authentication, tenant isolation, budgets, streaming disconnects, cancellation and error handling end to end.

### First large-model target and release gate
- [ ] Verify the chosen Qwen2.5-Coder-32B Q4 artifact's publisher, license, revision and checksum before use.
- [ ] Measure actual node RAM, GPU model, VRAM, driver/runtime, free disk and network before attempting a load.
- [ ] Load and serve the model on an approved remote GPU node only when resource admission passes.
- [ ] Run a real general prompt and a coding task through the public-facing TIGER-owned authenticated API; capture model identity, resource use, latency and throughput.
- [ ] Record a cost report and operational limits. Do not describe free compute as permanent or unlimited.
- [ ] If no suitable GPU is available, mark the live-model gate BLOCKED-EXTERNAL; finish the hardware-independent implementation and tests without claiming live Qwen inference.

**Track completion rule:** A track is complete only when all its checklist items have implementation and the required automated/live evidence recorded in the component matrix and PROGRESS.md. No paid resources may be provisioned without explicit approval. Do not merge to `main` as part of this roadmap update.
