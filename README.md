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
The master register is automatically checked by CI for unique IDs, valid statuses, and explicit acceptance evidence. See [TIGER_MASTER_CAPABILITY_REGISTER.md](TIGER_MASTER_CAPABILITY_REGISTER.md) for the complete feature inventory and acceptance gates, plus [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md), [ARCHITECTURE.md](ARCHITECTURE.md), [AGENTS.md](AGENTS.md), and [PROGRESS.md](PROGRESS.md).

## Current stage
Foundation branch: `development/tiger-ai-foundation`.

## Safety
TIGER AI must use least-privilege tools, isolated workspaces, bounded autonomous runs, audit logs, and explicit approval for destructive or high-impact actions. Never put secrets in source control.

## Planned local development
The first backend milestone uses Python and FastAPI. See [backend/README.md](backend/README.md) for setup.


## Monorepo projects

This repository contains two independently buildable projects:

- **TIGER AI** — agent, reasoning, memory, tools and Codex workflows.
- **TIGER CLOUD** — independent cloud control plane, service lifecycle and model-serving orchestration. See [tiger-cloud/README.md](tiger-cloud/README.md).

Each project owns its dependencies, tests, container build and deployment lifecycle. They integrate through versioned, authenticated APIs; neither imports the other's internal application modules.
