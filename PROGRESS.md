# TIGER AI Progress

## Current checkpoint
- Date: 2026-12-11
- Branch: `feature/backend-ollama-deployment`
- Base: `origin/feature/backend-ollama-deployment`
- Repository: private GitHub repository `maximoinyasi486-bit/TIGER-AI`

## Verified repository work
- [x] Repository exists and is accessible through the connected GitHub integration.
- [x] Development branch was created from `main`; `main` remains unchanged.
- [x] Initial architecture, roadmap, and agent operating rules are documented.
- [x] FastAPI health endpoint is implemented and covered by an automated test.
- [x] Typed task lifecycle contracts cover task states, bounded execution budgets, task request/record models, and guarded state transitions.
- [x] Model provider contracts define text/tool/vision capabilities, bounded requests, response metadata, and a provider protocol.
- [x] Model router selects the first available compatible provider and fails explicitly when no provider is configured.
- [x] Automated tests cover health, task lifecycle, execution budgets, provider selection, capability filtering, no-provider behavior, and provider identity checks.
- [x] GitHub Actions CI passed on run `48308081878` after pytest import-path configuration.
- [x] GitHub Actions CI passed on run `48308262518` after adding async pytest support.

## Not yet implemented or verified
- Concrete local or hosted model provider and actual inference connectivity.
- Planning/supervisor execution loop.
- Typed tool gateway, approval enforcement, and sandboxed code execution.
- Persistent task/event storage and checkpoint recovery.
- Browser automation.
- Dashboard, authentication, and multi-user isolation.
- Deployment and production operations.

## Resource and safety constraints
No paid API key or always-on free compute is assumed. Provider interfaces do not mean a model is connected. External actions, destructive operations, production deployment, purchases, and secret changes require explicit authorization. Task execution must use bounded budgets and preserve user data.

## Next actions
1. Add supervisor planning contracts and typed tool-policy boundaries.
2. Add a real provider adapter only after its runtime, quotas, and credentials are verified.
3. Add persistence and checkpoint recovery after interfaces and tests are defined.
4. Build the dashboard against the stable task and event APIs.

## Evidence policy
Only mark a check complete after the corresponding GitHub operation or test output confirms it. Keep blockers and failed checks visible; do not convert planned work into completed work.

## Product scope and phase-control update — 2026-12-09
- [x] Added `backend/app/project_blueprint.json` as the machine-readable source of truth for mission, constraints, phase gates, feature inventories, and next required work.
- [x] Added `FEATURE_COVERAGE.md` with 13 Manus-style and 13 Codex-style functional capability groups plus shared platform foundations.
- [x] Exposed the canonical blueprint at `GET /project/blueprint`.
- [x] Added a test that verifies all eight phases and the Manus/Codex feature inventories are present.
- [x] Updated `AGENTS.md` to require reading the blueprint, roadmap, feature matrix, and progress checkpoint before selecting work.
- [ ] Latest CI for the phase-control update is still running; do not mark the newest commit green until run `48310708487` completes.

The feature matrix is a target inventory, not a claim that these features already exist. Each feature remains planned until its implementation and acceptance tests are verified.


## Persistent task workspace implementation — 2026-12-09
- [x] Added SQLite-backed task records and append-only lifecycle event storage.
- [x] Added task create, list, detail, event-history, and cancellation API endpoints.
- [x] Added bounded list pagination and 404/409 handling for missing or invalid task operations.
- [x] Added API tests for create/list/detail, persistence across store reopen, event history, cancellation, and unknown tasks.
- [x] GitHub Actions CI passed on run `48311697485` for commit `681bae6908634d91a55add5251fc327448b1dbdf`.
- [x] Updated the machine-readable blueprint to mark task API and SQLite persistence complete.
- [ ] Authentication and user/workspace ownership are not implemented; current task endpoints are a single-workspace development foundation and must not be exposed as a multi-user service.
- [ ] Runtime execution, retries, worker scheduling, budget enforcement, and checkpoint resume are not implemented.
- [ ] No real model inference provider is connected; planner and tool contracts do not yet constitute autonomous execution.

## Next verified work
1. Add authentication and workspace-scoped task ownership before multi-user exposure.
2. Add task lifecycle timestamps, event pagination, and checkpoint/resume.
3. Implement runtime budget enforcement and worker execution.
4. Upgrade the planner/supervisor to dependency-aware orchestration driven by the canonical project blueprint.


## Authentication and workspace isolation — 2026-12-09
- [x] Added account registration and login endpoints.
- [x] Passwords are stored as salted PBKDF2-HMAC-SHA256 hashes; plaintext passwords are never persisted.
- [x] Added signed, expiring bearer tokens. API startup does not use an insecure built-in signing key; set `TIGER_AI_AUTH_SECRET` to a random value of at least 32 bytes.
- [x] Added per-user workspace records and scoped task queries/mutations/events by both authenticated user and workspace.
- [x] Protected task create/list/detail/events/cancel routes and added `/auth/me`.
- [x] Added tests for unauthenticated access, registration/login, duplicate accounts, password rejection, and cross-user task isolation.
- [x] Task API suite passed CI run `48312934865`; authentication/workspace suite passed CI run `48312941154`.
- [ ] Production hardening remains: rate limiting, email verification/account recovery, token revocation/refresh, shared database for multi-worker deployment, and security review.
- [ ] Existing pre-authentication task rows are retained but are unowned and therefore not visible through authenticated APIs; migrate or explicitly archive them before a production rollout.
- [ ] Background execution, runtime budget enforcement, checkpoint/resume, real model inference, and mobile dashboard remain unimplemented.


## Revocable authentication sessions — 2026-12-09
- [x] Added a persistent per-account token version to the SQLite user record, including a migration-safe default for existing databases.
- [x] Added `POST /auth/logout`; it increments the account token version and invalidates all previously issued bearer tokens for that account.
- [x] Login issues a token carrying the current version; protected task and account routes reject revoked sessions.
- [x] Added regression coverage proving logout invalidates the old token and a fresh login creates a valid session.
- [x] GitHub Actions backend suite passed on run `48313988621` for commit `7598075af546dff30f7e3cf840573731869facac` (27 tests passed).
- [ ] Rate limiting, email verification/recovery, refresh-token rotation, shared multi-worker database, and independent security review remain outstanding.


## Task timestamps, event pagination and checkpoint/resume contract — 2026-12-09
- [x] Added `updated_at` to task records and update transitions; persisted task updates use the modification timestamp for audit events.
- [x] Added stable event-history cursor pagination (`after_event_id`, bounded `limit`, `next_cursor`, `has_more`).
- [x] Added SQLite-backed, monotonically sequenced task checkpoints with workspace-scoped create/list APIs and a 64 KiB state limit.
- [x] Added a safe resume contract: only failed tasks with a stored checkpoint can be re-queued, and the task records `resume_checkpoint_id` for a future worker to consume.
- [x] Added regression tests for pagination, timestamp ordering, checkpoint persistence, resume eligibility and checkpoint size limits.
- [ ] GitHub Actions validation for this increment is pending. No background worker consumes the checkpoint yet; this is a persistence/API contract, not end-to-end execution resume.
- [ ] Runtime budget enforcement, retry worker, provider inference, and dashboard remain outstanding.


## Runtime budget foundation — 2026-12-09
- [x] Added `backend/app/execution.py` with `ExecutionBudgetTracker` and `BudgetExceededError`.
- [x] Step, tool-call, retry and accumulated wall-clock counters are checked before an operation can proceed.
- [x] Budget counters and elapsed time can be serialized into checkpoint state and restored without resetting the accumulated runtime.
- [x] Added six focused regression tests covering each limit, zero allowances, resume state, invalid counters and expired runtime.
- [x] GitHub Actions Backend CI run `48315310656` passed: **38 passed, 5 warnings, 1.77 seconds**.
- [ ] This is a reusable guard, not yet an active worker: no background execution, in-flight operation timeout, worker retry loop or end-to-end checkpoint resume is claimed.
- [ ] Main remains unchanged; implementation is only on `development/tiger-ai-foundation`.


## Durable worker lifecycle foundation — 2026-12-09
- [x] `SQLiteTaskStore.claim_next_task()` atomically claims a queued task under `BEGIN IMMEDIATE`, preventing two workers from claiming the same task row.
- [x] Added owner/workspace-scoped retrieval of the exact checkpoint selected by `resume_checkpoint_id`.
- [x] Added `TaskWorker` with injected executor boundary, persisted planning/running/succeeded/failed lifecycle events, checkpoint restore, and cooperative cancellation.
- [x] Execution context stores budget counters with each checkpoint and enforces the 64 KiB checkpoint bound.
- [x] Regression tests cover successful task execution, failure then exact checkpoint resume, cancellation, exhausted step budget, and duplicate claim prevention.
- [x] GitHub Actions run `48316327692` passed: **43 passed, 5 warnings, 1.65 seconds**.
- [ ] Worker is an execution engine, not yet a deployed always-on service: no lease/heartbeat, stale-task reclamation, process supervisor, forced cancellation of a blocked tool, or automatic retry policy.
- [ ] Planner/model and tool executor are injected interfaces; no real inference provider is connected yet.
- [ ] Main remains unchanged; all changes are on `development/tiger-ai-foundation`.


### Supervised worker polling — 2026-12-09
- [x] Added a long-running `TaskWorker.serve(stop_event)` polling loop with graceful shutdown and bounded idle interval.
- [x] Added regression tests for service polling, stop behavior and invalid polling bounds.
- [x] Latest worker CI run `48316753254`: **45 passed, 5 warnings, 2.02 seconds**.
- [ ] This code is not yet deployed as an always-on service. It still needs an executor factory, process supervisor, worker leases/heartbeats, stale-claim recovery, and production hosting.


### Worker leases, heartbeats and stale-task recovery — 2026-12-09
- [x] Added migration-safe SQLite lease columns: owner, expiry and attempt counter.
- [x] Claims atomically bind a queued task to a worker lease; heartbeat renewals require the same owner and an unexpired lease.
- [x] Worker lifecycle writes are fenced against stale workers after lease loss.
- [x] Recovery re-queues expired tasks only when a durable checkpoint exists and resumes from that exact checkpoint; tasks with no checkpoint fail closed.
- [x] Added tests for renewal, expired lease recovery, no-checkpoint failure and stale-worker fencing.
- [x] GitHub Actions run [48318277339](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48318277339) passed: **48 passed, 5 warnings, 2.28 seconds**.
- [ ] External executors need periodic heartbeat calls during long-running tool operations; blocked calls are not forcibly interrupted.
- [ ] Still required: supervised process deployment, production executor factory, shared database for multiple processes, classified retries, real inference/planner and dashboard.
- [ ] main remains unchanged; changes are confined to development/tiger-ai-foundation.


