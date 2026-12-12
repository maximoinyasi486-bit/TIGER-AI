# Complete Gap Register

**Snapshot:** 2026-12-12 · **Branch:** `feature/backend-ollama-deployment`

`DONE_VERIFIED` means implementation with recorded passing tests/evidence; `INCOMPLETE` means partial or missing acceptance criteria; `MISSING` means no functional implementation found; `BLOCKED` means external service, permission, infrastructure, or hardware is absent. Historical results in project records are not reruns in this session.

The pre-existing planner modification was preserved and repaired with scoped changes after regression tests exposed five failures. Untracked backups/scripts remain untouched. The system Python lacks `pytest`; the repository `.venv` supplied a usable runner.

## Phase 0 — Foundation

| Requirement | Status | Evidence / gap | Tests and acceptance |
|---|---|---|---|
| Structure, architecture, branch/safety rules | DONE_VERIFIED | Project controls exist; current feature branch is correct. | Preserve rules; review branch/diff before PR. |
| Environment/config validation | INCOMPLETE | `.env.example`, deployment docs/startup checks; production config/security matrix absent. | Test missing, malformed, weak and valid settings; fail closed and redact. |
| Startup/shutdown | DONE_VERIFIED | FastAPI lifecycle and worker startup tests recorded. | Rerun worker startup and failure cleanup cases. |
| Health and API error handling | INCOMPLETE | `/health` and tests; consistent error/redaction coverage incomplete. | Cover validation/auth/dependency/unexpected failures with no secret leakage. |
| DB init, migrations, dependency management | INCOMPLETE | SQLite/Postgres, backup/restore code/tests; migration lifecycle/version support needs verification. | Fresh/upgrade/recovery on both engines; document versions. |
| Auth/session foundation | DONE_VERIFIED | PBKDF2, signed tokens, revocation and owner-scope tests recorded. | Rerun auth tests; production hardening remains Phase 5. |
| Logging/diagnostics | INCOMPLETE | Failure records/diagnostics exist; structured audit and redaction review incomplete. | Test tenant-scoped audit and credential redaction on failures. |
| Foundation CI | INCOMPLETE | Backend CI targets Python 3.11/PostgreSQL. Hosted Backend CI run [48895084117](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48895084117) succeeded on committed HEAD `e9eeac0`; current uncommitted worktree changes are not covered. | Run exact suite and hosted CI on reviewed commit. |

## Phase 1 — Workspace

| Requirement | Status | Evidence / gap | Tests and acceptance |
|---|---|---|---|
| Chat/conversation history | INCOMPLETE | APIs/dashboard/tests exist; archive and live model response not evidenced. | Test lifecycle/ownership, implement archive if required, verify inference. |
| Projects/workspaces/isolation | INCOMPLETE | Tenant isolation exists; dedicated project entities/task grouping explicitly absent. | Add project CRUD/task association and cross-project denial tests. |
| Files/documents/safe operations | INCOMPLETE | Workspace tools, bounded extraction, artifact APIs/tests; transforms/export incomplete. | Test traversal, limits, formats, integrity and unauthorized access. |
| Task persistence/status/events/checkpoints/recovery | DONE_VERIFIED | APIs/store/worker tests and local E2E evidence recorded. | Rerun task, worker, supervisor and recovery suites. |
| Dashboard/backend integration | INCOMPLETE | Dashboard API wiring/static checks; no browser runner/device/accessibility evidence. | Add repeatable browser/mobile/accessibility checks. |

## Phase 2 — AI engine

| Requirement | Status | Evidence / gap | Tests and acceptance |
|---|---|---|---|
| Provider adapters, Qwen/llama.cpp and routing | INCOMPLETE | Configurable OpenAI-compatible/Ollama route; no separate llama.cpp adapter or live Qwen evidence. | Exercise configured local endpoints and capability routing. |
| Discovery, health and provider failures | INCOMPLETE | Redacted model-list probe; not inference, quality or quota evidence. | Live completion and timeout/error tests against configured endpoint. |
| Context/token budget and JSON parsing | INCOMPLETE | Execution budget/plan validation exist; token accounting/quality unestablished. Dirty planner change untested. | Test malformed/truncated/fenced/wrong-tool/oversized output; safe explicit errors. |
| Planning, tool choice, separation and worker | INCOMPLETE | Planner/router/gateway/persisted worker and local HTTP integration recorded; live Qwen-to-worker unverified. Device reports 523 MiB available RAM, so model execution is not safe to assume. | On suitable configured compute, run local model E2E: correct tool, execution, persistence and owner isolation. |
| Retry/timeout/recovery | DONE_VERIFIED | Budget, classified retry, leases/checkpoint tests recorded. | Rerun failure paths; production supervision remains open. |

