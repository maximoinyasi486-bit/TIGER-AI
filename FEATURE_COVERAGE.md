# TIGER AI — Manus + Codex Capability Coverage

## Purpose
This matrix makes the product target explicit so the project can track what exists, what is next, and what remains. It targets the *functional categories* of Manus-style general agents and Codex-style software engineering; it does not claim access to proprietary internals or exact product parity.

**Status rule:** Planned → In progress → Implemented → Verified. A feature is only Verified after implementation, automated tests, security/permission checks where relevant, and recorded evidence. Documentation alone never counts as implementation.

## Manus-style general task execution

| ID | Capability | Planned phase | Current status |
|---|---|---:|---|
| M01 | Natural-language goal intake and clarification | 1 | Planned |
| M02 | Structured plans, subtasks, dependencies and acceptance criteria | 2 | In progress (model-backed JSON planning, dependency validation, workspace persistence, dependency-aware supervisor execution and checkpoint resume tested; live inference and production tool registrations pending) |
| M03 | Browser automation with isolated sessions and domain permissions | 3 | In progress (typed browser.open_page tool uses the mandatory HTTPS research proxy and exact-host allowlist; per-task in-memory session IDs/history are isolated and bounded; no cookies, JavaScript, downloads or persistent profiles; CI run 48343720356 passed 131 tests; full interactive browser and live proxy validation pending) |
| M04 | Web research, citations and source verification | 3 | In progress (typed research.search_web via DuckDuckGo HTML, research.collect_search_results, research.fetch_page, research.collect_sources, research.build_evidence_dossier and optional research.synthesize_dossier; exact HTTPS host allowlist and mandatory egress proxy; dependency-scoped tool dataflow and bounded checkpoints; synthesis is registered only with configured OpenAI-compatible inference and enforces source citations but is not independent fact verification; CI run 48340380377 passed 123 tests; live proxy/model connectivity and independent verification pending) |
| M05 | File upload/download, parsing, transformation and artifact generation | 3 | In progress (workspace-scoped text tools, bounded PDF/DOCX/XLSX extraction, authenticated artifact upload/list/download, integrity checks, approval-gated Markdown/CSV/plain-text generation and approval-gated cited research-report publishing are implemented; CI run 48354174045 passed 158 tests. PDF export, richer document conversion, OCR and spreadsheet generation from datasets remain pending) |
| M06 | Spreadsheet, data analysis, charts and reports | 7 | Planned |
| M07 | External app connectors/plugins with scoped permissions | 7 | Planned |
| M08 | Live progress, task events, checkpoints, cancellation and resume | 1 | In progress (atomic queue claim, supervised polling, graceful stop, leases/heartbeats, stale-worker fencing, checkpoint-based crash recovery and authenticated cursor-based SSE event streaming tested; process supervision and production deployment pending) |
| M09 | Long-running workflows, schedules and notifications | 7 | Planned |
| M10 | Workspaces, collaboration and task handoff | 6 | Planned |
| M11 | Human approval queue for sensitive actions | 3 | In progress (authenticated approval queue and decision API, argument redaction, checkpointed resume/reject, exact-argument one-time consumption and replay protection tested; mobile approval UI pending) |
| M12 | User/project memory, retention and deletion controls | 2 | Verified (authenticated user/workspace-scoped CRUD, tenant isolation, bounded retention, expiry cleanup, credential-like value rejection, bounded planner-context injection and mobile dashboard save/list/delete/clear controls; CI runs 48329903808 and 48330196162 passed; independent privacy review and export remain) |
| M13 | Evidence-backed deliverables, citations, logs and limitations | 3 | In progress (bounded evidence dossiers, optional model synthesis with citation-ID validation, and approval-gated Markdown report publishing with source metadata and explicit verification limits are implemented; CI run 48354174045 passed 158 tests. Live proxy/model execution, independent fact verification and end-to-end task evidence remain pending) |