### Lease and checkpoint fencing hardening — 2026-12-09
- [x] Corrected lease-expiry comparisons to use normalized UTC ISO timestamps.
- [x] Checkpoint persistence now verifies the worker still owns a live running lease inside a write transaction; stale workers cannot save checkpoints after recovery.
- [x] Backend CI run [48318704764](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48318704764) passed: **49 passed, 5 warnings, 2.24 seconds**.
- [ ] Lease safety is cooperative: executor adapters must heartbeat during long tool calls, and external side effects need their own idempotency keys/timeouts.


### OpenAI-compatible inference adapter — 2026-12-09
- [x] Added backend/app/openai_compatible.py using HTTPX for real OpenAI-compatible chat-completions requests.
- [x] Optional API key, explicit endpoint/model configuration, 1–300 second timeout bounds, no credential leakage in transport errors, and Ollama-compatible /v1 endpoint normalization.
- [x] Added runtime HTTPX dependency and six adapter tests covering request construction, parsing, invalid config, unsupported capabilities, malformed payloads, error redaction and environment loading.
- [x] GitHub Actions run [48319350638](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48319350638) passed: **55 passed, 5 warnings, 2.59 seconds**.
- [ ] Live inference endpoint/model connectivity, free-tier quota behavior and actual integration into a planner/supervisor remain unverified. No live model call is claimed.
- [ ] Backend README now documents remote Ollama configuration; the 4GB Android phone remains a client, not the inference host.


### Model-backed planning foundation — 2026-12-09
- [x] Added ModelBackedPlanner using ModelRouter and the new OpenAI-compatible adapter boundary; prompts require strict JSON and explicitly prohibit claiming tool execution.
- [x] PlanningEngine validates task identity, max steps, unique step IDs, dependency references, self-dependencies and DAG acyclicity.
- [x] Added tests for valid JSON planning, malformed model output, unknown dependencies and cyclic dependencies.
- [x] GitHub Actions run [48319996956](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48319996956) passed: **59 passed, 5 warnings, 1.75 seconds**.
- [ ] This is not yet an end-to-end agent: live inference is not configured/verified, plans are not persisted or executed, and supervisor/tool-gateway/approval integration remains.


### Persisted planning API — 2026-12-09
- [x] Added SQLite task-plan storage scoped by owner/workspace and transactional save only while task status is queued.
- [x] Added authenticated POST /tasks/{id}/plan and GET /tasks/{id}/plan endpoints.
- [x] Plan creation emits task.plan.created; plans remain separate from execution state, so planning does not falsely complete a task.
- [x] No configured model returns 503; invalid model output returns 422; provider request errors return 502.
- [x] GitHub Actions run [48320551212](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48320551212) passed: **62 passed, 5 warnings, 2.73 seconds**.
- [ ] Real live inference and output evaluation, persisted supervisor execution, tool authorization/approval and execution resume remain open.


### Dependency-aware supervisor execution foundation — 2026-12-09
- [x] Added `PlanTaskExecutor` to load the authenticated task's persisted plan and execute only tools registered in `ToolGateway`.
- [x] Enforces dependency order, checks cancellation between operations, and consumes step/tool-call budgets before dispatch.
- [x] Persists a checkpoint after every successful step and resumes only from internally consistent completed-step/result state.
- [x] Model-declared approval requirements and approval-required tool registrations are refused before handler dispatch; no approval is inferred from model output.
- [x] Added tests for dependency ordering, checkpoint resume, inconsistent checkpoint rejection, unknown tools, and approval refusal.
- [ ] Production approval queue, real registered research/browser/file tools, executor factory and live provider verification remain outstanding.
- [x] GitHub Actions run [48321996435](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48321996435) passed: **72 passed, 5 warnings, 3.46 seconds**.


### Durable user approval workflow — 2026-12-09
- [x] Added a SQLite-backed approval request queue scoped to each authenticated owner/workspace.
- [x] Worker pauses a running task in `waiting_approval` and releases its lease when a plan step requires approval; the tool handler is not dispatched.
- [x] Sensitive approval argument keys (password, secret, token, authorization, API key and private key) are redacted before the request is persisted or shown to the user.
- [x] Authenticated APIs list pending approvals and accept an explicit approve/reject decision; decisions cannot be replayed.
- [x] Approval is matched against the exact task, plan step, tool name and canonicalized argument payload; the decision is consumed once before tool dispatch. Approval re-queues from a durable checkpoint, while rejection cancels the task.
- [x] Added `create_plan_task_executor` to wire workspace-scoped plan loading and one-time approval consumption into the worker executor.
- [x] End-to-end tests verify pause-before-dispatch, approved resume, rejection, secret redaction, exact-argument matching and replay protection.
- [x] GitHub Actions run [48323377847](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48323377847) passed: **75 passed, 5 warnings, 3.95 seconds**.
- [x] Follow-up CI run [48324415368](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48324415368) passed: **75 passed, 5 warnings, 3.94 seconds**, including one-time approval consumption through the canonical executor factory.
- [ ] Approval UI in the mobile dashboard, external side-effect idempotency, and an independent security review remain outstanding.
- [ ] Live model inference and real browser/research/file tool registrations remain unverified; the queue is a backend capability, not a full Manus deployment.


### Bounded safe retry foundation — 2026-12-09
- [x] Added an explicit `RetryableExecutionError` contract: adapters may raise it only when failure is guaranteed to occur before an external side effect.
- [x] Worker consumes the persisted retry budget, checkpoints progress and budget counters, re-queues from the exact checkpoint, and releases its lease.
- [x] Exhausted retry budgets fail closed; unclassified exceptions and ambiguous timeouts are not automatically retried.
- [x] Tests cover one safe retry and resume, retry-budget exhaustion, and refusal to retry an unclassified timeout.
- [x] GitHub Actions run [48325115757](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48325115757) passed: **78 passed, 5 warnings, 4.54 seconds**.
- [ ] No production tool adapter currently raises the safe-retry signal; adapters must prove no side effect occurred and use idempotency controls before opting in.


### Mobile-first dashboard foundation — 2026-12-09
- [x] Added a responsive dashboard served at `/` with registration, login and logout.
- [x] Added task creation/listing, task detail and event history, plan generation, cancellation and checkpoint resume controls.
- [x] Added pending approval cards with explicit approve/reject actions.
- [x] Dashboard renders API data with DOM text nodes rather than injecting untrusted HTML; bearer token is held in session storage.
- [x] Added a route test for dashboard availability and core workspace controls.
- [x] GitHub Actions run [48325908493](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48325908493) passed: **80 passed, 5 warnings, 6.67 seconds**.
- [x] Authenticated SSE progress streaming and workspace artifact upload/list/download are now implemented and CI-verified (run 48348463964, 151 tests).
- [ ] Richer task logs, accessibility/device testing and a deployed worker remain outstanding.


### Workspace-scoped file tools — 2026-12-09
- [x] Added read, list and write text-file tools scoped to the authenticated task workspace; tool handlers receive trusted server-side task/workspace context, never model-supplied workspace IDs.
- [x] Enforced path traversal, absolute path, symlink and credential-file protections; text operations are bounded to 48 KiB and directory listings to 100 entries.
- [x] File writes require explicit user approval through the durable approval workflow; read/list are read-only.
- [x] Added tests for workspace isolation, traversal, symlink rejection, sensitive-file blocking, size limits, contextual tool access and approval gating.
- [x] GitHub Actions run [48326652572](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48326652572) passed: **85 passed, 5 warnings, 3.49 seconds**.
- [x] Authenticated artifact upload/list/download and bounded PDF/DOCX/XLSX parsing are implemented; CI run 48348463964 passed 151 tests.
- [ ] Generated artifact packaging/conversion/export, OCR, browser automation and web research remain outstanding.


### Opt-in same-process background worker — 2026-12-09
- [x] Added `TIGER_AI_ENABLE_WORKER=true` to start the cooperative worker inside the FastAPI process and stop it with the application lifespan.
- [x] Worker claims only tasks with a persisted plan; unplanned queued tasks remain queued instead of being incorrectly failed.
- [x] Planner receives the actual registered tool catalog and rejects model-generated tool names that are not registered.
- [x] Canonical executor factory registers workspace file tools and wires one-time approval consumption.
- [x] Added tests for plan-aware claiming, registered-tool-only planning and worker startup/shutdown.
- [x] GitHub Actions run [48327821817](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48327821817) passed: **90 passed, 9 warnings, 4.18 seconds**.
- [ ] This is an opt-in in-process worker for a single-process SQLite deployment, not a separately supervised or horizontally scalable worker service.


### End-to-end approved file task — 2026-12-09
- [x] Added an end-to-end API + in-process worker test: create task, persist a plan, worker pauses before a workspace file write, user approves, worker resumes and writes the file.
- [x] Verified the approval becomes `consumed` after the file write and the task reaches `succeeded`.
- [x] GitHub Actions run [48328361786](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48328361786) passed: **91 passed, 9 warnings, 4.43 seconds**.
- [ ] This verifies the workspace file workflow only; browser/research, uploads, artifact handling and live model connectivity remain outstanding.


### User-controlled project memory — 2026-12-09 (validation pending)
- [x] Added typed memory contracts with bounded key/value/category/retention fields.
- [x] Added authenticated workspace-scoped create/upsert, list, single-item delete and clear-all endpoints.
- [x] Added SQLite tenant-scoped persistence, expiry cleanup during reads and unique keys per workspace.
- [x] Reject credential-like memory keys and common bearer/private-key/API-key value patterns.
- [ ] GitHub Actions run [48329624887](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48329624887) is running; do not mark verified until it completes.
- [ ] Memory retrieval in planner context, dashboard controls, audit/privacy review and deletion-retention policy tests remain.


### Project memory → planner context — 2026-12-09 (validation pending)
- [x] Planning dependency loads memory only from the authenticated user's workspace after token revocation checks.
- [x] Planner receives at most 20 entries, with each value truncated to 1,000 characters.
- [x] Prompt explicitly treats memory as user-provided context rather than system instructions and tells the model not to reveal unrelated private context.
- [ ] CI run [48329903808](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48329903808) is running; verify before marking this integration complete.
- [ ] Dashboard memory management UI and independent privacy/security review remain.


