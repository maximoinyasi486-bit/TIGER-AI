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
- [ ] Mobile-first dashboard shell.
- [x] Task create/list/detail APIs.
- [x] Persistent task state and event history (SQLite single-process foundation).
- [x] Task lifecycle updated_at, cursor-paginated event history, durable checkpoint storage, and failed-task resume contract (worker consumption pending).
- [ ] Cancellation endpoint and bounded lifecycle contracts (implemented); runtime retries, enforcement, and resumability remain.
- [x] Authentication and user/workspace isolation (development foundation; production hardening remains).

**Exit criteria:** a user can create, monitor, cancel, and retrieve a task safely.

## Phase 2 — Agent brain and model routing
- [ ] Provider interface and capability registry.
- [ ] Model router supporting configurable local/self-hosted and free-tier endpoints.
- [ ] Planner that emits structured plans and acceptance criteria.
- [ ] Memory scoped by user/project with deletion and retention controls.
- [ ] Graceful behavior when no model provider is configured.

**Exit criteria:** a task can be planned through a configured model adapter, with provider failures handled honestly.

## Phase 3 — Manus-like execution
- [ ] Research and source-verification agent.
- [ ] Browser agent with isolated sessions and domain allowlists.
- [ ] File/document processing tools.
- [ ] Typed tool gateway and approval policy.
- [ ] Progress streaming, checkpoints, and evidence report.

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
