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
- [x] Mobile-first dashboard with auth, task create/list/detail, plans, events, approvals, authenticated SSE progress, artifact upload/list/download, memory, provider diagnostics and supported connectors; mobile drawer navigation and workspace views are implemented. Full assistive-technology/device testing and deployed worker operation remain pending.
- [x] Functional persistent chat composer and history with open, rename and delete actions; model responses use the configured provider and clearly retain the user message when inference is unavailable.
- [x] Projects view presents user-owned project-category memory and explicitly identifies the absence of dedicated project/task-grouping records.
- [x] Task create/list/detail APIs.
- [x] Persistent task state and event history (SQLite single-process foundation).
- [x] Task lifecycle updated_at, cursor-paginated event history, durable checkpoint storage, failed-task resume and authenticated SSE event replay.
- [x] Cancellation endpoint, bounded runtime budgets, cooperative worker execution, lease heartbeats/fencing, expired-worker recovery, safe classified retries, checkpoint resume and cooperative cancellation of active tool coroutines (forceful termination of non-cooperative external processes remains a later sandbox gate).
- [x] Authentication and user/workspace isolation (development foundation; production hardening remains).
- [x] Opt-in same-process background worker for tasks with persisted plans (SQLite single-process only; external process supervision/shared DB pending).

**Exit criteria:** a user can create, monitor, cancel, and retrieve a task safely.

### Phase 1 workspace verification — 2026-12-11
- [x] Dashboard workspace views are linked to authenticated APIs for conversations, tasks/events, approvals, workspace artifacts, project memory, provider status, connectors and failure diagnostics. Views show loading, empty or actionable error states where requests are asynchronous.
- [x] Conversation history supports opening, renaming and confirmed deletion. Conversation content remains in the existing SQLite/PostgreSQL task-store schema; no schema change or migration was needed for this UI increment.
- [x] Projects displays only `category=project` memory records and states that dedicated project entities and task grouping are not implemented.
- [x] Final local Backend CI-equivalent run after workspace and phase-control updates: **233 passed, 1 skipped, 9 warnings** (Python 3.14, 34.47 seconds); focused dashboard/chat/memory run: **14 passed, 5 warnings**. The first full run found a stale phase-status assertion, which was updated and then passed on rerun.
- [ ] Real Android/desktop browser interaction and assistive-technology checks remain unavailable in this environment. There is no frontend package/build/test command and no Node/browser runtime installed.
- [ ] Production multi-process worker supervision, forced termination of non-cooperative tools, auth hardening and live model-provider verification remain deployment/security gates; the current worker is opt-in and single-process.

## Phase 2 — Agent brain and model routing
- [x] Provider interface and capability registry.
- [x] Capability-aware model router and configurable OpenAI-compatible local/self-hosted endpoint adapter. Local HTTP request/response, provider errors, redaction, timeout, and capability routing are tested; external connectivity and quota remain unverified.
- [x] Model-backed structured planner with dependency validation and workspace-scoped persistence. A local HTTP mock now exercises the configured adapter, router, authenticated planning API, persistence, and owner isolation; live model output evaluation remains unverified.
- [x] Memory scoped by user/project with deletion and retention controls (authenticated CRUD, tenant isolation, 1–365 day retention, expiry cleanup, credential-like value rejection, bounded authenticated planner context and mobile dashboard controls; independent privacy review and export remain).
- [x] Graceful no-provider behavior returns an explicit unavailable response; no fake plan is generated.
- [x] Authenticated provider status endpoint reports configuration and registered capabilities without secrets and performs a bounded model-list reachability probe; that probe does not establish chat inference or model quality.

### Phase 2 local verification — 2026-12-11
- [x] Focused provider/router/planner/API/memory suite: **42 passed, 5 warnings**.
- [x] Backend suite after Phase 2 regression coverage: **238 passed, 1 skipped, 9 warnings** (Python 3.14, 35.03 seconds).
- [x] A local HTTP server test uses the actual OpenAI-compatible adapter and authenticated planning endpoint; it verifies the request, structured response, persisted retrieval, and cross-user plan isolation without internet access or paid credentials.
- [x] Model-generated plans must include step IDs and reject unknown schema fields; existing graph, budget, tool-catalog, and secret-argument checks remain in force.
- [ ] No external model endpoint was configured. Live provider connectivity, inference quality, quota/cost behavior, and production deployment are not verified by the local HTTP test.