### Project memory and planner integration — verified 2026-12-09
- [x] Authenticated workspace-scoped memory create/upsert, list, single-item delete and clear-all APIs.
- [x] Retention selectable from 1 to 365 days; expired items are removed during reads.
- [x] Credential-like keys and common bearer/private-key/API-key patterns are rejected.
- [x] Planner receives only the current user's latest 20 memory entries, capped at 1,000 characters each; prompt labels them untrusted user context.
- [x] GitHub Actions run [48329903808](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48329903808) passed: **97 passed, 9 warnings, 4.95 seconds**.
- [ ] Dashboard memory controls, independent privacy/security review and explicit user-facing memory export remain.


### Mobile dashboard project memory controls — verified 2026-12-09
- [x] Added a responsive memory panel to the dashboard with key/value/category and retention selection.
- [x] Added memory list with expiry dates, per-entry deletion, upsert-by-key and confirmed clear-all.
- [x] Untrusted memory content is rendered with DOM textContent, not HTML injection.
- [x] Dashboard tests cover presence of the memory controls and API wiring.
- [x] GitHub Actions run [48330196162](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48330196162) passed: **97 passed, 9 warnings, 5.07 seconds**.
- [ ] Independent privacy/security review and export/download remain.


## Research tool foundation — 2026-12-09
- [x] Added `backend/app/research.py` with exact-host HTTPS allowlisting, URL canonicalization, IP-literal/local-host rejection and mandatory HTTPS egress proxy configuration.
- [x] Added typed read-only `research.fetch_page` and `research.collect_sources` tools to the existing ToolGateway. The latter accepts 1–5 unique URLs concurrently; both are exposed to planning only when `TIGER_AI_RESEARCH_PROXY_URL` and `TIGER_AI_RESEARCH_ALLOWED_DOMAINS` are configured.
- [x] Fetches reject redirects, unsupported content types, invalid UTF-8, timeouts and responses over 512 KiB; HTML extraction ignores script/style/iframe/form/nav/footer/svg content and limits returned text to 12,000 characters.
- [x] Each source carries canonical URL, title, retrieval timestamp, stable citation identifier, SHA-256 content hash and `content_is_untrusted=true`.
- [ ] No direct outbound-network fallback exists. The HTTPS egress proxy must enforce DNS/IP egress denial for private, loopback, link-local, multicast and reserved IPv4/IPv6 destinations; this deployment control and live connectivity are not independently verified.
- [x] GitHub Actions run [48333396725](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48333396725) passed: **106 passed, 9 warnings, 5.00 seconds**. An intermediate run [48333308338](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48333308338) failed because the new concurrent collector lacked its `asyncio` import; the import was added and the complete suite then passed.\n- [ ] Multi-source research synthesis, source cross-checking, final report packaging, artifact persistence and isolated browser sessions remain incomplete.


### Authenticated live task progress stream — 2026-12-09
- [x] Added `GET /tasks/{task_id}/events/stream` using Server-Sent Events (SSE), authenticated bearer access, user/workspace scoping and durable event cursor replay.
- [x] Stream emits event IDs and JSON event payloads, periodic keepalives, terminal task state, and stops on disconnect or a five-minute connection budget.
- [x] Dashboard consumes SSE with fetch streaming (so bearer authorization headers remain supported), resumes from the last event ID after reconnect, and renders event data through DOM text nodes.
- [x] Added API tests for auth enforcement, terminal event replay and cross-workspace isolation.
- [x] GitHub Actions run [48334926876](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48334926876) passed: **109 passed, 9 warnings, 6.95 seconds**.


### Live task progress stream — verified 2026-12-09
- [x] Added authenticated `GET /tasks/{task_id}/events/stream` Server-Sent Events (SSE) endpoint with user/workspace scoping and durable event cursor replay.
- [x] Events include monotonic IDs and JSON payloads; keepalives are sent every 15 seconds; terminal task state closes the stream; disconnect and a five-minute connection budget stop the generator.
- [x] The dashboard consumes SSE with fetch streaming so bearer tokens remain in Authorization headers, renders events through DOM text nodes, and reconnects from the last received event ID.
- [x] Session revocation is rechecked during the stream; dashboard handles unauthorized responses by clearing its session.
- [x] Tests cover unauthenticated access, terminal event replay, proper SSE framing and cross-workspace isolation.
- [x] GitHub Actions run [48334926876](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48334926876) passed: **109 passed, 9 warnings, 6.95 seconds**.
- [ ] Live device/network testing, external process supervision and artifact delivery remain outstanding; forceful termination of non-cooperative external processes requires the future isolated sandbox.


### Cooperative in-flight tool cancellation — validation pending
- [x] PlanTaskExecutor now checks persisted task cancellation while each registered tool coroutine is running.
- [x] Owner cancellation propagates to the in-flight tool coroutine via asyncio task cancellation; registered adapters must cooperate and must not suppress `CancelledError`.
- [x] Added a regression test that blocks inside a tool, cancels the owner task, and verifies the tool's cancellation cleanup runs.
- [x] GitHub Actions run [48335487720](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48335487720) passed: **110 passed, 9 warnings, 7.87 seconds**. The cancellation contract is cooperative; isolated process supervision is still required to terminate non-cooperative external processes.


### Research evidence dataflow and checkpoint-safe dossier — verified 2026-12-09
- [x] Supervisor now passes completed step results and the current step's declared dependency IDs only to contextual tools.
- [x] Added read-only `research.build_evidence_dossier`; it accepts only completed declared dependencies that returned `research.collect_sources` records, deduplicates citations and returns a structured evidence pack.
- [x] Dossier output explicitly states that it is not independent verification or natural-language model synthesis; page content remains untrusted evidence.
- [x] Bounded tool output to keep durable task checkpoints under the existing 64 KiB limit: `fetch_page` returns up to 3,500 text characters, `collect_sources` up to 1,400 per source, and dossier up to 1,200 per source. SHA-256 hashes remain tied to the full extracted source text.
- [x] Added regression tests for contextual step-result flow, dependency-only access, Unicode payload bounds and source truncation metadata.
- [x] GitHub Actions run [48336928730](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48336928730) passed: **116 passed, 9 warnings, 5.48 seconds**. An earlier run [48336843154](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48336843154) exposed a stale assertion after the dependency error message was tightened; the assertion was corrected and the full suite passed.
- [ ] Search-engine discovery, model-based synthesis, independent fact verification, live proxy security/connectivity validation and final artifact packaging remain outstanding.


### Search-driven research toolchain — verified 2026-12-09
- [x] Added optional DuckDuckGo HTML search via `research.search_web`, enabled only when the search hostname is explicitly allowlisted alongside permitted evidence domains.
- [x] Added `research.collect_search_results` to fetch up to five allowlisted search hits from a completed declared dependency; every candidate URL is revalidated by the strict HTTPS fetcher.
- [x] Added supervisor result retention rules: preserve results required by pending declared dependencies, prune consumed outputs before checkpointing, and retain only the final step output when a plan completes.
- [x] Regression tests cover search parsing/filtering, redirects, declared-dependency access, dataflow, result pruning and checkpoint snapshots.
- [x] GitHub Actions run [48339376335](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48339376335) passed: **121 passed, 9 warnings, 8.44 seconds**.
- [ ] Search results and fetched pages are still untrusted evidence. Natural-language model synthesis, independent fact-checking, live proxy/egress validation, browser automation and final artifact delivery remain outstanding.


### Optional model-backed research synthesis — verified 2026-12-09
- [x] Added `research.synthesize_dossier`, registered only when an OpenAI-compatible model endpoint and model name are explicitly configured in the backend environment.
- [x] The synthesis tool reads only a completed, declared evidence-dossier dependency and sends bounded source excerpts plus the task goal to the configured model.
- [x] The system instruction marks all source excerpts as untrusted data and explicitly prohibits following embedded page instructions.
- [x] The returned report must cite only source identifiers present in the dossier; unknown or absent citations fail closed. Output size and token count are bounded.
- [x] The result records provider/model identity and token usage when supplied, and explicitly states that independent verification was not performed.
- [x] No model endpoint means no synthesis tool is registered; no fake report is generated. A local Ollama-compatible endpoint can be used without a paid API key; hosted providers may incur charges and free quotas are not guaranteed.
- [x] GitHub Actions run [48340380377](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48340380377) passed: **123 passed, 9 warnings, 5.22 seconds**.
- [ ] Live model connectivity, model quality evaluation, cross-source fact-checking and browser research remain outstanding.


### Authenticated provider status endpoint — implementation added 2026-12-09
- [x] Added `GET /system/providers/status`, protected by bearer authentication and active-session validation.
- [x] Reports whether an OpenAI-compatible model is configured, provider/model identifiers, and whether research fetch/search/synthesis tools are registered.
- [x] Reports connectivity as `not_checked`; the endpoint does not make a network request or imply that a configured endpoint is reachable.
- [x] Reports worker enabled/running state without exposing environment values, endpoint hostnames, API keys or other secrets.
- [x] Added tests for unauthenticated access, missing configuration, configured local model, and invalid configuration redaction.
- [ ] Hosted CI validation and live endpoint connectivity remain pending. Main remains unchanged.


- [x] GitHub Actions run [48342031613](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48342031613) passed: **127 passed, 9 warnings, 6.30 seconds**. The provider-status endpoint and its four security/configuration tests are included in this full backend suite.


### Isolated read-only browser foundation — verified 2026-12-09
- [x] Added typed `browser.open_page` tool, registered only when the strict HTTPS research egress proxy and hostname allowlist are configured.
- [x] Browser navigation uses the same exact-host allowlist, redirect rejection, HTTPS-only proxy path, response-size/time limits and no-direct-network policy as research fetching.
- [x] Each task receives a distinct in-memory session identifier and bounded navigation history; page content is not retained in session state and no cookies, local storage, scripts, downloads or authenticated browser state are supported.
- [x] Page text is marked untrusted and includes source citation, retrieval timestamp and content hash.
- [x] Tests cover task-to-task session isolation, history bounds, trusted task identity and rejection of unknown arguments.
- [x] GitHub Actions run [48343720356](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48343720356) passed: **131 passed, 9 warnings, 6.32 seconds**.
- [ ] This is a read-only, non-JavaScript browser foundation, not full interactive browser automation. Login, clicking/forms, downloads, persistent profiles, live proxy validation and independent security review remain pending.