## Phase 3 — Manus execution

| Requirement | Status | Evidence / gap | Tests and acceptance |
|---|---|---|---|
| Decomposition/multi-step execution | INCOMPLETE | Dependency-aware planner/executor; real model task acceptance absent. | E2E ordering, budget enforcement and verified outputs. |
| Research/citations/source verification | INCOMPLETE | Search/fetch, dossiers, citation IDs and approval reports; live semantic checks absent. | Live bounded research; verify claims against sources and reject unsupported claims. |
| Browser navigation/automation | INCOMPLETE | Read-only browser, exact-host proxy/history; no JS/click/form/download automation. | Isolated sessions and adversarial domain/download tests. |
| File/document/artifact operations | INCOMPLETE | Bounded PDF/DOCX/XLSX extraction and artifact delivery; OCR/conversion/export absent. | Add transforms with path/size/archive/permission tests. |
| Gateway/approvals | INCOMPLETE | Typed allowlist, redacted durable approval, one-time argument binding; deployment/review pending. | Replay/permission tests and live worker approval round-trip. |
| Progress/recovery/deliverables | INCOMPLETE | Events/SSE/checkpoints/local artifact E2E; deployed worker/live task absent. | Verify restart recovery and approved artifact delivery in deployment. |
| Deployed egress/live research | BLOCKED | Needs trusted cert, private proxy/firewall policy and external source; none verified. | Provision, enforce proxy-only egress, independently review, fetch live source. |

## Phase 4 — Codex engineering

| Requirement | Status | Evidence / gap | Tests and acceptance |
|---|---|---|---|
| GitHub least-privilege auth and repository access | MISSING | No repository-operation path established; connector metadata is not repo execution. | Scoped auth, repo/tree/read APIs, secret protection and tenant tests. |
| Repo/instruction discovery, search and code understanding | MISSING | No repo agent/tool identified. | Isolated read-only checkout; instruction/search/path tests. |
| Issue analysis, edits and isolated branches | MISSING | No connected edit/branch flow. | Isolated worktree patching; prove main/user data untouched. |
| Sandboxed commands/tests/debugging | MISSING | No disposable resource-limited command sandbox. | Implement sandbox first; test time/resource/FS/network limits and denial. |
| Diff/commit/PR/review/CI | MISSING | No PR lifecycle implementation. | Test reviewable patch and authorized publish against test repository; never merge. |
| Codex E2E acceptance | MISSING | No actual repository modification/test evidence. | Scoped issue on non-main branch, run checks, prepare PR. |

## Phase 5 — Security and reliability

| Requirement | Status | Evidence / gap | Tests and acceptance |
|---|---|---|---|
| Auth/access controls | INCOMPLETE | Owner checks tested; production hardening/review absent. | Abuse/recovery/session policy and adversarial tenant tests. |
| Secrets/validation/audit | INCOMPLETE | Some redaction/rejection exists; end-to-end review incomplete. | Test API/log/task/output/storage for secret leakage. |
| Command/path safety | INCOMPLETE | File path controls; shell is not sandboxed. | Keep commands unavailable until isolation/policy tests pass. |
| Idempotency/retries/timeouts/recovery | INCOMPLETE | Budgets/retries/checkpoints exist; request idempotency/operational crash recovery incomplete. | Duplicate request/crash tests; prevent duplicate side effects. |
| Resource/concurrency/security regression | INCOMPLETE | Task/proxy limits exist; global limits and dependency scan absent. | Stress tests, security scans and service-wide caps. |
| Backup/restore | INCOMPLETE | Scripts/tests exist; operational restore drill/evidence absent. | Isolated restore drill, checksums, RPO/RTO and recovery procedure. |

## Phase 6 — TIGER Cloud