**Exit criteria:** a task can be planned through a configured model adapter, with provider failures handled honestly.

## Phase 3 — Manus-like execution
- [ ] **PARTIAL — Research and source-verification agent:** optional allowlisted DuckDuckGo search, bounded fetch/collect, dependency-scoped evidence dossier, optional model synthesis, and approval-gated report artifacts exist. A deterministic authenticated local task verified two mock sources plus one outage, dossier persistence across SQLite reopen, citation-ID validation/rejection, approval pause/resume, artifact hash verification, and tenant isolation. This does not verify semantic source support or independent fact checking.
- [ ] **PARTIAL — Read-only browser foundation:** `browser.open_page` uses the configured HTTPS research proxy and exact-host allowlist, with per-task bounded in-memory history; no cookies, JavaScript, downloads or persistent profiles. It is not interactive browser automation.
- [ ] Full interactive browser agent (JavaScript, click/form interaction, downloads, durable profile isolation, and live proxy validation) remains pending.
- [ ] **PARTIAL — File and artifact handling:** workspace-isolated PDF/DOCX/XLSX extraction and authenticated upload/list/download are bounded and tested; generated cited Markdown reports require approval. OCR, PDF/export conversion, spreadsheet analysis/generation and a complete externally configured research-to-artifact run remain pending.
- [ ] **PARTIAL — Typed tool gateway and approvals:** typed Pydantic validation, time/result bounds, workspace-scoped approval queue, redaction and authenticated decisions exist; production deployment and independent security review remain pending.
- [ ] **PARTIAL — Progress and evidence:** durable events, cancellation, checkpoint/resume, source dossiers and approval-gated reports are wired through the existing worker. The local end-to-end task passes; live external research and semantic citation correctness remain unverified.

**Exit criteria:** complete a bounded research/browser task and provide verifiable artifacts and citations.

**Phase 3 security and integration gates:** TIGER AI includes a separately runnable HTTPS CONNECT egress proxy. Its local policy validates every DNS answer and connects directly to a validated sockaddr; destination TLS remains end-to-end with hostname verification by the application client. Research/browser clients require the proxy URL, exact hostname allowlist and 32-character token, disable environment proxy inheritance and reject redirects. Tests use an OpenSSL CLI-generated temporary CA and SAN-bearing certificates, a local TLS proxy listener and local TLS origin. The proxy/research/browser subset passed **73 tests with 0 skips**. Real local TLS verifies trusted, untrusted and wrong-SAN outcomes, mandatory and invalid bearer authentication, allowed/disallowed host handling, environment proxy bypass resistance, connection-setup and active-tunnel cancellation cleanup, and tunnel idle/byte limits. DNS answer policy and connection pinning are covered with controlled resolver tests; no production resolver or address-policy override exists. Full backend: **285 passed, 1 skipped, 9 warnings**; the skip is PostgreSQL integration because `TIGER_TEST_POSTGRES_URL` is not configured. External deployment, firewall/network isolation, live research/provider inference, semantic citation correctness, concurrency saturation/shutdown under deployment, and independent security review remain unverified. No private or sensitive real-world target was accessed.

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

**TIGER CLOUD control-panel checkpoint (2026-12-12):** authenticated local read views and all 14 mobile dashboard sections are wired and covered by backend/static tests. Host metrics intentionally leave unavailable CPU/GPU utilization null. Lifecycle providers, durable audit/metrics, backups, quota enforcement and live deployment are incomplete; see `COMPLETE_GAP_REGISTER.md`. This checkpoint is not Phase 6 acceptance.

**Developer access checkpoint (2026-12-12):** Cloud user routes now require a valid, unrevoked session plus a persisted account row whose email is `maximoinyasi486@gmail.com` and whose `email_verified` flag is true. Other authenticated users retain normal TIGER AI APIs and receive 403 on user-facing Cloud APIs. Worker heartbeat/job routes continue to use worker tokens separately. The dashboard shows Cloud navigation only after `/auth/me` grants access. Focused suite: 34 passed; full backend suite: 333 passed, 1 skipped, 9 warnings. Account verification email issuance/confirmation has not been implemented, so a trusted operator must verify the developer account in the account store; browser/device and production deployment checks remain pending.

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
- [ ] Deploy the included HTTPS CONNECT egress proxy with trusted TLS, private listener access and outbound firewall policy; independently review DNS/IP restrictions and live proxy connectivity. Local deterministic tests are not deployment verification; no direct-network fallback is allowed.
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