### Bounded document extraction foundation — 2026-12-09
- [x] Added typed read-only `workspace.document.read` for PDF, DOCX and XLSX files in the authenticated workspace; it reuses workspace path, symlink and credential-file protections.
- [x] Added limits for input size, extracted output, PDF pages, DOCX paragraphs/tables and spreadsheet sheets/rows/columns/cells. Spreadsheet values are read with `data_only`; no macros, scripts or embedded code are executed.
- [x] Extracted content is explicitly marked untrusted; unsupported formats, encrypted PDFs, missing files, traversal and oversized inputs fail closed.
- [x] Added focused tests for PDF/DOCX/XLSX extraction, workspace isolation boundaries, typed tool arguments and read-only risk classification.
- [x] GitHub Actions Backend CI run `48346227985` passed: **138 passed, 9 warnings, 5.94 seconds**. Logs confirm dependency installation and the full backend test suite succeeded.
- [x] Workspace artifact storage and authenticated upload/list/download are implemented; CI run 48348463964 passed 151 tests.
- [ ] Generated report packaging, conversion/export, OCR for scanned PDFs and full task-to-artifact delivery remain open.


### Workspace artifact upload/download — verified 2026-12-09
- [x] Added workspace-isolated immutable artifact storage with generated UUID names, metadata, SHA-256, timestamps and safe filename handling.
- [x] Added authenticated upload, list and attachment-download endpoints; upload streams are bounded at 10 MiB and workspace storage is capped at 100 artifacts.
- [x] Allowed only PDF, DOCX, XLSX, TXT, Markdown, CSV, PNG, JPEG and WebP extensions; HTML, SVG, scripts, executables and macro-enabled Office formats are rejected. Files are never executed.
- [x] Dashboard now supports file selection, upload, artifact listing and authenticated download.
- [x] GitHub Actions run `48350600954` passed **156 tests, 9 warnings, 5.53 seconds**. Added approval-gated `workspace.artifact.create_text` for generated Markdown, CSV and text deliverables. Dashboard keyboard focus, live status announcements and reduced-motion affordances are also covered. Added typed `workspace.artifact.extract` for uploaded PDF/DOCX/XLSX and SHA-256/size verification before download/extraction.
- [x] Uploaded PDF/DOCX/XLSX files are now connected to the typed read-only `workspace.artifact.extract` tool; content remains untrusted and parser limits apply.
- [x] Internal artifact storage is blocked from generic workspace file tools; artifact integrity is checked before download and extraction.
- [ ] Generated artifact packaging, conversion/export, OCR, accessibility/device testing and deployed worker integration remain open.


### Dashboard accessibility affordances — verified 2026-12-09
- [x] Added keyboard-visible focus indicators, `aria-live="polite"` announcements for key status values, and reduced-motion CSS support.
- [x] Dashboard accessibility affordance test passed as part of CI run `48349986199`: **155 passed, 9 warnings, 8.03 seconds**.
- [ ] Full accessibility audit with assistive technology, contrast evaluation and real Android device/browser testing remains pending.


### Approval-gated generated text artifacts — verified 2026-12-09
- [x] Added typed `workspace.artifact.create_text` tool to save Markdown, CSV and plain-text deliverables in the authenticated workspace artifact library.
- [x] The tool is classified reversible and requires the normal explicit approval workflow; content is bounded to 48 KiB and artifact metadata/integrity controls are reused.
- [x] Tests verify unapproved requests pause, approved requests save the artifact, and the saved artifact can be read/downloaded with SHA-256 verification.
- [x] CI run `48350600954` passed **156 tests, 9 warnings, 5.53 seconds**.
- [ ] PDF/report rendering, generated spreadsheets from datasets, citation-rich report packaging and broader artifact formats remain open.


### Research report artifact pipeline — verified implementation 2026-12-09
- [x] Registered `research.publish_report` when both a model synthesis provider and workspace artifact store are configured.
- [x] The publisher accepts only completed declared dossier/synthesis dependencies and checks every report citation against the dossier before producing a Markdown file.
- [x] Saving is approval-gated; the generated file uses existing workspace isolation, 48 KiB bound, SHA-256 metadata and authenticated artifact download.
- [x] Initial CI run `48353765603` exposed test setup issues; both were corrected. Final Backend CI run [48354174045](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48354174045) passed: **158 passed, 9 warnings, 7.74 seconds**.
- [ ] No claim of independent fact verification or live model/provider connectivity is made.


### Research report publishing and phase alignment — 2026-12-09
- [x] Verified repository implementation of approval-gated `research.publish_report`: it requires completed declared dossier/synthesis dependencies, validates report citation IDs against the dossier, and stores a Markdown artifact with source URLs, titles, retrieval timestamps, model identity and verification limits.
- [x] GitHub Actions run [48354174045](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48354174045) completed successfully: **158 passed, 9 warnings, 7.74 seconds**.
- [x] Updated `backend/app/project_blueprint.json` and `FEATURE_COVERAGE.md` to reflect current Phase 3 research/artifact capabilities and explicit remaining gates.
- [ ] No live proxy or model endpoint has been verified; CI uses mocked provider/network tests. Independent fact verification and an end-to-end live research task remain incomplete.
- [ ] `main` remains untouched; continue only on `development/tiger-ai-foundation` until Phase 3 evidence and review gates are met.


### Research proxy validation hardening — 2026-12-09
- [x] Unified HTTPS egress-proxy validation for both `ProxyResearchFetcher` and `ProxyDuckDuckGoSearch`; reject HTTP, embedded credentials, non-standard ports, query strings and fragments; normalize proxy host and exact allowlist hostnames.
- [x] Added regression coverage for unsafe search-proxy configurations and hostname normalization.
- [x] Backend CI run [48355536771](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48355536771) passed: **159 passed, 9 warnings, 10.41 seconds**.
- [ ] This code-level validation does not independently prove the deployed proxy enforces DNS/IP destination restrictions or prevent DNS rebinding; live proxy/network verification remains a required Phase 3 gate.


### Model endpoint credential transport hardening — 2026-12-09
- [x] The OpenAI-compatible provider now rejects malformed ports and refuses to send API-key credentials over plain HTTP to non-loopback hosts; HTTPS is required for remote keyed providers.
- [x] Preserved keyless HTTP support for local/self-hosted inference endpoints such as Ollama, including loopback development setups.
- [x] Added regression tests for remote HTTP credential rejection, malformed ports, and supported keyless/local configurations.
- [x] Backend CI run [48356115495](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48356115495) passed: **160 passed, 9 warnings, 6.85 seconds**.
- [ ] Live inference is still unverified because no real model endpoint is configured; provider tests use mocked HTTP transport. Research egress proxy DNS/IP enforcement is also still unverified.


### Live model endpoint connectivity diagnostics — verified 2026-12-09
- [x] Added an authenticated provider-status connectivity probe against the OpenAI-compatible `/v1/models` endpoint (or equivalent path when the configured base URL does not end in `/v1`).
- [x] Probe timeout is capped at five seconds, redirects are not followed, and the response exposes only `reachable` or `unreachable`; missing provider configuration remains `not_checked`.
- [x] API credentials are sent only to the already validated provider endpoint and are never returned in status output or error text.
- [x] The first endpoint integration run exposed one stale test expectation; it was corrected. Final Backend CI run [48357520262](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48357520262) passed: **161 passed, 9 warnings, 6.15 seconds**.
- [ ] Reachability of `/v1/models` does not prove chat completion/inference, model quality, quota availability or production readiness. No real user endpoint has been configured or verified; live inference smoke test remains open.
- [ ] Live research proxy DNS/IP enforcement and DNS-rebinding resistance remain unverified.


### Provider connectivity probe regression coverage — verified 2026-12-09
- [x] Made the connectivity probe use the injected HTTP transport when supplied, enabling deterministic transport-level tests without real network access.
- [x] Added tests for the exact `/v1/models` URL, bearer credential transport, redirect rejection (no second request), and network-error handling as `unreachable`.
- [x] Backend CI run [48358307515](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48358307515) passed **164 tests, 9 warnings, 6.83 seconds**.
- [ ] This validates probe behavior under mocked transport only. A real provider endpoint and successful chat-completions inference are still not configured or verified.


### Provider-status blueprint reconciliation — verified 2026-12-09
- [x] Corrected the canonical project blueprint to match the implemented authenticated live model-list reachability probe (five-second cap, no redirects, secret-safe `reachable`/`unreachable` result).
- [x] Re-ran Backend CI for the blueprint change: [48359069394](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48359069394) passed **164 tests, 9 warnings, 6.84 seconds**.
- [ ] This is still endpoint-reachability validation only. A real successful chat-completions inference smoke test, model quality/quota checks and live research-proxy DNS/IP enforcement remain blocked on an actual configured provider/proxy environment.


### C11 PostgreSQL runtime, persistent MinIO and off-site backup — implementation in progress, 2026-12-10
- [x] Added a PostgreSQL DB-API compatibility layer and explicit PostgresTaskStore; TIGER_AI_POSTGRES_URL selects PostgreSQL for accounts/tasks/events/checkpoints/approvals/memory.
- [x] Added PostgreSQL selection for the Cloud Control plane through TIGER_CLOUD_POSTGRES_URL; connectivity-only variables do not silently switch runtime stores.
- [x] Added PostgreSQL 17 service-container integration coverage in Backend CI. The last completed PostgreSQL CI run passed **202 tests, 9 warnings** and verified account creation/case-insensitive lookup, task creation/claim, and Cloud Control schema initialization. Expanded lease/heartbeat/completion/checkpoint/event coverage is awaiting the latest CI run.
- [x] Added self-hosted Compose stack with PostgreSQL 17, separate tiger_ai and tiger_cloud databases, named persistent volumes for PostgreSQL and MinIO, private MinIO bucket, and least-privilege workspace-prefix application credentials.
- [x] Added an optional daily off-site backup runner using pg_dump, S3-compatible upload, remote read-back SHA-256 verification, manifests and retention.
- [x] Added a restore-drill utility that refuses non-empty targets, downloads and validates the remote archive, restores it with pg_restore --exit-on-error, and checks required application tables.
- [x] Added CI validation/build steps for the self-hosted Compose stack and backup runner; latest run is pending/queued and must pass before merge.
- [ ] PostgreSQL has not yet been provisioned in the Render workspace; no runtime migration/cutover has been executed against production data.
- [ ] MinIO Compose stack has not been deployed to a VPS/dedicated host; named volumes are a deployment template, not a live persistent volume.
- [ ] No off-site S3 bucket/credentials or scheduled backup has been provisioned; no real remote backup or restore drill has been executed.
- [ ] Do not mark C11 production-ready or merge to main until infrastructure is approved/provisioned, both SQLite stores are migrated and verified, the backend is switched to both PostgreSQL URLs, and off-site backup/restore has passed against real cloud resources.


