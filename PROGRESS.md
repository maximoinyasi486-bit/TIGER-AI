# TIGER AI Progress

## Current checkpoint
- Date: 2026-12-09
- Branch: `development/tiger-ai-foundation`
- Base: `main`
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
- [x] GitHub Actions run [48339376335](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48339376335) passed: **120 passed, 9 warnings, 8.44 seconds**.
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


---

## TIGER CLOUD roadmap kickoff — 2026-12-10
- [x] Created isolated branch: roadmap/tiger-cloud-foundation, based on feature/backend-ollama-deployment. No changes were made to main.
- [x] Added the self-hosted TIGER CLOUD architecture and delivery phases C0–C8 to DEVELOPMENT_ROADMAP.md.
- [x] Roadmap explicitly separates control plane, compute plane, model serving, data plane, agent plane, Codex sandbox and Studio.
- [x] Documented free-tier-first constraints, no paid resource provisioning without explicit approval, model-license checks, and no unlimited-free-compute claims.
- [x] Preserved existing FastAPI/provider architecture and specified PostgreSQL portability so Supabase remains optional rather than a hard dependency.
- [ ] Machine-readable cloud capability inventory and autonomous checkpoint file are being added in this branch.
- [ ] No application code, cloud resource, model deployment or live inference was changed or verified in this documentation-only increment.
- [ ] Existing PR #3 (Codex tools) and PR #4 (Hugging Face Docker preparation) remain separate, open draft PRs; neither is merged by this work.
- [ ] Next implementation gate: inspect existing backend/database abstractions and tests, then add a portable PostgreSQL repository adapter only if it fits the current architecture. Do not switch production storage or provision external resources before integration tests and explicit approval.
- [ ] Validation for this documentation increment: pending GitHub Actions run after the branch PR is opened.


## Independent TIGER CLOUD project scaffold — 2026-12-10
- [x] Created `tiger-cloud/` as an independently buildable project inside the TIGER-AI monorepo.
- [x] Added its own Python package metadata, source package, tests, Dockerfile, environment example and README.
- [x] Added initial FastAPI liveness and versioned API endpoints.
- [x] Added typed service/deployment domain contracts.
- [x] Documented API-only integration boundary between TIGER AI and TIGER CLOUD.
- [ ] Runtime tests and Docker build have not yet been executed in CI; do not call scaffold validated until CI evidence exists.
- [ ] Persistent registry, authentication, PostgreSQL, deployment state machine, resource monitoring and model-serving orchestration remain unimplemented.
- [ ] No cloud resource was provisioned and no model was deployed.


## TIGER CLOUD C1 implementation increment — 2026-12-10
- [x] Added dedicated GitHub Actions workflow `.github/workflows/tiger-cloud-ci.yml` for TIGER CLOUD test and Docker build.
- [x] Added in-memory service registry development adapter with duplicate detection and thread lock.
- [x] Added deployment lifecycle state machine with explicit allowed transitions and terminal-state checks.
- [x] Added bearer-token protection to management endpoints; missing server token fails closed with HTTP 503.
- [x] Added API endpoints to register/list services, create deployments and transition deployment state.
- [x] Added tests for auth, fail-closed configuration, service registration, deployment creation, invalid transitions and terminal states.
- [x] Documented the management API and required environment variable.
- [ ] Registry is still in-memory only and resets on restart; PostgreSQL persistence is not implemented.
- [ ] Tenant isolation, rate limiting, audit events, durable job queue, real deployment executor and resource monitoring remain pending.
- [ ] CI run was observed queued for earlier code commit; final commit validation must be checked before treating this increment as passing.
- [ ] No cloud service was deployed and no model inference was run.


### CI evidence update — 2026-12-10
- [x] GitHub Actions run 48481682236 started for TIGER CLOUD CI.
- [x] Dependency installation completed successfully.
- [x] TIGER CLOUD pytest step completed successfully.
- [x] Docker image build completed successfully.
- [x] Full GitHub Actions run `48481682236` completed with conclusion `success` (pytest and Docker image build both passed).
- [ ] PostgreSQL persistence, tenant isolation and audit events are the next implementation increment; the current registry remains memory-only.


## 2026-12-10 — TIGER CLOUD C2 durable repository

