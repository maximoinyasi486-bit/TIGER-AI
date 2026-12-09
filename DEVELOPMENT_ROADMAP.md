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


### Codex groundwork — 2026-12-09
- [x] Added a bounded `coding.code.search` tool for source files already present in the authenticated workspace. It returns paths and line numbers and skips credentials, symlinks, generated folders and oversized files.
- [ ] Existing `workspace.file.read`, `workspace.file.list` and approval-gated `workspace.file.write` provide the initial read/write primitives. This does **not** yet connect a GitHub repository, create remote branches, or run code in a sandbox; those remain required Phase 4 gates.


### GitHub coding integration groundwork — 2026-12-09
- [x] Added allowlist-scoped `github.repo.inspect` and `github.repo.read_file` tools for repository tree/instruction discovery and bounded UTF-8 file reads.
- [x] Added optional token-backed, approval-gated `github.repo.branch.create` and `github.repo.file.write`; writes are restricted to `tiger-ai/<task UUID>` branches and reject main/arbitrary refs and sensitive paths.
- [x] GitHub Actions Backend CI run [48388890093](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48388890093) passed **178 tests, 9 warnings, 7.21 seconds** for these GitHub tools and the full backend suite. These are preliminary repository operations, not complete GitHub OAuth/App integration. Token configuration, live write validation, multi-file patch review, PR workflow and isolated command/test sandbox remain outstanding.


### Static code validation — 2026-12-09
- [x] Added read-only `coding.code.validate` for bounded Python, JSON, TOML and XML syntax/config validation.
- [x] Validator excludes secrets, symlinks and generated directories; it does not import, execute, install packages or run arbitrary commands.
- [x] Backend CI run [48389846289](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48389846289) passed **182 tests, 9 warnings, 6.02 seconds**. Live Render capability check is pending.
- [x] Added an opt-in Docker Engine-backed coding.tests.run tool. It accepts only fixed pytest commands and paths beneath tests/; execution is approval-gated, non-root, network-disabled, read-only, capability-dropped and resource/time bounded.
- [x] The runner creates a disposable workspace snapshot that excludes credentials, symlinks and generated folders; the container receives no API keys or host environment variables.
- [x] Backend CI run [48394448158](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48394448158) passed **197 tests, 9 warnings, 8.19 seconds**, including fixed-command, sandbox hardening, secret filtering, approval and timeout cleanup tests.
- [ ] Real Docker Engine integration and deployment configuration remain pending. The Render service has no Docker socket/image configured, so this capability remains disabled in the deployed service. Never expose the Docker socket over a public network.


### Python symbol navigation — 2026-12-09
- [x] Added read-only `coding.symbols.search` to discover Python classes, functions, async functions and class methods with line numbers using AST parsing only.
- [x] Search is bounded and skips secrets, symlinks, generated directories and oversized files; no module imports or code execution.
- [x] Backend CI run [48390761469](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48390761469) passed **186 tests, 9 warnings, 7.69 seconds**.


### Approval-gated draft pull requests — 2026-12-09
- [x] Added `github.repo.pull_request.create` for token-enabled installations. The source is fixed to the trusted task's `tiger-ai/<task UUID>` branch; the target is fixed to the repository default branch.
- [x] PR creation is classified high-impact and requires explicit user approval. It creates **draft** PRs only; no merge, publish or main-branch write is performed.
- [x] API capability status exposes whether draft PR creation is registered.
- [x] Backend CI run [48391685039](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48391685039) passed **189 tests, 9 warnings, 6.34 seconds**, including task-branch/base/draft enforcement and approval-before-network tests.
- [ ] Live GitHub API creation requires the server-side GitHub token and repository permissions.


### Atomic multi-file repository patches — 2026-12-09
- [x] Added approval-gated `github.repo.patch.apply` for up to 20 UTF-8 text files (256 KiB combined) in a single Git commit on the trusted task branch.
- [x] Uses Git Trees/Commits APIs and a non-forced ref update; rejects duplicate paths, traversal, secret files and oversized patches. Concurrent branch changes fail instead of being force-overwritten.
- [x] Exposed atomic multi-file patch capability in API status.
- [x] Backend CI run [48392423358](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48392423358) passed **192 tests, 9 warnings, 7.21 seconds**.
- [ ] Live GitHub writes remain unavailable until a server-side token is configured.


### Opt-in Docker-isolated Python test runner — 2026-12-09
- [x] Added coding.tests.run, an approval-gated tool that executes only python -m pytest against a .py file under tests/ or the top-level tests/ directory. No model-supplied shell command, arguments or executable are accepted.
- [x] Docker container restrictions: network mode none, non-root UID, read-only root filesystem and workspace mount, all Linux capabilities dropped, no-new-privileges, 512 MiB memory, 0.5 CPU, 128 PID limit, 64 MiB no-exec tmpfs and a 120-second maximum execution timeout.
- [x] Creates a disposable source snapshot; credential paths, symlinks and generated folders are excluded. Snapshot is capped at 2,000 files / 50 MiB / 2 MiB per file.
- [x] Added a minimal pytest sandbox image at backend/sandbox/Dockerfile.
- [ ] CI validation and integration testing against a real Docker Engine remain pending. Render currently has no configured Docker socket or sandbox image, so the capability is not active in the deployed API. Never expose the Docker socket publicly; use a trusted isolated host or restricted socket proxy.