### Phase 1 task workspace — verified locally, 2026-12-11
- [x] Added a Projects & Context view backed by authenticated workspace project-category memory. The view states that dedicated project entities and task grouping are not supported by the current backend.
- [x] Added conversation history rename and confirmed delete actions using the existing authenticated APIs; opening, persistent messages, workspace isolation and persistence after reopening the SQLite store are covered.
- [x] Added an accessible chat response-in-progress status and dashboard coverage for the task/chat/history/projects/files/approvals/memory/providers/connectors/diagnostics panels and responsive slide-out navigation.
- [x] Updated the blueprint, roadmap, feature matrix and progress record to report Phase 1 complete against its exit criteria: task create/monitor/cancel/retrieve, user/workspace isolation, and durable events. Phase 1 deliverables and core worker lifecycle paths have automated coverage.
- [x] Final backend test suite: **233 passed, 1 skipped, 9 warnings, 34.47 seconds** using the existing `.venv` (Python 3.14). The initial run found one stale blueprint-status assertion; after correcting it, the full rerun passed.
- [x] `pip check`: no broken requirements. `compileall`: passed. `/health` via isolated FastAPI TestClient: HTTP 200 with `{"status":"ok","service":"tiger-ai-api","version":"0.6.0"}`. Project blueprint JSON validation and `git diff --check` passed. Existing migration/database tests ran as part of the full suite; this increment required no schema migration.
- [ ] No frontend package/build/test command, Node runtime or browser runtime is available in this environment; automated frontend verification is limited to backend-served markup/API wiring tests. Real-device and assistive-technology checks remain pending.
- [ ] Dedicated Projects CRUD/task grouping, forceful termination of non-cooperative external processes, production multi-process worker supervision, live provider inference, full logs, and production authentication/security hardening are outside the verified Phase 1 implementation and remain future work. The worker is opt-in and single-process; provider-dependent chat reports unavailable/error responses honestly.


### Phase 2 agent brain and model routing — verified locally, 2026-12-11
- [x] Hardened model-output validation so model-generated steps must carry explicit IDs and unknown top-level or step fields are rejected. Existing task identity, step budget, dependency reference/cycle, secret-argument, and registered-tool checks remain enforced before persistence.
- [x] Added actual local HTTP end-to-end coverage from configured OpenAI-compatible adapter through ModelRouter, ModelBackedPlanner, authenticated plan API, SQLite persistence/retrieval and cross-user access denial. The test needs no internet access or paid key.
- [x] Added provider regression coverage for quota/HTTP errors, connection failure and timeout; verified responses redact provider messages, prompt contents and API credentials. The timeout test confirms one attempt and no implicit retry.
- [x] Provider configuration rejects unsafe provider IDs and rejects provider/model identity fields that contain the configured API key, preventing accidental status/error exposure from misconfigured identity fields.
- [x] Focused provider/router/planner/API/memory suite: **42 passed, 5 warnings**. Final backend suite: **238 passed, 1 skipped, 9 warnings, 35.22 seconds**.
- [ ] External provider connectivity, live inference quality, hosted quota/cost behavior, and production inference deployment remain unverified because no live endpoint was configured. The local HTTP integration is not evidence of external connectivity.
- [ ] Security/quality follow-up: independent prompt-injection/privacy review and live model-output quality evaluation remain pending. Model memory is labeled untrusted in prompt context; plans are validated and dispatched only through registered typed tools, with arbitrary shell execution unavailable.
- Phase 2 evidence-based status: **in progress, approximately 85% locally verifiable**. Adapter/router, local planner integration, persistence isolation and memory acceptance checks pass; the remaining percentage reflects external connectivity/quota/quality and independent review gates.


### Phase 3 Manus research and execution — local implementation review, 2026-12-11
- Audited the existing research, browser, document/artifact, approval, worker, task-event and checkpoint paths before changing Phase 3 code. Preserved all pre-existing worktree changes and untracked backups/scripts.
- Updated multi-source research collection to continue after individual fetch failures. Successful sources remain available and failures are represented only as `{url, status: unavailable}`; raw transport exception text is not exposed. Evidence dossiers carry unavailable source metadata forward, and model synthesis is instructed to distinguish sourced statements, model inference and unresolved claims.
- Existing verified controls remain in place: HTTPS-only source URLs; normalized exact-host allowlists; mandatory configured HTTPS egress proxy; redirect refusal; private/IP-literal and local hostname rejection; 15-second default request timeout; bounded response bytes/content types; at most five concurrent source fetches; and read-only browser sessions without scripts, cookies, downloads or persistent profiles.
- Focused local suite command: `.venv/bin/python -m pytest backend/tests/test_research.py backend/tests/test_browser.py backend/tests/test_document_files.py backend/tests/test_workspace_artifacts.py backend/tests/test_supervisor.py backend/tests/test_worker.py backend/tests/test_tasks_api.py backend/tests/test_auth_workspace.py -q` — **94 passed, 5 warnings, 12.58 seconds**.
- Full backend suite command: `.venv/bin/python -m pytest -q` — **241 passed, 1 skipped, 9 warnings, 33.55 seconds** after the final research code change.
- Additional checks: `.venv/bin/python -m pip check` — no broken requirements; `.venv/bin/python -m compileall -q backend` — passed; `.venv/bin/python -m json.tool backend/app/project_blueprint.json` — passed; `git diff --check` — passed.
- Deterministic tests now cover timeout redaction, malformed but readable HTML, empty/unavailable search, partial source availability, and unavailable-source propagation into dossiers. Existing tests cover SSRF/private/IP-literal and exact-host rejection, redirects, oversized/invalid content, citation-ID rejection, approval-gated publishing, workspace/user isolation, authentication, cancellation, checkpoint/recovery, document extraction limits, and artifact integrity.
- Phase 3 evidence-based status: **in progress, approximately 70% locally implemented and tested**. Research collection/dossiers, read-only browser foundation, bounded PDF/DOCX/XLSX extraction, artifact storage, approvals, task event history, cancellation and checkpoint resume exist. Full interactive browser, spreadsheet/data analysis, OCR/export, semantic citation verification and complete configured live task delivery remain incomplete.
- Security and live-integration gates: local tests cannot prove the configured proxy's DNS resolution policy, IPv4/IPv6 private/link-local/multicast/reserved blocking, DNS-rebinding resistance or redirect destination enforcement at the network layer. No external search provider, model endpoint or Internet availability was tested. Citation ID traceability does not prove that cited source text entails a model claim; independent fact verification is absent. Browser remains read-only and non-interactive. No deployment, publication, commit or push was performed.


### Phase 3 network audit and local research delivery — verified locally, 2026-12-11
- Audited the actual `ProxyResearchFetcher` path, read-only browser registration, task worker/supervisor, SQLite checkpoint/approval storage, workspace artifact store and authenticated task/artifact/approval APIs before changing tests. Existing research implementation changes and all unrelated tracked/untracked work were preserved.
- Added deterministic address-literal regression cases spanning IPv4 and IPv6 loopback, private/unique-local, link-local, multicast, reserved/documentation, unspecified, IPv4-mapped IPv6 and common metadata-service IPs. All IP literals are rejected before request dispatch. Exact hostname tests include subdomain and deceptive suffix cases. Redirect coverage now points at the IPv4 metadata address and asserts the client makes only the original request.
- Network boundary finding: the application does not resolve research hostnames and cannot validate the proxy's resolved peer IP. It enforces HTTPS, exact requested-host allowlisting and redirect refusal, and uses only the configured HTTPS proxy. Blocking private/reserved/metadata destinations after DNS resolution and resisting DNS rebinding are delegated to that external egress proxy; no proxy was available for verification. No private or sensitive real-world targets were accessed.
- Added `backend/tests/test_research_e2e.py`: authenticated owner creates a task; two local MockTransport sources succeed and one source fails; the evidence dossier and deterministic synthesis are checkpointed; citations are checked against dossier entries and an unknown ID is rejected; publishing pauses for approval; SQLite is reopened while paused; owner approval resumes the worker; downloaded artifact SHA-256 and citation are checked; another user cannot retrieve the task or artifact.
- Focused command: `.venv/bin/python -m pytest backend/tests/test_research.py backend/tests/test_research_e2e.py backend/tests/test_browser.py backend/tests/test_workspace_artifacts.py backend/tests/test_approvals.py backend/tests/test_supervisor.py backend/tests/test_worker.py backend/tests/test_tasks_api.py backend/tests/test_auth_workspace.py -q` — **106 passed, 5 warnings, 13.24 seconds**.
- Full backend command: `.venv/bin/python -m pytest -q` — **258 passed, 1 skipped, 9 warnings, 46.01 seconds**.
- `.venv/bin/python -m pip check`, `.venv/bin/python -m compileall -q backend`, blueprint JSON validation and `git diff --check` passed.
- Phase 3 remains **in progress, approximately 72% locally implemented and tested**. The local workflow does not prove semantic citation entailment. Live proxy DNS/IP controls, DNS-rebinding resistance, external search/provider availability, live inference and semantic citation review remain unverified. No deployment, external publication, commit, push, branch switch or Phase 4 work was performed.


### Phase 3 HTTPS egress boundary — local implementation, 2026-12-11
- Added `backend/app/egress_proxy.py`, a separately runnable TLS HTTPS CONNECT proxy with exact hostname allowlisting, bearer proxy authentication, per-connection DNS resolution, whole-answer-set IPv4/IPv6 public-address validation, direct socket connection to a validated sockaddr, 64 connection limit, bounded DNS/connect and idle timeouts, a 2 MiB directional tunnel cap, and generic structured logs.
- Destination TLS remains within the CONNECT tunnel. The proxy does not terminate destination TLS; the existing HTTPX client verifies certificate and hostname for the requested origin. Each new CONNECT is re-resolved and revalidated. The research fetcher rejects redirects; a new CONNECT for another hostname would also have to pass proxy allowlist/DNS checks.
- Research and DuckDuckGo clients send the configured proxy token using HTTPX Proxy headers, set `trust_env=False`, and fail tool registration when URL, exact allowlist or a 32-character token is absent/invalid. Browser requests use the same research fetcher. No HTTP research/browser direct fallback is registered.
- Documented separate service configuration, certificate, private network/firewall, egress policy and operational requirements in `backend/README.md`; updated phase roadmap, feature coverage and blueprint with local-vs-external evidence.
- Initial focused run exposed an IP-literal allowlist normalization test failure; the allowlist now rejects IP literals. Focused proxy/research/browser suite then passed **65 tests**. The full backend suite passed **278 tests, 1 skipped, 9 warnings** before adding the final explicit no-socket-after-denial test. `pip check`, `compileall`, blueprint JSON parse and `git diff --check` passed before that last test addition.
- Remaining verification: rerun focused and full tests after the final test/doc changes. There is not yet a local CONNECT/TLS integration test for certificate hostname mismatch, client proxy token transport, or tunnel transfer limits. No live proxy, certificate, firewall, destination, external network, or deployment has been used or verified. Independent review remains required; this code is not a production security certification.
- Phase 3 stays **in progress, approximately 74% locally implemented/tested**. Egress policy logic now exists locally, while production-safe independent deployment, live research/model task, semantic citation verification, and fuller browser capabilities remain gates.
- Final verification after all code/test/doc changes: focused proxy/research/browser suite **66 passed**; full backend suite **279 passed, 1 skipped, 9 warnings** (34.50 seconds); `pip check` reported no broken requirements; `compileall`, blueprint JSON validation and `git diff --check` passed.