- Added a runtime-checkable repository contract and SQLAlchemy implementation for SQLite/PostgreSQL.
- Added the initial Alembic migration for service and deployment records, including service-reference integrity.
- Added SQLite restart-persistence and API integration tests, plus an opt-in PostgreSQL integration test.
- Updated TIGER CLOUD CI to start PostgreSQL, apply migrations, run tests, and build the container.
- Validation status: GitHub Actions has not yet returned a run for the latest C2 commit; no test pass is claimed. No cloud resources were provisioned.


### TIGER CLOUD C2 audit trail — implementation added 2026-12-10
- [x] Added service-registration, deployment-creation and lifecycle-transition audit records to both in-memory and SQL repositories.
- [x] SQL audit records are committed in the same transaction as their corresponding registry mutation.
- [x] Added an authenticated, read-only `GET /api/v1/audit-events` endpoint with bounded result limits.
- [x] Added migration and tests for audit persistence, ordering, and SQL-backed API retrieval.
- [ ] PostgreSQL migration, integration tests and Docker build are currently running in GitHub Actions runs [48483077274](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48483077274) and [48483084235](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48483084235); no pass is claimed yet.
- [ ] Tenant-scoped ownership/visibility and database-level tamper protection remain incomplete. No production database or paid cloud resource was provisioned.

### TIGER CLOUD C2 CI verification — 2026-12-10
- [x] GitHub Actions run [48483194508](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48483194508) completed successfully.
- [x] Duplicate event run [48483203465](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48483203465) also completed successfully.
- [x] Both runs passed PostgreSQL container initialization, Python dependency installation, Alembic PostgreSQL migrations, TIGER CLOUD tests, and independent Docker image build.
- [ ] Tenant-scoped ownership/visibility, production database backup/restore, tamper-resistant audit, deployment executor, and live model runtime remain incomplete. No cloud deployment or live inference is claimed.