## Product Capability Reconciliation — 2026-12-11

This section reconciles the product roadmap with implementation evidence.
The phases above remain the canonical delivery roadmap. Historical checkpoints
are retained as an implementation record, not as separate competing roadmaps.

### Conversations
- [x] Authenticated conversation create/list/read/rename/delete APIs.
- [x] Persistent messages with user/workspace isolation.
- [x] Dashboard chat and conversation history integration.
- [x] Provider routing integration and explicit unavailable-provider handling.
- [ ] Native role-separated conversation messages and streaming responses.
- [ ] Live model inference and end-to-end response quality verification.

### Connectors
- [x] Initial connector storage with AES-256-GCM credential encryption.
- [x] Owner/workspace-scoped connector APIs and audit records.
- [x] Connector dashboard for adding, checking and disconnecting connections.
- [x] GitHub credential connection check using the GitHub user endpoint.
- [ ] OAuth authorization and token refresh/revocation lifecycle.
- [ ] GitHub repository, file, issue, branch, commit and pull-request operations.
- [ ] Additional provider integrations and independent verification.
- [ ] Production encryption-key configuration and deployment verification.

### Manus execution — outstanding verification
- [x] Read-only research and browser foundations with bounded tools.
- [x] Evidence dossiers and approval-gated cited report publishing.
- [ ] Independently verify live proxy DNS/IP egress restrictions and DNS-rebinding
      resistance. MockTransport tests are not network-layer proof.
- [ ] Verify live allowlisted HTTPS research and a complete research-to-artifact
      task using a real configured model/provider.

### Codex engineering — not yet delivered
- [ ] Repository browsing and instruction-file inspection.
- [ ] GitHub OAuth or equivalent least-privilege repository authorization.
- [ ] Branch-scoped code editing and reviewable diffs.
- [ ] Sandboxed test, lint and static-analysis execution.
- [ ] Pull-request creation and verification without modifying main.

### Production and verification gates
- [ ] Production authentication and tenant-isolation security review.
- [ ] Shared database and supervised multi-process worker deployment.
- [ ] Production secret configuration, backup/restore and monitoring.
- [ ] Android and desktop accessibility/device verification.
- [ ] End-to-end tests against real configured services.

### Evidence and status rules
- IMPLEMENTED: code exists.
- TESTED: automated tests pass for the stated behavior.
- VERIFIED: practical end-to-end evidence confirms the behavior in its target
  environment.
- BLOCKED: a dependency, security gate or required evidence is outstanding.

A passing mocked test does not prove live service connectivity or production
security. Do not commit, merge, deploy, or modify protected branches without
the required authorization.

Latest Phase 3 audit verification (2026-12-11): **285 passed, 1 skipped, 9 warnings** in the full backend suite. The focused proxy/research/browser subset passed **73 tests with no skips**. OpenSSL CLI generated temporary CA and SAN server certificates, and local TLS verified proxy and origin handshakes, trust and hostname rejection, token/allowlist handling, redirect refusal, environment proxy isolation, setup/active-tunnel cancellation cleanup, and idle/byte limits. `pip check`, `compileall`, JSON validation and `git diff --check` passed. The sole full-suite skip is PostgreSQL integration because `TIGER_TEST_POSTGRES_URL` is not configured. Phase 3 remains approximately **74% locally implemented/tested**; external deployment, firewall/network isolation, live research/provider inference and semantic citation correctness are unverified.