### Phase 3 CONNECT/TLS integration audit — 2026-12-11
- Inspected `backend/app/egress_proxy.py`, `backend/app/research.py`, proxy/research/browser tests, backend README, requirements, and deployment references. The current proxy terminates TLS only for its own listener; CONNECT payload remains end-to-end TLS, and HTTPX validates the origin hostname using the requested URL. Proxy resolution rejects an entire unsafe DNS answer set and the socket connects to the exact validated sockaddr without re-resolution. Research clients use only the configured proxy, set `trust_env=False`, require a 32-character token at environment configuration, and refuse redirects.
- The loopback integration tests use a monkeypatched resolver scoped to the test process; no resolver/address-policy override is exposed by the production proxy. Added cancellation cleanup for a socket during an in-progress outbound connect.
- Initial tests used `cryptography.x509` and were skipped on this Python 3.14 build; that limitation is resolved by the OpenSSL CLI helpers recorded in the following verification checkpoint. No production certificate or key is used.
- Current focused command `.venv/bin/python -m pytest backend/tests/test_egress_proxy.py backend/tests/test_egress_proxy_integration.py backend/tests/test_research.py backend/tests/test_research_e2e.py backend/tests/test_browser.py -q`: **73 passed, 0 skipped, 5 warnings**. Local TLS covers proxy/origin trust and SAN checks, proxy token transport, allowlist decisions, and hostile environment proxy configuration. DNS tests cover policy rejection, answer changes and no socket after denial; relay tests cover idle and byte limits; cancellation closes both a connecting socket and a remote socket in an active tunnel.
- Final full backend command `.venv/bin/python -m pytest -q`: **285 passed, 1 skipped, 9 warnings**. The sole skip is PostgreSQL integration because `TIGER_TEST_POSTGRES_URL` is unset. `pip check`, `compileall`, blueprint JSON validation and `git diff --check` passed.
- Phase 3 remains **in progress, approximately 74% locally implemented/tested**. External deployment, firewall/network isolation, production DNS behavior, deployed concurrency/shutdown behavior, live research/provider inference, independent security review and semantic citation correctness remain unverified.


### Phase 3 HTTPS CONNECT/TLS integration — verified locally, 2026-12-11
- Replaced the TLS integration tests' `cryptography.x509` dependency with reusable OpenSSL CLI helpers in `backend/tests/tls_helpers.py`. The helper creates temporary independent trusted/untrusted CAs and SAN-bearing origin/proxy certificates and fails with an actionable error if the OpenSSL executable is missing. No production key or certificate is used.
- Exercised the production `EgressProxy.handle` code behind a local TLS listener and a local Python `ssl` HTTPS origin. The client verifies both the HTTPS proxy certificate and the destination origin certificate; no external network is contacted. Test-only resolver injection maps synthetic allowlisted names to loopback and is not exposed in production.
- Local TLS checks verify successful CONNECT to trusted origin, rejection of an untrusted CA and incorrect SAN, required/invalid proxy bearer token, allowed host success and disallowed host denial. The test also sets a hostile `HTTPS_PROXY` variable and verifies the explicit mandatory proxy route succeeds with `trust_env=False`.
- Added cancellation coverage proving a socket opened during outbound connection setup is closed when the task is cancelled. Relay tests enforce the documented 2 MiB directional cap and idle timeout. Existing DNS tests cover private, loopback, link-local, reserved, unspecified, metadata and mixed public/private answers; they assert denied answer sets never reach socket creation and verify changing answers are rechecked. Research/browser tests cover redirect refusal and proxy-only client configuration.
- Focused command `.venv/bin/python -m pytest backend/tests/test_egress_proxy.py backend/tests/test_egress_proxy_integration.py backend/tests/test_research.py backend/tests/test_research_e2e.py backend/tests/test_browser.py -q`: **73 passed, 0 skipped, 5 warnings**.
- Full backend command `.venv/bin/python -m pytest -q`: **285 passed, 1 skipped, 9 warnings**. The one skip is PostgreSQL integration (`TIGER_TEST_POSTGRES_URL` is not configured). `.venv/bin/python -m pip check`, `.venv/bin/python -m compileall -q backend`, `.venv/bin/python -m json.tool backend/app/project_blueprint.json` and `git diff --check` passed.
- Security review found no production direct fallback or environment proxy inheritance in the research/browser client path. Environment construction requires proxy URL, hostname allowlist and a 32-character token; redirect following is disabled. The proxy validates all resolved addresses and connects to the validated sockaddr without a second name lookup. No production TLS verification weakening was found. Local end-to-end tests do not verify production DNS answers, external firewall/isolation, deployed concurrency/shutdown behavior, live research/provider inference, or semantic citation correctness.
- Phase 3 remains **in progress (approximately 74% locally implemented/tested)**. External proxy deployment with trusted certificate/private listener/outbound policy, independent security review, and a complete live research-to-artifact task remain gates. No commit, push, deployment, merge, branch switch, or main modification occurred.


### Phase 3 deployment-readiness audit and operational proxy verification — local, 2026-12-11
- [x] Audited Dockerfile, Compose, Render manifest, proxy entrypoint, backend environment construction, research/browser clients, and deployment documentation. Added a separate non-root `Egress.Dockerfile` and Compose proxy service. The API reaches it by private Compose service DNS; no proxy host port is published. TLS verification uses an explicit additional proxy CA while retaining system roots for provider connections. Proxy health is checked by a CA/hostname-verified TLS handshake.
- [x] Proxy overload now returns HTTP 503 instead of queueing indefinitely. Capacity is counted across DNS/connect setup and active tunnels and is released on all exit paths. SIGINT/SIGTERM closes the listener, drains active handlers for up to 30 seconds, then cancels remaining tasks. Mandatory TLS cert/key, exact hostname allowlist and >=32-character token are checked before serving; connection, idle, byte, and container CPU/memory limits are explicit.
- [x] Added tests for maximum concurrency, capacity rejection/recovery, graceful drain with an active tunnel, setup cancellation at shutdown deadline, idle timeout cleanup, per-direction byte caps, five repeated listener start/stop cycles and 40 concurrent invalid-auth attempts.
- [x] Added `backend/scripts/verify_live_egress.py`. Local `--help` check passed; no live connection was attempted. The script requires proxy URL, token, exact allowlist, allowed HTTPS URL and known redirect URL; rejects destination DNS containing non-global IPs, checks allowed fetch/disallowed `.invalid` host/invalid authentication/no redirect-follow, records safe host/IP/status outcomes, suppresses response bodies and credentials, and always reports `external_firewall_verified: false`.
- [x] Final focused command `.venv/bin/python -m pytest backend/tests/test_egress_proxy.py backend/tests/test_egress_proxy_integration.py backend/tests/test_research.py backend/tests/test_research_e2e.py backend/tests/test_browser.py -q`: **80 passed, 5 warnings, 10.06 seconds**.
- [x] Final full backend `.venv/bin/python -m pytest -q`: **292 passed, 1 skipped, 9 warnings, 42.24 seconds**. The skip is PostgreSQL integration because `TIGER_TEST_POSTGRES_URL` is unset. `pip check`: no broken requirements; `compileall`: passed; `json.tool` blueprint validation: passed; script `--help`: passed; Compose YAML parsed; `git diff --check`: passed.
- Deployment audit: Render same-region private service communication supports backend-to-proxy private routing, but does not stop backend direct Internet egress. Render documentation does not establish per-service outbound firewall enforcement. Render services need manual certificate/key/CA secret-file provisioning and a correct internal hostname/SAN; a starter private service can incur cost. Compose networking similarly does not restrict API outbound traffic. Host/network firewall isolation is necessary and has not been configured or verified. No proxy-only external firewall claim is made.
- Research-to-artifact readiness still needs: live public allowlisted source, deployed proxy and trusted cert/CA/token, explicit real model endpoint/model ID and successful completion inference, then task/event/source dossier/synthesis/approval/artifact evidence. Local provider adapter tests and provider-list reachability do not meet inference verification.
- Separate statuses: **local tests verified**; **live external proxy verification pending**; **deployment/private network/firewall verification pending**; **provider inference verification pending**. Phase 3 remains in progress, Phase 4 remains not started. No commit, push, merge, deploy, paid API use or branch switch occurred.


### Phase 3 deployment configuration correction — 2026-12-11
- Corrected Compose to mount `egress-ca` explicitly at `/run/secrets/egress-ca.crt` in both API and proxy. API CA and proxy `SSL_CERT_FILE` values match; proxy TLS cert/key paths point to existing read-only mounts and the port remains service-only.
- Live verification reads the token from `TIGER_EGRESS_VERIFY_TOKEN`; `--token` is rejected and rejected argument values are omitted. HTTPS TLS validation, `trust_env=False`, `follow_redirects=False`, exact hostname allowlist, public-only DNS checks, invalid-auth and redirect checks, and `external_firewall_verified: false` remain.
- Added Docker-free static Compose/CLI tests for secret paths, TLS mounts, shared token source, unpublished proxy port, proxy-only research configuration, image secret handling, safe token input/output, and verifier security requirements. Added PyYAML to development requirements.
- Documented Render Secret File names and paths per service, proxy certificate SAN requirement, shared-token rotation, and that starter plans are not a free deployment plan. No Render firewall capability is claimed.
- Deployment/CLI tests: **7 passed**. Focused proxy/research/browser plus static tests: **87 passed, 5 warnings**. Full backend: **300 passed, 1 skipped, 9 warnings** (PostgreSQL integration skipped because `TIGER_TEST_POSTGRES_URL` is unset).
- `pip check`, compileall, blueprint JSON validation, Compose and Render YAML parsing, verifier help, and `git diff --check` passed. Docker is unavailable; no image build or Compose runtime test was run. No live deployment/network verification. Phase 3 remains **in progress**; Phase 4 remains **not started**.