| Requirement | Status | Evidence / gap | Tests and acceptance |
|---|---|---|---|
| Cloud API/dashboard/database | INCOMPLETE | API/dashboard and SQLite/Postgres; no live service evidence. | Deploy and smoke-test with production-like DB and separate accounts. |
| Object storage/background workers | INCOMPLETE | Storage adapters/in-process worker; durable multi-process queue absent. | Verify deployed store/queue, restart and duplicate delivery. |
| Isolation/routing/secrets | INCOMPLETE | Local tenant tests/config templates; live controls unverified. | Deployment review, isolation and rotation evidence. |
| Monitoring/health/diagnostics | INCOMPLETE | Health/failure/provider diagnostics; deployed alerts absent. | Deploy metrics/logging/alerts and verify redaction. |
| Backup/restore/offline/sync | INCOMPLETE | Backup tools exist; restore drill and offline sync protocol absent. | Restore drill; implement conflict-safe sync or narrow product promise. |
| Deployment verification | BLOCKED | Latest Deployment Stack CI run [48895084325](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48895084325) succeeded on committed HEAD `e9eeac0`; local Docker is unavailable and no live environment evidence exists. | Run image CI, provision authorized target, smoke-test and retain results. |

## Phase 7 — Advanced

| Requirement | Status | Evidence / gap | Tests and acceptance |
|---|---|---|---|
| Scheduled/recurring automation and notifications | MISSING | No scheduler/notification service identified. | Durable schedule tests for timezone, cancellation, retry and permission. |
| Long workflows/project memory | INCOMPLETE | Task checkpoints and user memory exist; project entities/deployed workflows absent. | Project workflow persistence and restart/resume tests. |
| Multi-agent coordination | MISSING | No delegation implementation; roadmap leaves it open. | Role-scoped delegation with shared budgets/isolation/failure tests. |
| Spreadsheet/data analysis/charts | MISSING | XLSX extraction exists; analysis/generation absent. | Bounded typed tools, safe formulas and permission/resource tests. |
| Connectors/plugins | INCOMPLETE | Connector API/UI/store; real OAuth/capabilities for promised providers unestablished. | Per-provider encrypted credentials, real health, revoke, scope and tenant tests. |
| Media/resource monitoring/project management | MISSING | No verified media, usage accounting, project grouping or collaboration. | Implement with quotas, persistence, authorization and UI/API tests. |
| Integrated UX | INCOMPLETE | Responsive dashboard/API wiring; no frontend runner/device/accessibility evidence. | Browser E2E and keyboard/assistive technology/mobile checks. |

## Repository and test evidence

- Branch `feature/backend-ollama-deployment`; modified planner and untracked backups/scripts preserved.
- Backend tests cover API, auth, planning, providers, worker, browser, research, artifacts, storage, cloud, backups, approvals and proxy.
- CI installs `backend/requirements-dev.txt`, uses Python 3.11/PostgreSQL. System-Python attempt failed before collection, then the repository `.venv` full suite passed 305 tests with 1 skipped and 9 warnings. The PostgreSQL integration skip is because `TIGER_TEST_POSTGRES_URL` is unset.
- No `package.json` or frontend/browser runner found. Read-only GitHub Actions inspection found Backend CI run 48895084117 and Deployment Stack CI run 48895084325 successful for committed HEAD `e9eeac0` (2026-12-11). Neither run includes the current uncommitted worktree changes. Local port 11434 responds but `/api/tags` returns HTTP 404; no Qwen/Ollama service was verified. No provider endpoint settings are present in the process environment; available memory was 523 MiB at inspection.

## TIGER CLOUD control-panel requirement detail — 2026-12-12

`DONE_VERIFIED` below refers only to the bounded implementation named in the evidence column. It does not imply full cloud-module acceptance or live deployment.

