# TIGER AI Architecture

## Product target
A multi-user autonomous agent workspace that combines Manus-style general task execution with Codex-style software engineering. The first milestone is a small, runnable, inspectable foundation—not a claim of full autonomy.

## Architecture principles
- **Hybrid / no paid API dependency:** route among local or self-hosted open models and eligible free hosted inference. Providers are adapters, not assumptions. If no model endpoint is available, the system must explain the blocker rather than silently pretend to work.
- **Mobile-first control plane:** Android browser/dashboard for chat, tasks, approvals, logs, and results. Heavy inference and code execution belong on remote/free compute, not a 4GB phone.
- **Tool-grounded autonomy:** models reason and propose; deterministic policy and typed tools perform actions.
- **Human control:** approvals for high-impact operations; bounded retries and budgets for autonomous runs.
- **Evidence-first:** task completion includes outputs, test results, and an audit trail.

## Logical components

1. **Web dashboard (planned):** responsive task inbox, chat, project/repository view, agent status, approvals, logs, and artifacts.
2. **API/control plane (initial backend):** authentication boundary, task lifecycle, project/workspace management, event stream, and API contracts.
3. **Agent supervisor (planned):** decomposes goals, creates plans, delegates work, tracks dependencies, enforces budgets, and synthesizes results.
4. **Manus task agents (planned):** research, browser navigation, document handling, data analysis, and general tool use.
5. **Codex engineering agents (planned):** repository mapper, architect, coder, test runner, reviewer, and PR author.
6. **Model router (planned):** capability-aware selection across local/self-hosted and free-tier providers; records provider availability, context limits, latency, and quota failures.
7. **Tool gateway (planned):** typed, allowlisted tools for GitHub, browser, files, and execution. Tools must not gain ambient unrestricted access.
8. **Execution sandbox (planned):** isolated containers or equivalent remote workers with CPU, memory, disk, network, and time limits.
9. **Persistence (planned):** PostgreSQL for users/tasks/events; optional vector search only when justified. Start without Redis/vector DB until workload requires them.
10. **Observability and safety (planned):** structured logs, audit events, redaction, policy decisions, budgets, and resumable checkpoints.

## Task lifecycle
`REQUESTED → CLARIFYING (if essential) → PLANNED → APPROVAL_REQUIRED (if risky) → RUNNING → VERIFYING → COMPLETED | FAILED | BLOCKED | CANCELLED`

Every task records:
- user goal and workspace scope
- plan and acceptance criteria
- agent/tool actions and timestamps
- approval decisions
- resource/retry budget usage
- verification results and artifact references
- final summary and unresolved limitations

## Manus-like workflow
Goal intake → research → plan → policy check → approved tool calls → execute → verify sources/results → recover within budget → evidence-based report.

## Codex-like workflow
Connect repository → inspect instructions/tree/tests → map relevant code → plan scoped change → create branch → edit → run tests/lint/security checks → review diff → prepare PR → report CI and evidence. No direct main-branch writes.

## Security boundaries
- Tenant and workspace isolation on every data access.
- OAuth tokens and secrets stored encrypted; never committed or logged.
- Browser sessions isolated per user/task.
- Untrusted repository code executes only in disposable sandboxes.
- Tool permissions are least-privilege and task-scoped.
- High-impact actions require approval.
- Audit logs are append-only where practical.
- Rate limits, quotas, timeouts, and cancellation are mandatory.

## Deployment strategy for zero budget
Begin with GitHub Actions for CI and a locally runnable API. Evaluate free hosting and free inference only when their current quotas and policies are confirmed. No architecture may depend on a free tier being permanent or always-on. The phone is the client, not the inference server.