### Phase 3 deployment readiness and operational proxy audit — 2026-12-11
- [x] Added a separate non-root `Egress.Dockerfile`; Compose config now keeps API-to-proxy traffic on the service network without publishing the proxy port, requires shared token and exact allowlist configuration, verifies proxy TLS with a supplied CA, and sets CPU/memory, tunnel, byte and idle limits.
- [x] Proxy now rejects excess tunnels immediately with HTTP 503, releases capacity after tunnel closure, handles SIGINT/SIGTERM with a bounded drain then cancellation, and fails startup for absent/invalid mandatory TLS, allowlist or token configuration.
- [x] Added local tests for capacity exhaustion/recovery, active-tunnel graceful drain, setup cancellation on shutdown deadline, 40 simultaneous auth failures, repeat listener lifecycle, and byte limits in both directions. Existing idle timeout tests cover cleanup.
- [x] Added opt-in `backend/scripts/verify_live_egress.py`; syntax/help validation is local only. It requires explicit proxy/token/allowlist/allowed URL/redirect URL, rejects non-public destination DNS answers, checks allowlisted HTTPS, reserved `.invalid` hostname denial, invalid auth and a known redirect, redacts secrets, and explicitly reports that it does not verify external firewalls.
- [ ] Live verification and deployment verification remain pending because no deployment/credentials are available. Provider inference verification is also pending.
- Deployment finding: Render supports same-region private service communication, but its documented private network does not restrict the backend's public outbound connections. Render does not document a per-service outbound firewall control; inbound IP rules do not solve egress restrictions. Compose service networking also does not restrict API egress, so enforced proxy-only Internet access requires independently configured host/network firewall rules. No host firewall configuration is included or claimed.
- Research-to-artifact readiness requires a real allowlisted source, deployed proxy with trusted certificate/private CA and shared token, reachable explicitly configured model endpoint and successful completion inference, then retained task/event/dossier/report artifact evidence and approval. Local adapter tests or provider-list reachability are not provider inference evidence.
- Phase 3 remains **in progress** and Phase 4 remains **not started**. No deployment, paid API, commit, push, merge or branch switch occurred.
- Final rerun after the full set of changes: focused proxy/research/browser **80 passed, 5 warnings, 10.06 seconds**; full backend **292 passed, 1 skipped, 9 warnings, 42.24 seconds**. The PostgreSQL integration skip is due to unset `TIGER_TEST_POSTGRES_URL`.

### Phase 3 deployment configuration correction — 2026-12-11
- Compose explicitly maps the `egress-ca` secret to `/run/secrets/egress-ca.crt` for API and proxy, matching each CA environment path. TLS cert/key paths match their mounts; proxy port remains unpublished.
- Live verification reads `TIGER_EGRESS_VERIFY_TOKEN`; `--token` is rejected without echoing unknown argument values. HTTPS verification, exact host checks, public DNS checks, invalid-auth/redirect checks, `trust_env=False`, `follow_redirects=False`, and `external_firewall_verified: false` remain enforced.
- Render Secret File paths, proxy certificate SAN, coordinated token rotation, and starter-plan cost limitation are documented. Static deployment/CLI tests: **8 passed**. Focused proxy/research/browser plus static tests: **87 passed, 5 warnings**. Full backend: **300 passed, 1 skipped, 9 warnings**.
- `pip check`, `compileall`, blueprint JSON, Compose/Render YAML, verifier help, and diff checks passed. Docker is unavailable; image builds and Compose runtime were not tested. Phase 3 remains in progress; Phase 4 remains not started.

### Phase 3 Deployment Stack CI repair — 2026-12-11
- [x] Deployment Stack CI creates random run-only API and proxy credentials, exact Compose allowlist values, and a temporary CA plus proxy certificate with `DNS:egress-proxy` SAN. An exit trap removes the generated environment and certificate/key files, including on step failure; values are not printed.
- [x] CI runs `docker compose config --quiet` and builds `api` and `egress-proxy`, using the Compose mappings to `Dockerfile` and `Egress.Dockerfile`. Existing PostgreSQL/MinIO validation and off-site backup-runner build remain.
- [x] Added static regression checks for the CI build targets and fixture lifecycle, explicit CA targets, TLS/auth settings and the unpublished proxy port.
- [x] Local deployment configuration plus live egress CLI tests: **10 passed**. Focused proxy/research/browser tests: **80 passed, 5 warnings**. Full backend: **302 passed, 1 skipped, 9 warnings** (PostgreSQL integration unavailable because `TIGER_TEST_POSTGRES_URL` is unset). `pip check`, `compileall`, blueprint JSON, Compose/Render YAML and `git diff --check` passed.
- [ ] Local Docker is unavailable and GitHub Actions has not run. Compose validation and both image builds are therefore not yet verified. Phase 3 remains in progress; live deployment, firewall, provider inference and research-to-artifact security gates remain open. Phase 4 remains not started.

