# TIGER AI — Manus + Codex Capability Coverage

## Purpose
This matrix makes the product target explicit so the project can track what exists, what is next, and what remains. It targets the *functional categories* of Manus-style general agents and Codex-style software engineering; it does not claim access to proprietary internals or exact product parity.

**Status rule:** Planned → In progress → Implemented → Verified. A feature is only Verified after implementation, automated tests, security/permission checks where relevant, and recorded evidence. Documentation alone never counts as implementation.

## Manus-style general task execution

| ID | Capability | Planned phase | Current status |
|---|---|---:|---|
| M01 | Natural-language goal intake and clarification | 1 | In progress (authenticated persistent chat and task composers save and submit user input; clarification prompts are not implemented and no response is fabricated when a provider is unavailable) |
| M02 | Structured plans, subtasks, dependencies and acceptance criteria | 2 | In progress (actual OpenAI-compatible adapter → router → authenticated planner → workspace persistence/retrieval verified against a local HTTP mock; dependency graph, step IDs/limits, tool catalog, secret rejection and tenant isolation tested; external inference quality and production tool registration pending) |
| M03 | Browser automation with isolated sessions and domain permissions | 3 | Partial (read-only browser.open_page uses configured HTTPS proxy and exact-host allowlist; bounded task-isolated in-memory history; scripts, cookies, downloads and persistent profiles remain unsupported. The application refuses redirects. New local HTTPS CONNECT proxy validates all DNS answers and pins its socket destination; live deployment and TLS operation remain unverified) |
| M04 | Web research, citations and source verification | 3 | Partial (optional DuckDuckGo search, bounded exact-host fetch, dependency-scoped dossiers, model synthesis and approval-gated report artifacts. A separately runnable HTTPS CONNECT proxy resolves every connection, rejects any mixed unsafe answer, connects to a validated sockaddr and requires a shared token. Deterministic tests cover address categories, DNS changes/failures, exact host allowlisting and no connection after denial. Semantic claim support, independent verification, deployed proxy behavior and live connectivity remain unverified) |
| M05 | File upload/download, parsing, transformation and artifact generation | 3 | Partial (workspace-scoped PDF/DOCX/XLSX extraction, authenticated artifact upload/list/download with integrity checks, and approval-gated cited Markdown reports exist. OCR, PDF export, richer conversion, spreadsheet analysis/generation and complete live research task delivery remain pending) |
| M06 | Spreadsheet, data analysis, charts and reports | 7 | Planned |
| M07 | External app connectors/plugins with scoped permissions | 7 | Planned |
| M08 | Live progress, task events, checkpoints, cancellation and resume | 1 | In progress (atomic queue claim, supervised polling, graceful stop, leases/heartbeats, stale-worker fencing, checkpoint-based crash recovery, authenticated cursor-based SSE replay/reconnect and dashboard event rendering tested; multi-process production supervision pending) |
| M09 | Long-running workflows, schedules and notifications | 7 | Planned |
| M10 | Workspaces, collaboration and task handoff | 6 | Planned |
| M11 | Human approval queue for sensitive actions | 3 | In progress (authenticated approval queue and responsive dashboard decision controls, argument redaction, checkpointed resume/reject, exact-argument one-time consumption and replay protection tested; production integration remains pending) |
| M12 | User/project memory, retention and deletion controls | 2 | Verified (authenticated user/workspace-scoped CRUD, tenant isolation, bounded retention, expiry cleanup, credential-like value rejection, bounded planner-context injection and mobile dashboard save/list/delete/clear controls; CI runs 48329903808 and 48330196162 passed; independent privacy review and export remain) |
| M13 | Evidence-backed deliverables, citations, logs and limitations | 3 | Partial (durable task events/checkpoints, dossiers, citation-ID validation and approval-gated Markdown artifacts with source metadata and limitations exist. The local full backend suite passed 258 tests, 1 skipped, 9 warnings on 2026-12-11. Local integration verifies the research-to-artifact workflow but does not prove semantic source support, independent verification, external proxy enforcement, live inference or external research availability) |

## Codex-style software engineering