## Codex-style software engineering

| ID | Capability | Planned phase | Current status |
|---|---|---:|---|
| C01 | Least-privilege GitHub authentication and repository connection | 4 | In progress (exact repository allowlist and optional server-side token are supported; GitHub App/OAuth installation and permission lifecycle remain pending) |
| C02 | Repository tree and AGENTS.md/README/instruction discovery | 4 | In progress (allowlisted GitHub tree inspection discovers instruction files; mocked API/permission tests passed in CI run 48388890093 (178 passed); live repository validation pending) |
| C03 | Code search, symbol navigation and architecture understanding | 4 | In progress (bounded `coding.code.search` searches source-like UTF-8 files already present in the authenticated workspace and returns file paths/line numbers; GitHub repository indexing and symbol navigation remain pending) |
| C04 | Issue/bug diagnosis, root-cause analysis and implementation plan | 4 | Planned |
| C05 | Multi-file edits on isolated task branches | 4 | In progress (approval-gated remote writes are restricted to a per-task `tiger-ai/<task UUID>` branch; multi-file patch orchestration and live validation pending) |
| C06 | Terminal/command execution in disposable resource-limited sandbox | 4 | Planned |
| C07 | Tests, lint, type checks, builds and static analysis | 4 | Planned |
| C08 | Debugging from logs, stack traces and failing tests | 4 | Planned |
| C09 | Diff review, code review and security review | 4 | Planned |
| C10 | Git branches, commits and conflict handling | 4 | In progress (task-scoped branch creation and file commits are implemented behind explicit approval; conflict recovery and PR lifecycle pending) |
| C11 | Pull-request creation and iterative review fixes | 4 | Planned |
| C12 | CI monitoring and evidence-backed completion reports | 4 | Planned |
| C13 | Large task decomposition, checkpoints and safe resume | 5 | Planned |

## Shared platform foundations

- Model/provider registry, capability-aware routing, fallback and quota/error reporting; authenticated provider status diagnostics expose configured model identity and registered capabilities without secrets and probe the configured model-list endpoint (`reachable`/`unreachable`, five-second cap); chat inference, model quality and quota remain unverified until a real completion smoke test.
- Task state machine, cancellation, bounded execution budgets and opt-in safe retries for failures guaranteed to precede side effects.
- Supervisor/planner separated from a typed, allowlisted tool gateway.
- Explicit approval for destructive, financial, publishing, deployment and secret operations, backed by persisted workspace-scoped requests, redacted arguments and checkpointed decisions.
- Durable task/event persistence, audit history and resumable checkpoints.
- Authentication, workspace boundaries and multi-tenant data isolation.
- Disposable sandbox for untrusted repository code; secret redaction.
- Mobile-first dashboard for task creation, plans, events, cancellation/resume, approval decisions, authenticated SSE and workspace artifact upload/list/download; full logs, accessibility/device testing and deployed worker integration remain pending.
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
- Live egress proxy DNS/IP enforcement and network connectivity are still unverified; this is not a security certification.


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

| C11 | Safe static syntax/config validation | 4 | Verified in CI (182 tests passed; Python, JSON, TOML and XML parsing; does not execute code) |
| C12 | Isolated test/command execution sandbox | 4 | CI verified (197 tests passed; fixed-command Docker pytest runner is approval-gated and hardened; real Docker Engine integration pending; not configured on Render) |

| C13 | Python symbol navigation (classes/functions/methods) | 4 | Verified in CI (186 tests passed; AST-only, non-executing Python symbol navigation) |

| C14 | Approval-gated draft pull request creation | 4 | Verified in CI (189 tests passed; approval-gated, task-scoped, default-base draft PR; live token-backed API not enabled) |

| C15 | Approval-gated atomic multi-file repository patch | 4 | Verified in CI (192 tests passed; one atomic Git Trees/Commits commit, approval-gated; no live token) |