## Whole-system operating model and current local runtime — 2026-12-12

This section explains how the existing components fit together. It describes the intended product flow while distinguishing implemented foundations from capabilities that still require live or production verification.

### Product surfaces and operating modes
- **ChatGPT-style workspace:** authenticated conversations, persistent message history, task creation, model/provider diagnostics, memory controls, workspace artifacts and a mobile-first dashboard. This is the user's main control surface; it is not a separate model.
- **Manus-style task execution:** accepts a goal, creates a bounded structured plan, checks registered tools and policy, pauses for approval when required, executes dependency-ordered steps, records events/checkpoints/evidence, and returns a result or an explicit blocked/failed state. Research, read-only browser, document extraction and artifact publishing are partial foundations; live end-to-end research remains a gate.
- **Codex-style engineering:** the target workflow is repository/instruction discovery, issue analysis, branch-scoped edits, sandboxed commands/tests, diff review and a reviewable PR. This is Phase 4 and is not yet delivered. The product target does not mean these capabilities already exist.

### Request-to-result flow
1. The authenticated dashboard sends a conversation or task request to the FastAPI control plane.
2. Authentication resolves the user and workspace. Task and memory access must remain owner/workspace scoped.
3. For a task, the planning API loads bounded project context and the registered typed-tool catalog. The configured model is asked for a structured plan; the planning engine validates task identity, schema, step limits, unique IDs, dependency graph, tool names and safe arguments before persisting the plan.
4. The worker claims only a task with a persisted plan. The supervisor runs eligible steps in dependency order through the typed ToolGateway, enforcing execution budgets, cancellation, leases/checkpoints and approval policy. It does not expose arbitrary unrestricted shell execution.
5. Tools return bounded results. Research evidence is recorded with source metadata and untrusted-content markings; file tools enforce workspace/path/size rules; artifact tools verify stored integrity. Approval-gated actions pause until the authenticated user decides.
6. Task events and checkpoints are persisted. The dashboard can retrieve task details, events, approvals and artifacts; completion reports must state evidence and unresolved limitations.
7. A task is **completed** only after its acceptance criteria are verified. Otherwise it must remain failed, blocked, or in progress with the precise reason.

### Main backend responsibilities
- `main.py`: FastAPI application, API routes, authentication dependencies, dashboard serving and application lifespan wiring.
- `auth.py`, `database.py`, `task_store.py`, `tasking.py`: identity, persistence, task contracts, state transitions, events and durable task records.
- `providers.py`, `openai_compatible.py`, `planning.py`: model-provider contracts/routing, OpenAI-compatible chat-completions adapter and structured plan generation/validation.
- `worker.py`, `supervisor.py`, `execution.py`: task claiming/lifecycle, dependency-aware step execution, budgets, checkpointing and safe recovery.
- `tool_gateway.py`, `approvals.py`: typed tool registration/dispatch, policy enforcement and one-time approval decisions.
- `workspace_files.py`, `document_files.py`, `workspace_artifacts.py`, `object_storage.py`: workspace file operations, bounded document extraction and artifact persistence/delivery.
- `research.py`, `browser.py`, `egress_proxy.py`: allowlisted research fetch/search, read-only browser foundation and separately configured HTTPS CONNECT egress proxy.
- `memory.py`, `connectors.py`: scoped project/user memory and encrypted external-connector credentials.
- `cloud.py`, `cloud_worker_agent.py`: cloud integration/worker-agent foundations; their presence in the repository is not proof of a deployed cloud service.
- `backend/app/static/dashboard.html`: browser dashboard served by the API at `/`.

### Model and runtime topology
- The provider layer is designed around an OpenAI-compatible `/v1/chat/completions` interface, so a local llama.cpp server or a compatible self-hosted endpoint can be selected through environment configuration. The model router is responsible for provider selection and honest failure reporting; it must not fabricate inference or plans when no provider is usable.
- The current phone-based development setup uses a local llama.cpp server at `127.0.0.1:11434` with `Qwen2.5-Coder-1.5B-Q4_K_M.gguf`, and the FastAPI backend at `127.0.0.1:8000`. These loopback addresses are local development endpoints, not public cloud URLs.
- The Android device has 4 GB RAM. Keep model context, concurrency and output budgets small; the phone is suitable as a development/control client but is not a production host for large models or multi-user workloads.
- **Local inference evidence (2026-12-12):** direct requests to the llama.cpp chat-completions endpoint returned a model response, including JSON wrapped in Markdown fences. This verifies that the local server can perform inference. It does **not** yet verify that TIGER AI's complete task-planning/worker path can consume that response correctly. The existing planner integration has produced invalid-plan/JSON handling during debugging; the planner-to-worker end-to-end task remains unverified and must not be marked complete.
- Keep the API and llama.cpp server in separate Termux sessions during local testing. Restarting the API should not require stopping the model server. Never commit `.env`, access tokens, passwords, model files or generated credentials.