| ID | Capability | Planned phase | Current status |
|---|---|---:|---|
| C01 | Least-privilege GitHub authentication and repository connection | 4 | Planned |
| C02 | Repository tree and AGENTS.md/README/instruction discovery | 4 | Planned |
| C03 | Code search, symbol navigation and architecture understanding | 4 | Planned |
| C04 | Issue/bug diagnosis, root-cause analysis and implementation plan | 4 | Planned |
| C05 | Multi-file edits on isolated task branches | 4 | Planned |
| C06 | Terminal/command execution in disposable resource-limited sandbox | 4 | Planned |
| C07 | Tests, lint, type checks, builds and static analysis | 4 | Planned |
| C08 | Debugging from logs, stack traces and failing tests | 4 | Planned |
| C09 | Diff review, code review and security review | 4 | Planned |
| C10 | Git branches, commits and conflict handling | 4 | Planned |
| C11 | Pull-request creation and iterative review fixes | 4 | Planned |
| C12 | CI monitoring and evidence-backed completion reports | 4 | Planned |
| C13 | Large task decomposition, checkpoints and safe resume | 5 | Planned |

## Shared platform foundations
- **Phase 6 accounts and quotas (partial):** authenticated current-month workspace task-creation usage and an optional atomic task cap are implemented; membership/RBAC, model/resource/storage/bandwidth quotas, PostgreSQL concurrency verification and beta operations remain incomplete.
- **TIGER CLOUD asynchronous model deployment (partial):** durable worker claims use bounded leases and retries; status updates are fenced by the claimed attempt and active lease. Tests cover stale/expired update rejection and current-attempt completion. Real provider lifecycle adapters and live/multi-process verification remain incomplete.
- **TIGER CLOUD frontend access (HTTP/API verified, browser pending):** `/` serves the dashboard; authenticated cloud endpoints and login/logout were locally exercised, and cloud sections support refreshable `/#/cloud/...` links. No separate frontend package/build exists. No browser engine/device is available, so rendering, console/network behavior, responsive interaction and Android compatibility remain unverified; see `PROGRESS.md`.
- **TIGER CLOUD developer authorization (locally tested):** all user-facing Cloud routes require the persisted account email `maximoinyasi486@gmail.com`, `email_verified=true`, and a valid non-revoked session; user-supplied email does not grant access. Other authenticated accounts receive 403 on direct Cloud APIs while retaining normal TIGER AI access. Cloud navigation is hidden unless `/auth/me` grants developer access. Worker heartbeat/job endpoints use worker-token authentication. GPU inventory contains only registered workers with heartbeat-reported hardware. Focused suite: 34 passed; full backend suite: 333 passed, 1 skipped. Email verification issuance/confirmation is not implemented; trusted account-store verification and browser/device testing remain blockers.

- Model/provider registry, capability-aware routing, fallback and quota/error reporting; authenticated provider status diagnostics expose configured model identity and registered capabilities without secrets and probe the configured model-list endpoint (`reachable`/`unreachable`, five-second cap); chat inference, model quality and quota remain unverified until a real completion smoke test.
- Task state machine, cancellation, bounded execution budgets and opt-in safe retries for failures guaranteed to precede side effects.
- Supervisor/planner separated from a typed, allowlisted tool gateway.
- Explicit approval for destructive, financial, publishing, deployment and secret operations, backed by persisted workspace-scoped requests, redacted arguments and checkpointed decisions.
- Durable task/event persistence, audit history and resumable checkpoints.
- Authentication, workspace boundaries and multi-tenant data isolation.
- Disposable sandbox for untrusted repository code; secret redaction.
- Mobile-first dashboard for persistent chat/history, task creation/plans/events/cancellation/resume, approvals, project-category memory view, files, connectors, provider diagnostics and failures; dedicated project records/task grouping, real-device/accessibility verification, richer logs and deployed worker integration remain pending.
- Evaluation suite for task success, tool correctness, security and recovery.

## Release gates

1. **Foundation:** API, task contracts, provider contracts and CI are green.
2. **Workspace + brain:** create/monitor/cancel/resume tasks; planner and supervisor produce and track plans.
3. **Manus workflow:** research + browser + files complete a bounded real task with citations and artifacts.
4. **Codex workflow:** inspect a real repository, implement a small issue on a branch, run checks and prepare a PR without touching main.
5. **Safety/reliability:** approvals, sandboxing, tenant isolation, audit trail and failure recovery pass tests.
6. **Beta:** multi-user quotas, durable workers, monitoring, backups and reproducible deployment.
7. **Advanced:** data, schedules, collaboration and plugins each pass separate permission and evaluation gates.

## Operating rule
At the start of each work session, the agent must read `backend/app/project_blueprint.json`, `DEVELOPMENT_ROADMAP.md`, and `PROGRESS.md`; compare actual code/tests/CI to the checklist; select the earliest incomplete prerequisite; implement one bounded increment; run checks; then update statuses only from evidence. If blocked, record the blocker and stop that dependency chain rather than marking it complete.