| Cloud requirement | Status | Source-code and local-test evidence | Missing acceptance / blocker |
|---|---|---|---|
| Authenticated cloud control-plane contract and tenant-scoped worker/model registry | DONE_VERIFIED | `backend/app/cloud.py`; `test_cloud_control_plane.py` verifies auth, tenant isolation, worker heartbeat, job claim and deployment status. | Production multi-process database and deployment verification remain open. |
| Overview and infrastructure host observations | INCOMPLETE | `/cloud/overview` and `/cloud/infrastructure` report process uptime, CPU count/load average, Linux memory, disk scope, cumulative host network bytes and authenticated registered workers. New tests verify auth, tenant isolation and honest unavailable fields. | CPU/GPU utilization, per-tenant metrics, service uptime history, recent infra events, remote nodes/runtime and actual deployment state are unavailable. |
| Services inventory and lifecycle | INCOMPLETE | `/cloud/services` lists known service statuses from the existing control plane and returns explicit unsupported operations. | Start/stop/restart, logs, dependencies and remote config require a real service supervisor/provider. |
| AI model diagnostics and deployments | INCOMPLETE | `/cloud/models/status` probes the configured OpenAI-compatible provider and lists models only when reachable; existing deployment registry requires an online workspace worker and matching runtime. | Install/download/activate/configure, verified inference request diagnostics and worker-side model health are not implemented. No live provider/worker is configured. |
| Compute and infrastructure inventory | INCOMPLETE | Worker heartbeat inventory and host resource observations are available and tenant-scoped. | Node lifecycle, CPU/RAM/GPU utilization reports, container inventory, resource controls and remote provider adapter are absent. |
| Database management | INCOMPLETE | `/cloud/database/status` checks configured PostgreSQL reachability without returning URLs/credentials; SQLite/PostgreSQL runtime choice is reported. | Metrics, migration status, access management and operational backup/restore UI/drill are incomplete. |
| Storage management | INCOMPLETE | `/cloud/storage/status`; S3-compatible artifact store has separate adapter tests and workspace-prefixed keys. | Usage/quota, retention and backup/restore controls; verified live object-store connection remain absent. |
| Deployments | INCOMPLETE | Workspace-scoped deployment intent is persisted; worker claims queued jobs and reports running/failed status. | Build/deployment provider, logs/history, rollback safeguards, async job audit, environment mutation and live health verification are absent. |
| Workers and queues | INCOMPLETE | GPU registration/heartbeat/job claim is tested; application worker and task queue foundations exist separately. | Durable shared queue, retry/dead-letter operations, worker lifecycle controls, scheduling and deployed recovery are missing. |
| Networking | INCOMPLETE | `/cloud/networking` reports proxy configuration presence, allowlist count and host network counters without revealing proxy URL. | Domain/TLS inventory and external proxy-only egress/firewall verification remain blocked on infrastructure. |
| Monitoring and alerts | INCOMPLETE | `/cloud/monitoring` stores one tenant-scoped host snapshot per minute on request, retains 30 days and returns the latest 24 with config/worker alerts and tenant-scoped audit events. | Sampling is request-driven, not continuous; stronger provider health observations, thresholds, alert delivery and deployed monitoring are not configured. |
| Security and audit | INCOMPLETE | All added cloud views require active authenticated sessions; worker tokens are one-time and stored hashed; registration/deployment transitions write workspace-scoped audit events in the control DB and `/cloud/security` exposes them without tokens, endpoints or raw errors. | Role management, audit coverage for all cloud mutations, secret manager integration, independent review and live tenant security testing remain open. |
| Usage and limits | INCOMPLETE | `/cloud/usage` reports host-wide counters plus the authenticated workspace’s monthly task-creation usage/cap. Cost data remains unavailable and paid provisioning is unsupported. | Monthly task-creation quota is implemented and atomically enforced when `TIGER_TASKS_PER_WORKSPACE_MONTH` is set. CPU/RAM/GPU/storage/bandwidth/inference quotas, quota alerts and provider cost data are not implemented. |
| Settings | INCOMPLETE | `/cloud/settings` returns configuration presence booleans only and never returns secret values. | Safe validated settings mutation UI, secret-store integration and retention/backup policy controls are absent. |
| Mobile cloud dashboard | INCOMPLETE | Responsive existing dashboard now has all 14 requested cloud navigation sections. Each section calls an authenticated API and renders responses with `textContent`; static/dashboard tests verify mapping. | Browser/device/accessibility E2E is unavailable; lifecycle controls are absent where the backend has no safe real provider operation. |
| Live cloud deployment, persistent service and external provider verification | BLOCKED | No live deployment evidence was available in this session. | Requires an authorized cloud environment, configured secrets/resources and external smoke test. No deployment or paid provisioning was attempted. |

Focused cloud API/dashboard/blueprint regression: **18 passed, 9 warnings**. Final full backend regression: **311 passed, 1 skipped, 9 warnings**; PostgreSQL integration skipped because `TIGER_TEST_POSTGRES_URL` is unset. This is local API/static integration evidence, not live infrastructure evidence.