## TIGER CLOUD C2 tenant isolation and audit hardening — 2026-12-10
- [x] Created isolated branch `security/tiger-cloud-tenant-isolation` and draft PR [#7](https://github.com/maximoinyasi486-bit/TIGER-AI/pull/7); `main` remains unchanged.
- [x] Replaced caller-selected tenant IDs with server-owned bearer-token-to-tenant mapping (`TIGER_CLOUD_TENANT_TOKENS`); missing/invalid configuration fails closed.
- [x] Scoped in-memory and SQL service lists, deployment creation/lookup/transitions, and audit-event reads by authenticated tenant.
- [x] Added Alembic migration for tenant ownership columns and indexes.
- [x] Added PostgreSQL trigger to reject audit-event UPDATE/DELETE, plus integration tests for the append-only guard.
- [x] Added regression tests for tenant spoofing, cross-tenant resource access, cross-tenant deployment, and audit visibility.
- [ ] Latest CI run [48484678530](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48484678530) is in progress; validation is not yet claimed.
- [ ] PostgreSQL row-level security, restricted DB-role ownership/permissions, backup/restore drills, rate limits and quotas remain unimplemented. No cloud deployment or live inference is claimed.


### Tenant isolation and append-only audit CI verification — 2026-12-10
- [x] Pull-request validation [run 48484829951](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48484829951) completed successfully.
- [x] Push validation [run 48484826851](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48484826851) completed successfully.
- [x] Both runs passed PostgreSQL service startup, dependency installation, Alembic migrations (including append-only audit trigger), all TIGER CLOUD tests (including PostgreSQL mutation-rejection tests), and Docker image build.
- [ ] Production database roles/row-level security and automated backup/restore drill remain outstanding; no production deployment or live model inference is claimed.


### TIGER CLOUD PostgreSQL row-level security verification — 2026-12-10
- [x] Added forced row-level security policies for services, deployments and audit events; SQL transactions set a tenant-local PostgreSQL context while retaining explicit tenant filters.
- [x] Added PostgreSQL integration coverage using a non-owner, NOBYPASSRLS test role to prove tenant A cannot query tenant B rows.
- [x] First CI attempt exposed an SQLite portability regression (PostgreSQL-only set_config was called on SQLite); fixed by applying the tenant session setting only on PostgreSQL.
- [x] Final PR run [48485266637](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48485266637) and push run [48485260067](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48485260067) both passed: **23 tests, 1 warning**, PostgreSQL migrations, RLS/append-only integration tests and Docker image build.
- [ ] Production role provisioning, backup/restore drill and live deployment/inference are not yet complete.


### TIGER CLOUD C2 security, roles, backup and restore — verified 2026-12-10
- [x] Added fail-closed per-tenant bearer-token authentication; tenant identity comes from server-side token mapping.
- [x] Added tenant-scoped service/deployment/audit operations, forced PostgreSQL RLS, and an append-only audit trigger.
- [x] Added a NOLOGIN table-owner role and a non-owner runtime role with only required SELECT/INSERT/UPDATE grants; runtime role has neither superuser nor BYPASSRLS.
- [x] Added a separate backup role (non-superuser, CREATEDB, BYPASSRLS) so backups include every tenant's rows and restore verification can create a disposable database.
- [x] Added custom-format PostgreSQL backup, archive validation, retention cleanup, disposable restore verification, schema-revision/table checks and secure temporary-file permissions.
- [x] CI now provisions both roles, verifies tenant isolation and audit restrictions, performs a real PostgreSQL backup/restore, and builds the independent Docker image.
- [x] Final push run [48486772582](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48486772582) and PR run [48486780390](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48486780390) passed **24 tests, 1 warning**, migrations, role provisioning, backup/restore verification and Docker build.
- [x] Broader tenant-scoped workspace/task/event/checkpoint/approval/model schema and object-storage adapters are now implemented and CI-verified. Task/model HTTP upload wiring, live S3 configuration, production deployment and live inference remain unverified.


### TIGER CLOUD C2 persistence and object-storage phase complete — 2026-12-10
- [x] Added tenant-scoped external user, workspace, task, task-event, checkpoint, approval and model-registry records, with migrations, RLS and least-privilege grants.
- [x] Added composite tenant foreign keys so a task cannot reference another tenant's workspace.
- [x] Task events and checkpoints are append-only at PostgreSQL trigger level.
- [x] Added an object-store protocol, private local filesystem adapter, S3-compatible adapter, environment factory and optional boto3 extra.
- [x] Added object-store tests for round-trip, metadata collision prevention, traversal rejection, private permissions, delete behavior and S3 client contract.
- [x] Final PR run [48488589574](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48488589574) and push run [48488581883](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48488581883) both passed **36 tests, 1 warning**, PostgreSQL migrations, role provisioning, backup/restore and Docker build.
- [ ] Object storage is not yet connected to task/model HTTP upload workflows; no live S3 bucket or model inference deployment is claimed.


## TIGER CLOUD C3 model engine implementation — 2026-12-10
- [x] Added provider-neutral `ModelRuntime` protocol and strict `ModelManifest` / `GenerationRequest` / `GenerationResult` contracts.
- [x] Added Ollama HTTP adapter with bounded timeouts, normalized usage metadata, streaming, upstream cancellation when the stream closes, redirect blocking and sanitized errors.
- [x] Added authenticated `POST /api/v1/models/generate` and `POST /api/v1/models/stream` SSE endpoints. They return 503 until a private `TIGER_CLOUD_OLLAMA_URL` is explicitly configured.
- [x] Added deterministic model selection using measured RAM/VRAM budgets, 15% default reserve and requested capability.
- [x] Added mock-transport, manifest validation, API auth, SSE and resource-selection tests.
- [ ] CI run [48497405653](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48497405653) is validating the C3 increment against PostgreSQL migrations, tests, backup/restore and Docker build; no pass is claimed yet.
- [ ] No model weights downloaded, no live Ollama runtime configured, no model inference executed, and no cloud host provisioned. Model download/cache, disk quotas and live coding evaluation remain outstanding.


### C3 first implementation CI result — 2026-12-10
- [x] Push validation [run 48497399149](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48497399149) completed with conclusion **success**.
- [x] PostgreSQL migrations and least-privilege role provisioning passed.
- [x] TIGER CLOUD test step passed, including the newly added model runtime, authenticated inference API, SSE and resource-selection regression tests.
- [x] PostgreSQL backup/restore verification and independent Docker image build passed.
- [ ] This proves the mocked/runtime-contract implementation and container build only. A live Ollama host, downloaded model artifact and real inference remain unverified.


### C3 model artifact cache — 2026-12-10
- [x] Added tenant-namespaced local model cache with streamed artifact installation, manifest SHA-256 verification, total cache quota, atomic install, private file permissions and explicit deletion.
- [x] Added authenticated tenant-scoped PUT/DELETE model artifact endpoints; cache endpoints remain disabled unless a private persistent cache directory is configured.
- [x] Added API/cache tests for authorization, tenant separation, checksum mismatch, quota, path traversal, deletion and file permissions.
- [x] Full CI run [48497830609](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48497830609) passed tests, PostgreSQL migrations, role provisioning, backup/restore and Docker build for the model artifact endpoint implementation.
- [ ] A follow-up cache-directory permission hardening change is awaiting CI validation (latest attempts were cancelled during job initialization).
- [ ] No external model downloader or live model artifact has been configured. The cache accepts a trusted byte stream and does not fetch arbitrary URLs.


### C3 artifact-cache hardening CI result — 2026-12-10
- [x] Follow-up push validation [run 48498063120](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48498063120) completed **success** after cache directory permission hardening.
- [x] PostgreSQL migrations, runtime role provisioning, all TIGER CLOUD tests, backup/restore verification and Docker build passed.
- [ ] C3 live-model exit gate remains open: no controlled inference host or real model artifact has been provisioned, and no live coding smoke test has been run.


## TIGER CLOUD C3 model registry and isolation — 2026-12-10

- [x] Implemented strict allowlisted HTTPS model download, redirect checks, bounded streaming, SHA-256 verification and tenant-scoped cache integration.
- [x] Added authenticated runtime readiness/capability probes and redacted upstream failures.
- [x] Added tenant-scoped model registry API and durable SQL persistence; public model IDs are unique within each tenant.
- [x] Generate/stream endpoints reject models not owned by the authenticated tenant, reject undeclared capabilities, map public IDs to private runtime names, and fail closed if the model is not actually loaded.
- [x] Probe output hides runtime models not registered to the requesting tenant.
- [x] Added private model-runtime Compose template with no published Ollama port, mandatory immutable image digest, explicit CPU/RAM bounds, non-root API and persistent model artifact volume.
- [x] CI run [48501203413](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48501203413) passed: **77 tests**, PostgreSQL migrations, least-privilege runtime role, backup/restore and Docker image build.
- [ ] No production model host is provisioned; no live model download/activation or real inference is claimed.
- [ ] Next: controlled model host, license-verified quantized coding model, measured RAM/VRAM/disk/cold-start/tokens-per-second, then coding evaluations and C4 integration.
- [ ] `main` remains unchanged and PR #7 remains Draft.


### Tenant artifact quota isolation — 2026-12-10
- [x] Added a global cache quota and an independent per-tenant artifact quota, both checked during streamed installation.
- [x] Added tests proving quota exhaustion for tenant A does not prevent tenant B from using its own allowance.
- [x] CI run [48501677540](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48501677540) passed **79 tests**, PostgreSQL migrations, least-privilege role provisioning, backup/restore and Docker build.
- [ ] Production host and live model inference remain unverified.


### Verified tenant model activation — 2026-12-10
- [x] Implemented GGUF activation from the authenticated tenant's checksum-reverified cache artifact into the private Ollama server.
- [x] Ollama receives the artifact volume read-only; runtime names are tenant-specific and generated by the service.
- [x] Models remain unavailable to inference until activation succeeds and the registry is marked ready.
- [x] CI run [48503205253](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48503205253) passed **88 tests**, migrations, least-privilege role provisioning, backup/restore and Docker build.
- [ ] Actual host provisioning, live model download/activation and inference evaluation remain outstanding.


### Measured model hardware gate — 2026-12-10
- [x] Activation checks model RAM/VRAM estimates against measured host resource budgets before loading.
- [x] Compose requires the model host RAM budget and exposes the VRAM budget setting.
- [x] CI run [48503681608](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48503681608) passed **90 tests**, migrations, role provisioning, backup/restore and Docker build.
- [ ] No suitable model host is currently provisioned: the connected Render workspace has only the legacy free API service and no Postgres instance; Railway has no connected projects.


### OpenAI-compatible TIGER AI bridge — 2026-12-10
- [x] Implemented tenant-authenticated OpenAI-compatible model discovery and chat completions with streaming support.
- [x] Only verified, activated tenant-owned models are exposed to TIGER AI's model router.
- [x] Documented configuration for the existing TIGER AI OpenAICompatibleProvider and planning engine.
- [x] CI run [48504349925](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48504349925) passed **96 tests**, PostgreSQL migrations, least-privilege role provisioning, backup/restore and Docker build.
- [ ] Real model hosting and end-to-end inference/planning evaluation remain open.


- [x] Final CI rerun [48504665132](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48504665132) passed **96 tests**, PostgreSQL migrations, least-privilege role, backup/restore and Docker build.


## C3 live-host blocker audit — 2026-12-10
- [x] Confirmed connected Render workspace has one service only: `tiger-ai-api-free`, plan `free`; no model runtime or PostgreSQL resource is present.
- [x] Confirmed connected Railway account has zero projects.
- [x] Latest CI run [48510296613](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48510296613) passed on `e34c407e6b1ee99fd25baa13a3111c9484ec29cf`.
- [ ] C3 is not complete: real host, live model artifact, activation, inference smoke test and measured performance are still missing.
- [ ] Keep C3 active; do not proceed to C4/C5 or claim live model readiness until a controlled host is connected. No paid resources or inference APIs are authorized.

### Isolated model-runtime Compose CI validation — 2026-12-10
- [x] Added a CI validation step for `tiger-cloud/compose.isolated-model-runtime.yaml` using explicit CI-only environment values.
- [x] Push run [48512736281](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48512736281) completed **success**.
- [x] Pull-request run [48512745937](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48512745937) completed **success**.
- [x] Both runs passed TIGER CLOUD tests, PostgreSQL migrations, least-privilege role provisioning, backup/restore, Docker build and isolated model-runtime Compose validation.
- [ ] This validates configuration syntax and CI contracts only. It does not provision Ollama, download a model, measure a real host, or prove live inference.
- [ ] C3 remains blocked on a controlled model host with measured RAM/VRAM and persistent storage; no paid host or inference API has been authorized.

### Compose security policy enforcement — 2026-12-10
- [x] Added fail-closed policy validation for the rendered isolated model-runtime Compose configuration.
- [x] Added regression tests covering immutable image digest, no public Ollama port, loopback-only API binding, read-only model artifact mount, persistent runtime volume, resource limits, and no-new-privileges.
- [x] CI run [48513219531](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48513219531) completed **success** on commit `efc0129e3600cf80a74e52ab507c71691d0077b8`.
- [x] PostgreSQL migrations, least-privilege role, TIGER CLOUD pytest suite, backup/restore, Docker image build, and rendered Compose security policy all passed.
- [ ] No model host has been provisioned; no live model download, activation, or inference has been verified. C3 remains open pending measured host resources and persistent model storage.

### Model-host hardware preflight — 2026-12-10
- [x] Added a read-only preflight command that measures available RAM, cgroup memory ceiling, CPU count, free capacity on the model-storage filesystem, and visible NVIDIA GPU memory.
- [x] Added fail-closed gates against declared RAM/disk requirements and optional GPU requirement; it does not install software or modify the host.
- [x] Added regression tests for memory ceilings, insufficient storage, unknown measurements, and optional GPU checks.
- [ ] CI for this addition is running: [48521583659](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48521583659).
- [ ] A real model host is still not connected; no download, activation, or live inference has been run.


## TIGER CLOUD C1–C14 skipped-stage recovery — 2026-12-10

The C1–C14 register has been added to `DEVELOPMENT_ROADMAP.md`. Stages are not marked 100% merely because foundations exist.

### Verified software increments on `security/tiger-cloud-tenant-isolation`
- [x] C1: tenant-authenticated service/deployment registry, lifecycle state validation, audit events, model-host enrollment/heartbeat, durable host registry and resource reporting are implemented with PostgreSQL/RLS tests.
- [x] C2: PostgreSQL tenant data, least-privilege roles, backup/restore CI, local/S3 object adapters, tenant object upload/download/delete/list APIs, quotas and persistent Compose volumes are implemented.
- [x] C2: tenant storage usage reconciliation and dashboard action are implemented; per-tenant and per-object PostgreSQL advisory locks serialize storage mutations. PostgreSQL concurrency tests cover quota reservations and lock serialization. Crash injection and automatic scheduled reconciliation remain acceptance items.
- [x] C3: model runtime, strict manifests, allowlisted download/checksum, tenant registry, GGUF activation, resource gates, private runtime Compose and OpenAI-compatible bridge have CI contract coverage.
- [x] C4: TIGER AI OpenAI-compatible adapter contract is implemented and tested; live planner/inference execution remains blocked on C3 live model hosting.
- [x] C6/C7/C8: independent Docker build, self-hosted Compose, dashboard data views, tenant RLS, audit controls and Compose security policy have automated checks; live deployment, full dashboard controls and independent security review remain open.
- [x] C9: remote host enrollment, one-time host credentials, authenticated heartbeat, hardware telemetry, capacity placement, durable reservations and expiring leases are implemented in code and CI tests.
- [x] C10: deployment metadata and lifecycle APIs exist; an isolated build/launch/rollback worker has not been completed.
- [x] C11: PostgreSQL/object-storage persistence, quota, inventory and reconciliation foundations are implemented; no live external object-store bucket or production database is configured.
- [x] C12: tenant model registry/downloader/activation and model-server bridge are implemented; no real model host is connected and no live model inference is claimed.
- [ ] C5: isolated Codex sandbox with enforceable resource/network limits and repository edit/test/PR workflow remains incomplete.
- [ ] C13: Render-to-TIGER-CLOUD migration, data rehearsal, traffic switch and rollback remain not started.
- [ ] C14: centralized metrics/alerts/traces, independent security review and disaster-recovery drills remain incomplete.

### CI evidence and current correction
- [x] Full CI run [48550318187](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48550318187) passed: PostgreSQL migrations, least-privilege role, TIGER CLOUD tests, backup/restore, Docker build and both Compose validations.
- [x] Storage inventory/reconciliation work passed run [48550943300](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48550943300).
- [x] Run [48551637329](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48551637329) exposed a real configuration regression: the isolated Compose API omitted `TIGER_CLOUD_REQUIRE_PERSISTENT_MODEL_STORAGE=true`. The environment flag was added in commit `3994518efe7fe9f307e682d4c46baf6553b7343c`; rerun [48552032512](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48552032512) completed successfully, validating migrations, role provisioning, tests, backup/restore, Docker build and both Compose configurations.
- [ ] Live host, GPU/VRAM, real model inference, external persistent storage, deployment worker, Codex sandbox, Render migration and production operations remain unverified.

### Next work order
1. Close C11 storage reliability with successful CI for persistent-volume policy, crash-injection/reconciliation tests and scheduled reconciliation.
2. Continue C9 live-node protocol and host-loss recovery tests without provisioning paid compute.
3. Build C10 durable isolated deployment queue/worker and rollback contracts.
4. Build C5 sandbox only with a verified isolation boundary; never expose a public Docker socket.
5. Complete C14 operational observability and recovery runbooks.
6. Resume C3/C4 live model work only when a genuinely available controlled host is connected; do not invent GPU capacity or use paid services without approval.
7. C13 migration remains last: preserve Render as fallback until explicit cutover approval and tested rollback.



## Master capability inventory — 2026-12-10
- [x] Added [TIGER_MASTER_CAPABILITY_REGISTER.md](TIGER_MASTER_CAPABILITY_REGISTER.md), a cross-project register for TIGER AI and TIGER CLOUD.
- [x] Inventory covers research/source verification, interactive browser, documents/OCR/export, Codex GitHub/repository/sandbox/PR workflow, multi-agent/evaluation, cloud control plane/tenant security, GPU/model serving, deployment worker/build/rollback, storage/backup/recovery, monitoring/security/DR, migration and production acceptance.
- [x] Each capability has a stable ID, explicit current status and concrete acceptance evidence; CI-only foundations are distinguished from live verification.
- [x] Linked the register from README and DEVELOPMENT_ROADMAP and recorded it in AUTONOMOUS_CHECKPOINT.json.
- [ ] The register is an inventory, not proof that all features are implemented. Open work remains C5, C10, C11 crash recovery, C3/C4 live model host, C14 operations and C13 migration.
- [x] Deployment queue/dashboard latest CI run [48553381222](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48553381222) passed on commit `4bbc4fce5929ad8a71bc427b158b810b24ec3571`.