### Research proxy hardening — 2026-12-09
- Both page-fetch and search clients now share the same strict HTTPS proxy URL validation and canonical hostname/allowlist normalization.
- Regression tests cover insecure schemes, embedded credentials, non-standard ports, query/fragment values and hostname normalization.
- Verified by Backend CI run [48355536771](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48355536771): **159 passed, 9 warnings**.
- The included proxy's local logic is deterministic-test covered, but live certificate handling, deployment isolation, outbound firewall policy and external HTTPS connectivity remain unverified; this is not a security certification.


### Model provider credential transport — verified 2026-12-09
- The OpenAI-compatible adapter rejects invalid URL ports and requires HTTPS when an API key is configured for a non-loopback endpoint; keyless local Ollama HTTP remains supported.
- Regression coverage and Backend CI run [48356115495](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48356115495) passed **160 tests, 9 warnings**.
- Live model endpoint connectivity, quota behavior and output quality remain unverified.


### Live model endpoint connectivity diagnostics — verified 2026-12-09
- Authenticated provider status now probes the configured OpenAI-compatible model-list endpoint with a five-second maximum timeout and no redirects.
- Status reveals only `reachable` or `unreachable`; absent configuration remains `not_checked`. API keys and endpoint URLs are not returned.
- CI run [48357520262](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48357520262) passed **161 tests, 9 warnings, 6.15 seconds**.
- Endpoint reachability is not proof of chat-completion inference, model quality, quota availability or production readiness. Live inference and research-proxy network enforcement remain pending.


### Provider connectivity probe regression coverage — verified 2026-12-09
- Probe behavior is tested with deterministic HTTP transports: expected model-list path, bearer header transport, redirect rejection and connection-error handling.
- Backend CI run [48358307515](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48358307515) passed **164 tests, 9 warnings, 6.83 seconds**.
- Tests do not claim live provider reachability or inference; a real endpoint remains a release gate.


### Phase 2 local adapter/planner verification — verified 2026-12-11
- Focused provider/router/planner/API/memory tests: **42 passed, 5 warnings**.
- Full backend suite: **238 passed, 1 skipped, 9 warnings**.
- `test_real_http_provider_router_planner_and_workspace_persistence` starts a local HTTP server and sends a real request through the configured HTTPX adapter, router, planner API and workspace-scoped task store. It verifies the model request, persisted plan retrieval and cross-user denial without internet access or paid credentials.
- Adapter tests cover capability selection, timeout, connection failure, quota/HTTP status, malformed responses, and redaction. This proves local adapter handling only; no external provider connectivity or live inference quality is claimed.

### CONNECT/TLS verification status — 2026-12-11
OpenSSL CLI-generated certificates now exercise a local TLS proxy listener and local TLS origin. The focused proxy/research/browser subset passed **73 tests with 0 skips**. Real local TLS verifies trusted success, untrusted CA rejection, wrong-SAN rejection, proxy bearer authentication, allowed/disallowed host behavior and resistance to environment proxy bypass. Additional checks cover DNS answer-set rejection and validated socket pinning using test resolver injection, connection setup and active-tunnel cancellation cleanup, and tunnel byte/idle limits. Redirect refusal and mandatory proxy configuration are covered by client tests. Full backend verification: **285 passed, 1 skipped, 9 warnings**; the sole skip is PostgreSQL integration because `TIGER_TEST_POSTGRES_URL` is not configured. `pip check`, `compileall`, blueprint JSON validation and `git diff --check` passed. External deployment, firewall/network isolation, live research/provider inference, production DNS behavior, concurrency saturation/shutdown under deployment and semantic citation correctness remain unverified.

### Phase 3 deployment/readiness audit — 2026-12-11
Separate proxy container and Compose service wiring are implemented locally. Proxy saturation now rejects with 503, active tunnels are drained on shutdown with a bounded cancellation deadline, and tests cover saturation/recovery, concurrent authentication failures, setup cancellation, idle cleanup, byte limits in both directions and repeated listener lifecycle. The opt-in deployed verification script is locally syntax/help validated; it has not contacted an external target. Local tests do not establish deployed connectivity or firewall isolation.