**Next incomplete cloud gate:** Gate 3 remains partial; extend request-driven metric history with stronger real health/event observations and continuous collection where infrastructure supports it. Gate 2 contract and bounded deployment recovery acceptance is locally met. Actual lifecycle adapters, multi-process queue validation and live infrastructure verification remain incomplete.

## TIGER CLOUD Gate 2 update — 2026-12-12

| Requirement | Status | Evidence / gap | Tests and acceptance |
|---|---|---|---|
| Typed provider/service contracts | DONE_VERIFIED (local model runtime only) | `backend/app/cloud_contracts.py` defines typed job/operation/observation contracts and `ModelRuntimeAdapter`; the registered worker uses `OllamaRuntimeAdapter` for bounded model installation and real inference verification. Generic service/infrastructure lifecycle adapters remain absent. | Full suite **316 passed, 1 skipped, 9 warnings**; live provider evidence remains absent. |
| Bounded async deployment job recovery | DONE_VERIFIED (local SQLite lifecycle) | Worker deployment queue persists two-hour leases and attempt counts; expired jobs recover with tenant-scoped audit events and fail after three claims. | Focused API tests cover authorized claim, invalid worker token, tenant isolation, recovery and exhaustion. PostgreSQL concurrent claim/recovery behavior is unverified. |
| Cloud service lifecycle adapters | INCOMPLETE | No actual start/stop/restart/log/config service adapter; unsupported operations remain explicit. | Implement real adapter and permission/failure tests before exposing controls. |

Latest focused cloud/dashboard/blueprint tests: **21 passed, 9 warnings**. Latest full backend suite: **314 passed, 1 skipped, 9 warnings in 44.64 seconds**; PostgreSQL integration skipped because `TIGER_TEST_POSTGRES_URL` is unset. Static diff, compile and blueprint JSON checks passed. No live provider, cloud deployment, PostgreSQL or object storage was verified.

**Historical gate note superseded by final local result below. Gate 2 acceptance is met for typed contracts, the concrete Ollama model runtime adapter and bounded worker jobs. Gate 3 has local request-driven metric history; continuous collection and stronger real health/event observations remain open. Service lifecycle controls remain incomplete.

## Latest cloud gate status — 2026-12-12

Gate 2 is locally accepted: typed provider/service/model-runtime contracts are present; the registered Ollama worker uses the concrete runtime adapter to install models and verify inference; deployment jobs have bounded leases, recovery, attempt fencing, authorization and tenant-scoped audit coverage. Focused cloud control-plane/worker/dashboard/blueprint suite: **27 passed, 9 warnings**. Full backend suite: **315 passed, 1 skipped, 9 warnings in 43.85 seconds**. PostgreSQL integration was skipped because `TIGER_TEST_POSTGRES_URL` is unset. This does not establish live provider or PostgreSQL multi-process behavior.

Service lifecycle actions, continuous metric collection, broader audit and monitoring, backups, resource quotas beyond task creation and live cloud verification remain incomplete. **Next incomplete gate: Gate 3 — strengthen real health/event observations; current metric history is request-driven, not continuous.**

## Final same-session cloud verification — 2026-12-12

- The worker uses the typed `ModelRuntimeAdapter` contract through concrete `OllamaRuntimeAdapter`; it installs the requested model and requires a nonempty Ollama inference result before reporting `running`. Worker updates include the claimed attempt. The API rejects stale/expired attempts and accepts only terminal `running` or `failed` reports.
- Focused cloud control-plane, worker-agent, dashboard and blueprint suite: **27 passed, 9 warnings**. Full backend suite: **316 passed, 1 skipped, 9 warnings in 42.28 seconds**. PostgreSQL integration skipped because `TIGER_TEST_POSTGRES_URL` is unset.
- `pip check`, compileall of changed cloud modules/tests, blueprint JSON parsing and `git diff --check` passed. `pip-audit` is unavailable, so no dependency vulnerability scan is claimed.
- This verifies local code and test doubles only. No live Ollama deployment worker, cloud provider, PostgreSQL multi-process recovery or external deployment was verified. Phase 6 remains `in_progress`; service lifecycle controls, persistent metrics, backup/restore, broader quotas and live acceptance remain open.
- **Next incomplete cloud gate:** Gate 3 — strengthen real health/event observations; current metric history is request-driven, not continuous.

## TIGER CLOUD Gate 3 update — request-driven metric history — 2026-12-12