### Data, cloud and deployment boundaries
- SQLite is the current single-process development persistence foundation. PostgreSQL integration exists as a test/deployment path, but a skipped PostgreSQL test is not a successful PostgreSQL verification. Multi-process production workers require a shared transactional database and explicit process supervision.
- The egress proxy is a separately runnable component. Local TLS/proxy tests do not prove that a deployed host firewall prevents direct API Internet egress. Proxy-only egress, private networking, certificates, secrets and external live fetches require independent deployment verification.
- GitHub Actions is the intended repeatable CI gate. Local test success is not a GitHub Actions result; Docker image builds are not verified until the workflow actually runs.
- Render/TIGER CLOUD URLs, CORS origins or cloud-related modules do not prove that a service is deployed, healthy, persistent or free of charges. Record a deployment as verified only after checking the actual service, health endpoint, logs, storage and current plan/usage limits.
- The core architecture does not require a paid model API. Free hosting/inference may be quota-limited, sleep, change terms or disappear; never describe it as guaranteed, unlimited or always-on.

### Current state and next gates
- **Implemented/tested foundations:** authenticated API and dashboard, conversation/task persistence, scoped memory, provider adapter/router contracts, structured planning API, cooperative worker/supervisor, typed tools, approval queue, checkpoints/events, workspace file/artifact handling, partial research/browser foundations and local egress-proxy tests.
- **Locally demonstrated on the phone:** direct Qwen inference through llama.cpp. This is a model-server smoke test, not full TIGER AI task autonomy.
- **In progress / blocked on evidence:** correct planner response parsing and tool selection against the live local Qwen endpoint; one bounded task from task creation through persisted plan, worker execution and verified result; live allowlisted research through a deployed proxy; live provider synthesis and semantic citation verification; deployment-stack GitHub Actions run and Docker builds.
- **Not yet delivered:** Codex repository engineering workflow, production multi-process deployment, independent security review, full interactive browser, scheduled workflows and production multi-user operations.
- Keep `main` protected. Continue implementation and documentation on the feature branch, preserve local uncommitted work and backups, and do not merge without explicit authorization and passing required gates.



### Phase 6 quota increment — 2026-12-12
- Added optional `TIGER_TASKS_PER_WORKSPACE_MONTH` enforcement. A task-usage bucket is reserved in the same transaction as task/event persistence; a full bucket returns HTTP 429. Invalid configured values fail closed with HTTP 503. No configured cap means unlimited task creation and is reported as such.
- Authenticated `GET /cloud/usage` reports UTC month, task-creation count, configured cap and remaining count for the caller's workspace. Host CPU/RAM/disk/network observations retain their existing shared-host scope. Provider costs remain unavailable; no paid provisioning is exposed.
- Focused account/quota/task-store tests: **25 passed, 1 skipped, 5 warnings**; full backend suite after this increment: **311 passed, 1 skipped, 9 warnings**. The skipped test requires PostgreSQL configuration. Live PostgreSQL, cross-process quota behavior, additional resource quotas and beta membership/RBAC remain unverified. Phase 6 stays in progress.