### Phase 3 Deployment Stack CI repair — 2026-12-11
- Updated `.github/workflows/deployment-stack-ci.yml` to create random CI-only API and proxy credentials, use the Compose allowlisted hosts, and generate a temporary CA and proxy certificate with `DNS:egress-proxy` SAN. The step uses an EXIT trap to remove `.env` and generated certificates/keys on success or failure; values are not printed.
- CI now runs `docker compose config --quiet` and `docker compose build api egress-proxy`, which map to `Dockerfile` and `Egress.Dockerfile`. Existing PostgreSQL/MinIO stack validation and off-site backup-runner image build remain. The workflow does not start Compose services or publish images.
- Added regression checks covering the Compose build targets and temp fixture lifecycle, CA secret targets, TLS verification/authentication configuration, and unpublished proxy port.
- Local deployment configuration plus live egress CLI tests: **10 passed**. Focused proxy/research/browser tests: **80 passed, 5 warnings**. Full backend suite: **302 passed, 1 skipped, 9 warnings**; the PostgreSQL integration is skipped because `TIGER_TEST_POSTGRES_URL` is unset.
- `pip check`, `compileall`, blueprint JSON validation, Compose and Render YAML parsing, and `git diff --check` passed. Docker is unavailable locally and GitHub Actions has not run; Compose Docker validation and both image builds remain unverified. No live deployment/firewall verification. Phase 3 remains **in progress** and Phase 4 remains **not started**.
- No commit, push, merge, deployment, or branch switch occurred.

### Complete implementation mission — investigation checkpoint — 2026-12-12
- Preserved the existing `feature/backend-ollama-deployment` worktree, including the modified `backend/app/planning.py` and all untracked backups/scripts.
- Added `COMPLETE_GAP_REGISTER.md`, `IMPLEMENTATION_PROGRESS.md`, `PHASE_ACCEPTANCE_REPORT.md`, and `FINAL_VERIFICATION_REPORT.md` with requirement-level evidence and accurate unresolved phase gates.
- Inspected required project controls, route declarations, tests, workflows, dirty worktree and the planner diff. No completion status was upgraded.
- Initial system-Python invocation lacked pytest. The existing repository `.venv` worked: focused planner suite **15 passed**; full backend suite **305 passed, 1 skipped, 9 warnings**. PostgreSQL integration skipped because `TIGER_TEST_POSTGRES_URL` is unset.
- Phase 0–1 remain historically recorded complete; Phase 2–3 remain in progress; Phases 4–7 remain incomplete. Planner regressions were repaired locally; live Qwen inference, deployed egress/cloud, Docker builds, browser/device checks and Codex sandbox execution remain unverified or blocked.
- `git diff --check` and blueprint JSON validation passed. Next run hosted Backend CI (including PostgreSQL), then satisfy live Phase 2 and Phase 3 gates in dependency order. See `IMPLEMENTATION_PROGRESS.md`.
- Follow-up planner repair: full suite initially exposed five failures in planner validation/memory prompt behavior. Restored bounded project-memory context and generic validation errors without raw model output, preserved safety guidance, raised the relevant-tool prompt cap to five for multi-step plans, and restored output sizing from the task budget. Added regression tests for output redaction and multi-tool selection.
- Focused planner tests passed **15/15**. Full backend suite after the final code change: **305 passed, 1 skipped, 9 warnings in 41.81s**. The PostgreSQL test skipped because `TIGER_TEST_POSTGRES_URL` is unset. Blueprint milestone updated; Phase 2 remains in progress pending live inference and hosted CI.

- Runtime probe: local port 11434 is listening but returns HTTP 404 for Ollama `/api/tags`; no model/provider settings are present in the environment. Available RAM was 523 MiB, so local model inference was not attempted. Phase 2 live Qwen E2E remains blocked pending a valid endpoint and suitable compute.

### TIGER CLOUD control-panel implementation checkpoint — 2026-12-12
- Added a read-only host metrics adapter with explicit scope/unknown values and authenticated cloud read endpoints for overview, infrastructure, services, provider/model diagnostics, monitoring, networking, security, usage and safe settings presence. Existing worker/deployment/database/storage endpoints remain integrated.
- Added all 14 requested cloud dashboard sections; selections call real backend endpoints and render via `textContent`. Unsupported service actions and unavailable telemetry are stated explicitly.
- Focused cloud/dashboard regression: **18 passed, 9 warnings**; final full suite **311 passed, 1 skipped, 9 warnings** in 44.17 seconds. Tests cover unauthenticated denial, workspace-scoped worker inventory, no credential exposure, absent-provider handling, monthly task-quota reporting and dashboard endpoint mappings.
- Focused cloud/dashboard suite: **18 passed, 9 warnings**; final full suite **311 passed, 1 skipped, 9 warnings** in 44.17 seconds. Full backend suite: **311 passed, 1 skipped, 9 warnings**; PostgreSQL integration skipped because `TIGER_TEST_POSTGRES_URL` is unset. `git diff --check` and blueprint JSON validation are recorded after final review. These results verify local API/static behavior only. Live cloud, Docker, model provider, PostgreSQL, object store, CPU/GPU utilization, full audit coverage, persistent metrics/monitoring, backup drill, resource quota enforcement beyond monthly task creation, remote service controls and device/browser behavior remain unverified or missing. No deployment or paid resource was initiated.
- The canonical blueprint now tracks the explicitly requested cloud task as `current_phase: phase_6`, `phase_6: in_progress`; earlier Phase 3 remains incomplete. This does not imply phase acceptance.
- Read-only GitHub Actions check found Backend CI run [48895084117](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48895084117) and Deployment Stack CI run [48895084325](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48895084325) successful on committed HEAD `e9eeac0`. The current uncommitted cloud and planner changes are not included in those runs.


### Phase 6 workspace task quota — locally verified, 2026-12-12
- Added `workspace_task_usage` buckets keyed by workspace and UTC month. Task creation reserves a bucket slot and writes the task plus initial event in one transaction. Configurable limit uses `TIGER_TASKS_PER_WORKSPACE_MONTH`; absent means unlimited, invalid values fail closed, and exhausted limits return HTTP 429.
- `/cloud/usage` now reports the authenticated workspace's current-month task creations, cap, remaining count and enforcement mode. Existing host metrics are explicitly shared-host observations; model-provider cost remains unavailable.
- Tests: focused `.venv/bin/python -m pytest backend/tests/test_cloud_control_plane.py backend/tests/test_tasks_api.py backend/tests/test_database.py -q` — **25 passed, 1 skipped, 5 warnings**; full `.venv/bin/python -m pytest -q` — **311 passed, 1 skipped, 9 warnings**. The PostgreSQL integration test is skipped because `TIGER_TEST_POSTGRES_URL` is unset.
- Tenant isolation test confirms one workspace's task usage does not appear in another workspace. Limit test confirms rejection at cap. No live PostgreSQL/concurrent multi-process test, deployment or paid provisioning was performed. Quotas for other resource types, RBAC and workspace membership remain outstanding; Phase 6/accounts quotas stays **in progress**.
- Historical checkpoint superseded by the Gate 2 update below: typed contracts, lease recovery and attempt fencing are now locally tested. Next is Gate 3 persistent metric history; actual provider lifecycle adapters remain incomplete.

### TIGER CLOUD Gate 2 — typed contracts and bounded deployment recovery — 2026-12-12
- Added `backend/app/cloud_contracts.py` with typed cloud job/operation states, observation/result records, and provider/service adapter protocols. These contracts do not imply a provider is configured.
- Existing asynchronous model deployment claims now use durable two-hour leases and persisted attempt counts. Expired claims are recovered and audited; the worker may claim a job at most three times, after which it fails closed. Deployment status is typed, and job listing exposes its attempt/lease state.
- Added worker credential denial and lease recovery/exhaustion coverage. Focused cloud/dashboard/blueprint suite: **21 passed, 9 warnings**. Full backend regression: **314 passed, 1 skipped, 9 warnings in 44.64 seconds**. PostgreSQL integration remains skipped because `TIGER_TEST_POSTGRES_URL` is unset. `git diff --check`, compileall and blueprint JSON parsing passed.
- Gate 2's local contract and lifecycle acceptance is met for the existing Ollama worker deployment queue. This does not prove multi-process claim safety on PostgreSQL or a live deployment/provider; no external infrastructure was exercised. Audit records are tenant-scoped.
- Exact next incomplete gate: Gate 3 remains partial; improve Cloud Overview with durable metric history and stronger real health/event observations, then continue lifecycle adapters and other module gates. The cloud mission remains incomplete.

### TIGER CLOUD deployment lease fencing — 2026-12-12
- Worker status updates now require the attempt number issued by the durable job claim and are accepted only while that exact attempt's lease is active. Expired or reclaimed-attempt updates return HTTP 409; the worker agent sends its claim attempt.
- Focused cloud/dashboard/blueprint tests: **21 passed, 9 warnings**. Full backend regression: **314 passed, 1 skipped, 9 warnings in 44.64 seconds**. PostgreSQL integration skipped because `TIGER_TEST_POSTGRES_URL` is unset.
- `pip check`, Python compileall for touched modules, and `git diff --check` passed. `pip-audit` is not installed in the repository environment; no dependency vulnerability scan is claimed.
- No live cloud worker/provider or multi-process PostgreSQL queue was available. Gate 2 local contract/runtime/job acceptance is met. Service lifecycle controls and PostgreSQL multi-process behavior are unverified.
Historical gate checkpoint superseded by the final Gate 2 verification below; current next work is Gate 3 persistent metric collection and alerting.

### Gate 2 completion update — concrete Ollama runtime contract — 2026-12-12
- The typed `ModelRuntimeAdapter` contract is now used by the concrete `OllamaRuntimeAdapter` in the remote worker. The worker installs through Ollama and verifies real inference before reporting deployment success. Completion reports are bound to the current lease attempt.
- Final focused cloud control-plane/worker/dashboard/blueprint suite: **27 passed, 9 warnings**. Full backend regression: **315 passed, 1 skipped, 9 warnings in 43.85 seconds**. PostgreSQL integration skipped because `TIGER_TEST_POSTGRES_URL` is unset. `git diff --check`, compileall and blueprint JSON checks passed.
- Gate 2 local acceptance is met for typed contracts, worker-backed model deployment and bounded recovery. This is not live-provider or PostgreSQL multi-process evidence. Service lifecycle controls remain unsupported/incomplete.
- Exact next incomplete cloud gate: Gate 3 — strengthen real health/event observations; current metric history is request-driven, not continuous.

## Final same-session cloud verification — 2026-12-12

