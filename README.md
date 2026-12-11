---
title: TIGER AI
emoji: 🐅
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 8000
pinned: false
---

# TIGER AI

**TIGER AI** is an ambitious autonomous-agent platform designed to combine the general task execution of **Manus** with the software engineering workflow of **Codex**.

It is being built in verifiable stages. The current repository is a foundation, not yet a finished autonomous agent.

## Target capabilities

### Manus-like general agent
- Understand goals and turn them into structured plans.
- Research information and verify sources.
- Navigate approved websites and use task-scoped tools.
- Work with documents and data.
- Track progress, recover within bounded limits, and report evidence.

### Codex-like software engineering agent
- Inspect repositories and project instructions.
- Understand code structure and plan changes.
- Work on isolated branches.
- Edit code and run tests in a sandbox.
- Review diffs and prepare pull requests without writing directly to `main`.

## Budget and device constraints
TIGER AI follows a **hybrid, no-paid-API-first** approach. Model providers are replaceable adapters. Open models, self-hosted inference, and free-tier services may be used when available, but free quotas and availability can change. The Android phone with 4GB RAM is intended to run the mobile dashboard/control experience—not large language models or untrusted code execution.

## Development status
See [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md), [ARCHITECTURE.md](ARCHITECTURE.md), [AGENTS.md](AGENTS.md), and [PROGRESS.md](PROGRESS.md).

## Current stage
Foundation branch: `development/tiger-ai-foundation`.

## Safety
TIGER AI must use least-privilege tools, isolated workspaces, bounded autonomous runs, audit logs, and explicit approval for destructive or high-impact actions. Never put secrets in source control.

## Planned local development
The first backend milestone uses Python and FastAPI. See [backend/README.md](backend/README.md) for setup.


<!-- TIGER_AI_PRODUCT_REQUIREMENTS_V1 -->
## TIGER AI — Complete Product Requirements

TIGER AI is intended to become a self-contained AI workspace combining
ChatGPT-style conversations, Manus-style autonomous research and task
execution, and Codex-style software engineering.

### 1. Main dashboard and navigation
- The authenticated front page must remain clean, with the primary message/task
  composer as its main content.
- A three-line menu button opens a left-side slide-out sidebar.
- Sidebar navigation must open individual workspaces instead of displaying
  every dashboard panel on the front page.
- Provide New Chat, Chat History, Projects, Files & Library, Search & Research,
  AI Agent, Tasks & Automations, Approvals, Code Workspace, GitHub,
  Connectors, Memory, AI Models & Providers, Settings and Diagnostics.
- Support mobile and desktop layouts.
- Preserve authentication, workspace isolation and existing task functionality.

### 2. Connectors and integrations
Create a real connector framework, not decorative buttons.

Initial connector targets:
- Developer: GitHub, GitLab.
- Cloud and databases: Supabase, PostgreSQL, Render, Railway.
- Storage: Google Drive, Dropbox, OneDrive.
- Communication and productivity: Gmail, Google Calendar, Slack, Telegram,
  Discord.
- Research: web search, browser tools and custom HTTP/API integrations.

Connector requirements:
- Available, connected, disconnected, error and permission-required states.
- Secure OAuth where supported; API-token authentication where appropriate.
- Encrypted server-side credential storage. Never expose secrets to browser
  JavaScript, logs, task output or API responses.
- Least-privilege scopes, explicit user authorization, disconnect/revoke,
  connection health checks and audit events.
- Per-user and per-workspace authorization and data isolation.
- Retries, timeouts, rate limits and clear error reporting.
- Connector capability discovery and a consistent tool interface.
- Never report a connector as connected until a real connection test succeeds.
- Never claim an integration capability that has not been implemented.

GitHub integration must progressively support repository listing and reading,
file inspection, issues, branches, commits, controlled code changes, tests,
pull-request creation and PR status inspection. Destructive actions and
publishing actions must respect permissions and approval policies.

### 3. ChatGPT-style capabilities
- Persistent conversations and messages.
- New chat, conversation history, rename and archive.
- Real model-backed assistant responses, loading and error states.
- Model selection based on configured and available providers.
- File attachments and project context where implemented.
- Memory and personalization controls with clear privacy boundaries.

### 4. Manus-style agent capabilities
- Research planning, browser-based information gathering and source tracking.
- Multi-step task plans, execution progress and checkpoints.
- Tool and connector invocation with permission checks.
- Task pause, resume, cancel, retry and failure recovery.
- Approval gates for sensitive or irreversible actions.
- Scheduled and recurring automation only when scheduling infrastructure
  is implemented and tested.
- Never pretend that background work continues when no worker is running.

### 5. Codex-style software engineering
- Repository and project selection.
- Code browsing, editing and patch generation.
- Branch-based changes; protect production/main branches.
- Terminal commands with bounded execution and explicit security controls.
- Automated tests, linting, build checks and CI status.
- Reviewable diffs and pull-request preparation.
- Preserve user data and avoid unapproved destructive operations.

### 6. Models and providers
- Provider configuration and health diagnostics.
- Model capability discovery and model selection.
- Secure server-side secrets.
- Support local OpenAI-compatible inference where available.
- Handle unavailable providers, timeouts, context limits and inference errors
  without losing tasks or conversations.
- Do not promise free inference, GPU availability or unlimited execution.

### 7. Reliability, security and evidence
- Authentication and strict workspace ownership checks.
- Persistent storage, migrations, backups and recovery.
- Structured logs, redaction, failure records and observability.
- Unit, integration, API, security and UI tests.
- Verify mobile and desktop behavior.
- A feature is VERIFIED only when implementation, tests and practical
  verification evidence exist.
- Keep README and DEVELOPMENT_ROADMAP synchronized with actual progress.

<!-- END TIGER_AI_PRODUCT_REQUIREMENTS_V1 -->