**TIGER CLOUD Gate 2 update (2026-12-12):** Typed `CloudProvider`/`CloudServiceAdapter` protocols and observation/job contracts are in `backend/app/cloud_contracts.py`. The Ollama worker deployment queue now has durable two-hour leases, three bounded claims, expiry recovery and tenant-scoped audit events. Focused cloud/dashboard/blueprint tests passed **20 tests**; full backend suite passed **313, 1 skipped** (PostgreSQL integration unavailable). Gate 2's local contract/recovery acceptance is met; live provider and PostgreSQL multi-process behavior are not verified. Next: Gate 3 persistent metric history and real health/event observations, then actual lifecycle adapters. See `COMPLETE_GAP_REGISTER.md`.
### TIGER CLOUD deployment lease fencing — 2026-12-12
Worker status reports are bound to the claimed attempt and active lease. Focused cloud/dashboard/blueprint suite passed **21 tests, 9 warnings**; full backend suite passed **314 tests, 1 skipped, 9 warnings in 44.64 seconds**. PostgreSQL integration was skipped because `TIGER_TEST_POSTGRES_URL` is unset. Static compile and diff checks passed. Gate 2 local contract/runtime/job acceptance is met; service lifecycle adapters and live or multi-process queue behavior remain unverified. Next: Gate 3 stronger health/event observations; current metric history is request-driven, not continuous.

**Gate 2 final local verification (2026-12-12):** The `ModelRuntimeAdapter` contract is used by a concrete Ollama runtime in the registered worker. It installs models and requires real inference before reporting success. Deployment claims use bounded leases, retries, recovery and attempt fencing. Focused cloud control-plane/worker/dashboard/blueprint tests: **27 passed**; full backend suite: **315 passed, 1 skipped, 9 warnings in 43.85 seconds**. PostgreSQL integration was skipped because its test URL is unset. Gate 2 is locally accepted; the complete cloud service lifecycle and live infrastructure are not. Next: Gate 3 stronger health/event observations; current metric history is request-driven, not continuous.

## Final same-session cloud verification — 2026-12-12

- The worker uses the typed `ModelRuntimeAdapter` contract through concrete `OllamaRuntimeAdapter`; it installs the requested model and requires a nonempty Ollama inference result before reporting `running`. Worker updates include the claimed attempt. The API rejects stale/expired attempts and accepts only terminal `running` or `failed` reports.
- Focused cloud control-plane, worker-agent, dashboard and blueprint suite: **27 passed, 9 warnings**. Full backend suite: **316 passed, 1 skipped, 9 warnings in 42.28 seconds**. PostgreSQL integration skipped because `TIGER_TEST_POSTGRES_URL` is unset.
- `pip check`, compileall of changed cloud modules/tests, blueprint JSON parsing and `git diff --check` passed. `pip-audit` is unavailable, so no dependency vulnerability scan is claimed.
- This verifies local code and test doubles only. No live Ollama deployment worker, cloud provider, PostgreSQL multi-process recovery or external deployment was verified. Phase 6 remains `in_progress`; service lifecycle controls, persistent metrics, backup/restore, broader quotas and live acceptance remain open.
- **Next incomplete cloud gate:** Gate 3 — strengthen real health/event observations; current metric history is request-driven, not continuous.

**Gate 3 partial update (2026-12-12):** Cloud overview and monitoring now persist workspace-scoped host snapshots at most once per minute and return recent history; 30-day retention is applied. The API states that sampling is request-driven, not continuous. Focused cloud/worker/dashboard/blueprint tests: **28 passed**; full backend suite: **317 passed, 1 skipped, 9 warnings in 44.50 seconds**. PostgreSQL integration remains unconfigured. Gate 3 is incomplete until scheduled collection, service uptime history, thresholds and alert delivery are implemented and verified.

## General Settings partial implementation — 2026-12-12

Added authenticated `GET/PUT /settings/general`, user/workspace-scoped durable preference storage, strict fields, IANA timezone validation, and dashboard controls for theme (dark/light/system), language (English/Kiswahili), timezone and Enter-to-send. Session view reports no secrets. Provider/model defaults remain server-managed. Focused tests: **9 passed, 5 warnings**; compileall and `git diff --check` passed. Full backend suite and PostgreSQL integration were not run. Scheduled tasks, notifications, profile editing, task execution preferences and React/Vite migration remain incomplete; this is not acceptance of the requested frontend/settings/scheduling scope.

Full backend regression after this increment: **320 passed, 1 skipped, 9 warnings in 44.89 seconds**; PostgreSQL integration skipped because TIGER_TEST_POSTGRES_URL is unset.


