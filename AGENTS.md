# TIGER AI — Agent Operating Rules

## Mission
Build TIGER AI as a reliable, budget-conscious autonomous agent platform combining:
- **Manus-like task execution:** goal intake, research, planning, browser/tool use, bounded execution, verification, and evidence-based reporting.
- **Codex-like software engineering:** repository inspection, code understanding, scoped edits, test execution, debugging, review, and pull-request preparation.

TIGER AI is not merely a chat interface. Every capability must be backed by working tools, explicit permissions, observable execution, and tests.

## Non-negotiable constraints
1. Preserve user data and existing work. Never overwrite or delete user content without explicit authorization.
2. Never push directly to `main`; work on a task branch and use a pull request.
3. Inspect the repository before editing. Read project instructions, architecture, tests, and relevant files first.
4. Do not claim a task, test, deployment, screenshot, or integration succeeded unless there is verifiable evidence.
5. Use free/open-source options first. Do not require paid model APIs. Clearly disclose free-tier limits and unavailable compute.
6. Do not run untrusted code on the host. Future code execution must use isolated, resource-limited sandboxes.
7. Require explicit approval for destructive actions, external publishing, purchases, production deployments, and secret changes.
8. Keep secrets out of source, logs, prompts, and commits. Use environment variables and documented secret stores.
9. Bound autonomous loops by time, tool-call, retry, and resource budgets. Stop safely and report blockers.
10. Do not assume a phone with 4GB RAM can run large language models. Treat mobile as a control/dashboard client.

## Required task lifecycle
1. Inspect context and classify risk.
2. Produce a concise plan and acceptance criteria.
3. Execute one bounded step at a time.
4. Run relevant automated checks.
5. Review the diff for correctness, security, and scope.
6. Record evidence, limitations, and next steps in `PROGRESS.md`.
7. Prepare a PR; never merge without the configured validation and authorization policy.

## Engineering standards
- Prefer small, typed, testable modules and explicit interfaces.
- Keep provider/model adapters replaceable; no hard-coded single model dependency.
- Separate planning from tool execution. The planner proposes; policy checks authorize.
- Validate all tool inputs and outputs.
- Use structured events for task state, tool calls, errors, and audit history.
- Add tests for normal, failure, timeout, and permission-denied paths.
- Update documentation when behavior or architecture changes.

## Definition of done
A feature is done only when implementation, tests, security review, documentation, and observable evidence agree. A green syntax check alone is not production readiness.

## Mandatory project-goal and phase awareness
Before every implementation session, read these files in this order:
1. `backend/app/project_blueprint.json` — canonical machine-readable mission, capability inventory, phase statuses, dependencies, and next required work.
2. `DEVELOPMENT_ROADMAP.md` — human-readable phase goals and exit criteria.
3. `FEATURE_COVERAGE.md` — full Manus-style and Codex-style capability coverage matrix.
4. `PROGRESS.md` — latest verified implementation and blockers.

Then inspect the actual code, tests, and latest CI evidence. Select the earliest incomplete prerequisite in the active phase; do not jump to attractive later features while required dependencies remain incomplete. Update the blueprint and progress record after each verified increment. Never infer completion from a file existing or a feature being described. Keep statuses evidence-based and consistent across all four project-control documents.


## TIGER CLOUD initiative rules
- Treat DEVELOPMENT_ROADMAP.md as the human-readable roadmap for both the existing TIGER AI agent and the TIGER CLOUD infrastructure initiative.
- Before infrastructure work, also read AUTONOMOUS_CHECKPOINT.json and verify that its branch, phase, blockers and evidence match PROGRESS.md.
- Keep control plane, compute plane, model runtime, data plane and code sandbox as separate trust boundaries.
- Build TIGER-owned orchestration and interfaces, but reuse maintained open-source runtimes and databases; do not reimplement cryptographic, container, database or model-kernel primitives without a compelling reviewed reason.
- Never expose a host Docker socket to a public API or run untrusted repository code on the API host.
- A self-hosted model is not considered available until a real inference smoke test succeeds on the target host. Model-list reachability or mocked tests are not inference proof.
- Record model license, source, revision, checksum, quantization and measured resource needs before deployment.
- Never enable a billable cloud resource, upgrade a plan, or attach paid GPU/compute without explicit user approval.
- Free-tier assumptions must be validated against current quotas, sleep behavior, disk persistence and available RAM/VRAM. Do not promise unlimited or permanent free hosting.
- Keep Supabase optional through portable PostgreSQL interfaces; do not couple core application logic to Supabase-only APIs.
- Do not mark roadmap phases complete based on documentation alone. Require implementation, tests, security review and live evidence where applicable.