- The worker uses the typed `ModelRuntimeAdapter` contract through concrete `OllamaRuntimeAdapter`; it installs the requested model and requires a nonempty Ollama inference result before reporting `running`. Worker updates include the claimed attempt. The API rejects stale/expired attempts and accepts only terminal `running` or `failed` reports.
- Focused cloud control-plane, worker-agent, dashboard and blueprint suite: **27 passed, 9 warnings**. Full backend suite: **316 passed, 1 skipped, 9 warnings in 42.28 seconds**. PostgreSQL integration skipped because `TIGER_TEST_POSTGRES_URL` is unset.
- `pip check`, compileall of changed cloud modules/tests, blueprint JSON parsing and `git diff --check` passed. `pip-audit` is unavailable, so no dependency vulnerability scan is claimed.
- This verifies local code and test doubles only. No live Ollama deployment worker, cloud provider, PostgreSQL multi-process recovery or external deployment was verified. Phase 6 remains `in_progress`; service lifecycle controls, persistent metrics, backup/restore, broader quotas and live acceptance remain open.
- **Next incomplete cloud gate:** Gate 3 — strengthen real health/event observations; current metric history is request-driven, not continuous.

### TIGER CLOUD Gate 3 partial increment — metric history — 2026-12-12
- `/cloud/overview` and `/cloud/monitoring` now persist tenant-scoped host observations and return recent metric history. Collection is request-driven, throttled to at most one sample per workspace/minute, and prunes samples older than 30 days. UI/API labels make clear that this is not continuous monitoring.
- Tenant-isolation and cadence tests pass. Focused cloud control-plane/worker/dashboard/blueprint suite: **28 passed, 9 warnings**. Full backend suite: **317 passed, 1 skipped, 9 warnings in 44.50 seconds**. PostgreSQL integration skipped because `TIGER_TEST_POSTGRES_URL` is unset. `git diff --check`, compileall and blueprint JSON validation passed.
- Gate 3 remains incomplete: there is no scheduled collector, service uptime history, threshold evaluation or alert delivery. Concurrent PostgreSQL sampling and live metrics remain unverified.
- Exact next incomplete gate: Gate 3 — implement scheduled metric collection and alert thresholds/delivery, then continue to service lifecycle adapters.

## General Settings partial increment — 2026-12-12

- Added authenticated workspace-scoped `GET/PUT /settings/general`; strict validation accepts theme (dark/light/system), language (en/sw), IANA timezone and Enter-to-send. Preferences persist through SQLite/PostgreSQL-compatible storage and are returned without secrets.
- Added existing-dashboard controls with load/reload, save, status/error states, mobile-compatible layout and theme application. Provider/model selection remains server-managed because no safe per-user API exists.
- Added tests for authentication, validation, workspace isolation, store-reopen persistence and dashboard wiring. Focused run: **9 passed, 5 warnings**. `compileall` and `git diff --check` passed. Full backend and PostgreSQL suites not run.
- Still incomplete: all Scheduled Tasks functionality and worker execution; notifications, editable profile and execution preferences; React/Vite/Tailwind migration and browser/device verification. No task is represented as scheduled or executed.

- Full backend suite after this increment: **320 passed, 1 skipped, 9 warnings in 44.89 seconds**; PostgreSQL integration skipped because TIGER_TEST_POSTGRES_URL is unset.


### TIGER CLOUD frontend access and HTTP verification — 2026-12-12
- Inspected FastAPI entrypoint/router registration, static dashboard delivery, inline scripts/styles, cloud API mappings, auth/session handling, CORS, Docker/Render configuration and documented startup. There is no separate frontend build/package or external asset dependency. Dashboard and APIs use same-origin paths.
- Reproduced bare startup: `GET /` and `/health` returned 200, while account registration returned 503 because `TIGER_AI_AUTH_SECRET` was unset. Repeated with an ephemeral verification-only secret and isolated temporary database.
- Uvicorn startup logs confirmed the local app served `/` and `/health`; `curl` returned HTTP 200 for both on port 8011 and with `PORT=8012`. Root/dashboard delivery was not the local failure. The container entrypoint had hardcoded 8000 despite hosted `PORT`; changed it to honor `${PORT:-8000}` and added a deployment configuration regression test. This is a likely hosted access fix; no Docker build or live deployment verification was performed.
- Added shareable/hash-routed cloud sections: selecting a view writes `/#/cloud/...`; browser history and direct refresh reopen the section and fetch its authenticated API. Existing auth token validation and logout revocation remain in effect. Added dashboard regression assertions for hash routes and General Settings wiring.
- Live local HTTP evidence: dashboard 200; registration 201; all 13 distinct cloud section API endpoints 200; `/#/cloud/overview` refresh 200; logout 204; revoked token then receives 401. Cloud sections make actual backend requests, not mock requests. Compute and Infrastructure currently map to the same endpoint; General Settings uses authenticated `/settings/general`.
- Focused dashboard/cloud/settings tests after the final hash-route and regression assertion edits: **23 passed, 5 warnings in 10.23s**. Full backend suite **320 passed, 1 skipped, 9 warnings in 45.94s** ran during the earlier frontend edit; it was not rerun after the final small hash-route assertion/code adjustment. PostgreSQL integration is skipped because `TIGER_TEST_POSTGRES_URL` is unset. Re-run focused dashboard suite after final edit.
- No Chromium, Node, browser automation or Android browser is available. These are HTTP/API and static wiring checks only; browser console, failed asset requests, actual login interaction, visual layout, mobile behavior and production deployment remain unverified. Local startup: from repository root, set `TIGER_AI_AUTH_SECRET` to a random value at least 32 bytes, then run `.venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000`; open `http://127.0.0.1:8000/` in the same-device Android browser. See `backend/README.md`. Phase 6 and frontend acceptance remain incomplete pending browser/device verification and the other phase gates.


### Scheduled Tasks partial implementation — 2026-12-12
- Added authenticated schedule create/list/edit, pause/resume/delete and execution-history APIs, persisted in SQLite or PostgreSQL-compatible storage. Inputs validate IANA timezone, aware first-run time, recurrence-specific fields, bounded custom intervals and existing task execution budgets. Audit entries are workspace-scoped.
- Added atomic due-occurrence claim and recurrence advancement for once/hourly/daily/weekly/custom schedules. A background loop starts with FastAPI, claims overdue schedules after restart and persists a planning handoff or planning failure. The handoff creates a normal task and persists its validated plan; actual task execution still depends on the existing `TIGER_AI_ENABLE_WORKER=true` worker configuration.
- Added authenticated Scheduled Tasks dashboard navigation, creation form, listing, pause/resume, delete and history retrieval. Local wall-clock input is converted using the chosen IANA zone. Existing root dashboard delivery was reproduced with TestClient: `GET /` returned HTTP 200 and embedded HTML; no separate asset paths are used. This is HTTP/static evidence, not browser testing.
- Focused schedule/settings/dashboard command: **17 passed, 5 warnings** (including DST wall-time, stale recovery/attempt cap, and mocked planner handoff). Full suite `.venv/bin/python -m pytest -q`: **329 passed, 1 skipped, 9 warnings in 47.75s**; PostgreSQL integration skipped because `TIGER_TEST_POSTGRES_URL` is unset. Local compileall passed.
- Not accepted as done: stale planning handoffs recover with a stable task ID and a three-attempt cap; storage recovery and a mocked planner-to-store handoff are tested. Actual model planning plus configured task-worker execution is not E2E verified, failed task side effects are not automatically retried, and production multi-process recovery/PostgreSQL are unverified. Execution history records terminal task states when the configured worker reaches them; notifications and edit UI remain open. General Settings remains limited to theme/language/timezone/Enter-to-send. Profile, notification, provider/model defaults and task execution preferences are open. React/Vite migration and browser/device verification are unavailable (no Node/browser runtime); no browser success is claimed. Cloud remains local API/static verified only; no live provider/deployment.

### TIGER CLOUD Developer Access — 2026-12-12
- Added a persisted `email_verified` account flag (default false for existing and new accounts) and account identity lookup. Cloud user-facing API authorization now validates token expiry/signature, account existence, revocation version, persisted email, and persisted verification status. Only `maximoinyasi486@gmail.com` with `email_verified=true` is accepted; request headers/body and token email claims cannot grant access. Ordinary users receive HTTP 403 from direct Cloud read/control APIs and still use normal TIGER AI endpoints.
- Kept GPU heartbeat and deployment job endpoints on their separate worker bearer-token authentication. GPU hardware records remain populated from authenticated worker heartbeat payloads only; inventory lists real registered workers and their latest reported hardware.
- Dashboard Cloud navigation starts hidden, then `/auth/me` reveals it only when the server reports `developer_access=true`; Cloud route handling also checks that state. Cloud view paths were checked against registered backend routes, including `/cloud/models/deployments`, `/cloud/gpu/workers`, database and storage status.
- Tests: focused `.venv/bin/python -m pytest backend/tests/test_cloud_control_plane.py backend/tests/test_cloud_worker_agent.py backend/tests/test_dashboard.py backend/tests/test_auth_workspace.py -q` — **34 passed, 5 warnings**. Full `.venv/bin/python -m pytest -q` — **333 passed, 1 skipped, 9 warnings in 47.53 seconds**. PostgreSQL test skipped because `TIGER_TEST_POSTGRES_URL` is unset.
- Remaining blockers: there is no email verification issuance/confirmation workflow; a trusted operator must set the developer account's persisted `email_verified` flag. No browser/device rendering, live cloud/provider, deployment or PostgreSQL integration was performed. Phase 6 remains in progress.

## Email verification workflow — 2026-12-12

Added the complete authenticated email verification flow and safe SQLite/PostgreSQL-compatible token migration. Existing/new accounts remain unverified until a valid message token is confirmed by that same authenticated account. Token plaintext is never stored; new requests revoke prior active tokens, requests are throttled to one per minute, and expired/reused/revoked/mismatched tokens fail. SMTP credentials are environment-only; endpoint/dashboard report missing configuration and delivery failure without claiming sent mail. Email changes require current-password reauthentication and invalidate verification. Only the exact persisted developer email gains TIGER CLOUD after confirmation; ordinary users keep TIGER AI and Cloud API 403 behavior. Focused command: `.venv/bin/python -m pytest backend/tests/test_email_verification.py backend/tests/test_auth_workspace.py backend/tests/test_cloud_control_plane.py backend/tests/test_dashboard.py -q` → **36 passed, 5 warnings**. Added PostgreSQL lifecycle assertions to existing opt-in integration test; not run locally because `TIGER_TEST_POSTGRES_URL` is absent. Browser/device and live SMTP are unavailable.