### TIGER CLOUD frontend access checkpoint — 2026-12-12
- Diagnosed the local startup: `/` serves the inline HTML/CSS/JavaScript dashboard and cloud/API requests are same-origin; there is no separate frontend build or asset server. A bare local server returned HTTP 200 for `/` but registration failed with HTTP 503 because `TIGER_AI_AUTH_SECRET` was unset. The documented startup command sets it.
- Cloud sections now support `/#/cloud/<section>` fragments, hash-change navigation and refresh/deep-link loading. All cloud requests remain authenticated against the actual backend endpoints; no mock values were added.
- Configured local HTTP smoke verified dashboard HTTP 200, registration 201, all 13 distinct cloud status endpoints 200, hash refresh 200, logout 204 and revoked-token API denial 401. Infrastructure and Compute share `/cloud/infrastructure`; General Settings is `/settings/general`.
- Dashboard/cloud/settings focused tests after final hash-route edits: **23 passed, 5 warnings**. Full backend run during the earlier frontend edit: **320 passed, 1 skipped, 9 warnings**; a full rerun after the final small frontend assertion/code adjustment was not performed.
- Chromium, Node, browser automation, Android browser, console and device network inspection are unavailable. Thus no browser rendering/mobile compatibility or production deployment is claimed. Exact local URL: `http://127.0.0.1:8000/` (on the same Android device running Termux); the documented startup command is in `backend/README.md`.


### Scheduled Tasks partial implementation — 2026-12-12
- Added authenticated schedule create/list/edit, pause/resume/delete and execution-history APIs, persisted in SQLite or PostgreSQL-compatible storage. Inputs validate IANA timezone, aware first-run time, recurrence-specific fields, bounded custom intervals and existing task execution budgets. Audit entries are workspace-scoped.
- Added atomic due-occurrence claim and recurrence advancement for once/hourly/daily/weekly/custom schedules. A background loop starts with FastAPI, claims overdue schedules after restart and persists a planning handoff or planning failure. The handoff creates a normal task and persists its validated plan; actual task execution still depends on the existing `TIGER_AI_ENABLE_WORKER=true` worker configuration.
- Added authenticated Scheduled Tasks dashboard navigation, creation form, listing, pause/resume, delete and history retrieval. Local wall-clock input is converted using the chosen IANA zone. Existing root dashboard delivery was reproduced with TestClient: `GET /` returned HTTP 200 and embedded HTML; no separate asset paths are used. This is HTTP/static evidence, not browser testing.
- Focused schedule/settings/dashboard command: **17 passed, 5 warnings** (including DST wall-time, stale recovery/attempt cap, and mocked planner handoff). Full suite `.venv/bin/python -m pytest -q`: **329 passed, 1 skipped, 9 warnings in 47.75s**; PostgreSQL integration skipped because `TIGER_TEST_POSTGRES_URL` is unset. Local compileall passed.
- Not accepted as done: stale planning handoffs recover with a stable task ID and a three-attempt cap; storage recovery and a mocked planner-to-store handoff are tested. Actual model planning plus configured task-worker execution is not E2E verified, failed task side effects are not automatically retried, and production multi-process recovery/PostgreSQL are unverified. Execution history records terminal task states when the configured worker reaches them; notifications and edit UI remain open. General Settings remains limited to theme/language/timezone/Enter-to-send. Profile, notification, provider/model defaults and task execution preferences are open. React/Vite migration and browser/device verification are unavailable (no Node/browser runtime); no browser success is claimed. Cloud remains local API/static verified only; no live provider/deployment.


Hosted dashboard access investigation: local Uvicorn served `/` and `/health` successfully, and startup with `PORT=8012` returned HTTP 200 for both. The Docker command previously hardcoded port 8000 despite the hosted `PORT` contract; the entrypoint now honors `PORT` with an 8000 local fallback. Static deployment configuration regression is covered by the backend suite. No image build, live deployment, browser rendering or production root cause confirmation was performed.

## Email verification increment — 2026-12-12

Implemented SQLite/PostgreSQL-compatible hashed verification-token storage, expiry/single-use/revocation, account binding, a one-minute issuance cooldown, SMTP delivery reporting, authenticated confirmation and email-change invalidation. Developer Cloud access remains restricted to the exact persisted developer email after confirmation; normal users retain TIGER AI access and get 403 from user-facing Cloud APIs. Focused suite: 36 passed. PostgreSQL runtime integration is added but unavailable locally; browser/device, SMTP delivery, and deployment remain unverified. Phase 6 remains in progress.