Render same-region services can communicate privately, but private networking does not block direct backend Internet egress; platform documentation does not establish a per-service outbound firewall. Compose networking likewise does not prevent backend outbound connections. Enforced proxy-only egress remains a deployment firewall gate. Live proxy check, deployment verification, configured model inference, and a bounded live research-to-artifact run remain unverified. Phase 3 stays in progress; Phase 4 is not started.

Final local rerun: focused proxy/research/browser **80 passed, 5 warnings**; full backend **292 passed, 1 skipped, 9 warnings**. The one skip is PostgreSQL integration (`TIGER_TEST_POSTGRES_URL` unset). Live external and deployment verification remain pending.

### Phase 3 deployment configuration correction — 2026-12-11
Compose now uses explicit long-syntax CA secret targets for both services, matching API and proxy CA paths. Static tests check TLS mounts, shared external token source, unpublished proxy port, proxy-only research configuration, and image secret handling. The live verifier reads `TIGER_EGRESS_VERIFY_TOKEN` and suppresses rejected argument values; HTTPS, exact-host, public-DNS, auth, redirect, and firewall-evidence checks remain. Render Secret Files, SAN, token rotation, and starter-plan cost are documented. Tests: deployment/CLI **8 passed**; focused proxy/research/browser plus static **88 passed, 5 warnings**; backend **300 passed, 1 skipped, 9 warnings**. `pip check`, compileall, JSON/YAML, help, and diff checks passed. Docker unavailable, so no build/runtime validation. Phase 3 remains in progress.

### Deployment Stack CI coverage — 2026-12-11
- Workflow configuration creates random run-only credentials and temporary CA/proxy certificates with the required `egress-proxy` DNS SAN, cleans them on step exit, validates Compose, and requests builds for both Compose images. Existing self-hosted storage validation and backup-runner build remain.
- Docker-free deployment configuration and live CLI tests: **10 passed**; focused proxy/research/browser: **80 passed**; backend: **302 passed, 1 skipped**. Compose/Render YAML, `pip check`, `compileall`, blueprint JSON and diff checks passed.
- Workflow behavior, Docker Compose validation, and both image builds have not run in GitHub Actions. Docker is unavailable locally; this CI coverage is configured but not yet verified. Phase 3 stays in progress and Phase 4 is not started.

### General Settings checkpoint — 2026-12-12

Partial implementation only: authenticated, persisted theme/language/timezone/Enter-to-send preferences and session status are available in the existing responsive dashboard. Focused backend/dashboard tests passed 9 tests. User-level AI provider/model settings, profile editing, notifications, task execution preferences and full production/browser validation remain incomplete. Scheduled Tasks remains unimplemented.

Full backend regression: **320 passed, 1 skipped, 9 warnings in 44.89 seconds**; PostgreSQL integration skipped (TIGER_TEST_POSTGRES_URL unset). No browser/device test.


## Scheduled Tasks and requested frontend follow-up — 2026-12-12

Scheduled task support is **in progress**: authenticated durable CRUD, recurrence/timezone validation, pause/resume/delete, execution history, atomic due claims and a dashboard list/create surface are implemented. Focused suite **17 passed, 5 warnings**; backend suite **329 passed, 1 skipped, 9 warnings in 47.75s** (PostgreSQL integration unavailable). Stale claim recovery with a stable task ID and three-attempt cap plus terminal task-state polling are implemented; recovery storage and a mocked planner-to-store handoff are tested. Retries after task side effects, live provider/task-worker end-to-end execution, edit UI, notifications, React/Vite migration, PostgreSQL integration, and browser/device verification remain open.


Hosted dashboard access investigation: local Uvicorn served `/` and `/health` successfully, and startup with `PORT=8012` returned HTTP 200 for both. The Docker command previously hardcoded port 8000 despite the hosted `PORT` contract; the entrypoint now honors `PORT` with an 8000 local fallback. Static deployment configuration regression is covered by the backend suite. No image build, live deployment, browser rendering or production root cause confirmation was performed.

## Email verification update — 2026-12-12

Email verification is implemented for SQLite/PostgreSQL-shaped account stores: cryptographically random one-time token, SHA-256-only persistence, 30-minute default TTL, replacement revocation, per-account cooldown, authenticated account-bound confirmation and email-change invalidation. SMTP supports STARTTLS/implicit TLS from environment configuration and reports unavailable/failure honestly. Cloud access uses the persisted exact developer email plus verified state; ordinary TIGER AI access is unchanged. Local focused tests: 36 passed. PostgreSQL CI, live SMTP, browser/device and deployment behavior remain unverified.