- **INCOMPLETE:** `/cloud/overview` and `/cloud/monitoring` persist workspace-scoped host snapshots, at most one per minute, with 30-day retention; monitoring returns recent history. Sampling is explicitly request-driven and does not represent a continuously running collector.
- Tests distinguish tenant snapshots and preserve unavailable CPU utilization as `null`. Focused cloud control-plane/worker/dashboard/blueprint suite: **28 passed, 9 warnings**; full backend suite: **317 passed, 1 skipped, 9 warnings in 44.50 seconds**. PostgreSQL integration skipped because `TIGER_TEST_POSTGRES_URL` is unset.
- Missing: scheduled collection, service uptime history, threshold evaluation, alert delivery, PostgreSQL concurrent sampling/migration evidence and live monitoring.

**Exact next incomplete gate:** Gate 3 — implement scheduled metric collection and threshold/alert delivery.

## Requested frontend/settings/scheduling checkpoint — 2026-12-12

General settings are partial: authenticated and workspace-scoped durable preference read/write now covers theme, language, timezone and Enter-to-send, with no secret return. Focused tests: **9 passed, 5 warnings**; compileall and diff check pass. Full regression/PostgreSQL tests are not established.

Scheduled Tasks remains **not implemented**: there are no schedule CRUD/history APIs, durable schedule claims, recurrence calculation, retry operation or scheduler/worker execution path, and no schedule UI. Do not mark as scheduled or executed. Profile edits, notifications, task execution preferences, user-specific AI defaults, React/Vite migration and actual browser/device checks are also open. Existing static responsive dashboard was retained due to current implementation and uncommitted worktree changes.

Full backend regression after the settings increment: **320 passed, 1 skipped, 9 warnings in 44.89 seconds**; PostgreSQL integration skipped because TIGER_TEST_POSTGRES_URL is unset. Browser/device verification remains absent.


### Scheduled Tasks partial implementation — 2026-12-12
- Added authenticated schedule create/list/edit, pause/resume/delete and execution-history APIs, persisted in SQLite or PostgreSQL-compatible storage. Inputs validate IANA timezone, aware first-run time, recurrence-specific fields, bounded custom intervals and existing task execution budgets. Audit entries are workspace-scoped.
- Added atomic due-occurrence claim and recurrence advancement for once/hourly/daily/weekly/custom schedules. A background loop starts with FastAPI, claims overdue schedules after restart and persists a planning handoff or planning failure. The handoff creates a normal task and persists its validated plan; actual task execution still depends on the existing `TIGER_AI_ENABLE_WORKER=true` worker configuration.
- Added authenticated Scheduled Tasks dashboard navigation, creation form, listing, pause/resume, delete and history retrieval. Local wall-clock input is converted using the chosen IANA zone. Existing root dashboard delivery was reproduced with TestClient: `GET /` returned HTTP 200 and embedded HTML; no separate asset paths are used. This is HTTP/static evidence, not browser testing.
- Focused schedule/settings/dashboard command: **17 passed, 5 warnings** (including DST wall-time, stale recovery/attempt cap, and mocked planner handoff). Full suite `.venv/bin/python -m pytest -q`: **329 passed, 1 skipped, 9 warnings in 47.75s**; PostgreSQL integration skipped because `TIGER_TEST_POSTGRES_URL` is unset. Local compileall passed.
- Not accepted as done: stale planning handoffs recover with a stable task ID and a three-attempt cap; storage recovery and a mocked planner-to-store handoff are tested. Actual model planning plus configured task-worker execution is not E2E verified, failed task side effects are not automatically retried, and production multi-process recovery/PostgreSQL are unverified. Execution history records terminal task states when the configured worker reaches them; notifications and edit UI remain open. General Settings remains limited to theme/language/timezone/Enter-to-send. Profile, notification, provider/model defaults and task execution preferences are open. React/Vite migration and browser/device verification are unavailable (no Node/browser runtime); no browser success is claimed. Cloud remains local API/static verified only; no live provider/deployment.


Hosted dashboard access investigation: local Uvicorn served `/` and `/health` successfully, and startup with `PORT=8012` returned HTTP 200 for both. The Docker command previously hardcoded port 8000 despite the hosted `PORT` contract; the entrypoint now honors `PORT` with an 8000 local fallback. Static deployment configuration regression is covered by the backend suite. No image build, live deployment, browser rendering or production root cause confirmation was performed.
