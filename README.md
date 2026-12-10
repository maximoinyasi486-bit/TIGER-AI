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


## Monorepo projects

This repository contains two independently buildable projects:

- **TIGER AI** — agent, reasoning, memory, tools and Codex workflows.
- **TIGER CLOUD** — independent cloud control plane, service lifecycle and model-serving orchestration. See [tiger-cloud/README.md](tiger-cloud/README.md).

Each project owns its dependencies, tests, container build and deployment lifecycle. They integrate through versioned, authenticated APIs; neither imports the other's internal application modules.


## TIGER CLOUD: the hosting home for TIGER AI

**Product requirement:** TIGER CLOUD must become the self-managed hosting and backend platform for TIGER AI. It is not only a model registry or a thin proxy to another cloud provider.

The intended end state is for TIGER CLOUD to provide, through independently managed services:

- **Application/web hosting:** deploy and serve TIGER AI's dashboard and other approved web applications.
- **Backend/API hosting:** run TIGER AI's FastAPI backend, authenticated APIs, background workers and scheduled jobs.
- **Database hosting:** operate PostgreSQL with migrations, tenant isolation, automated backups and tested restore procedures.
- **Persistent object/file storage:** retain user uploads, project artifacts, logs and model files across restarts and redeployments.
- **AI model hosting:** download, verify, store, load and serve permitted open-weight models such as Qwen, DeepSeek and Llama using a self-hosted inference runtime (for example vLLM or llama.cpp, selected according to measured hardware).
- **Compute and operations:** inventory and allocate CPU, RAM, disk and GPU; provide health checks, logs, metrics, deployment history, rollback and resource limits.
- **Deployment platform:** accept authorized source/build artifacts, build isolated images, deploy versioned services, route traffic and report readiness.

TIGER AI must call models hosted by TIGER CLOUD through TIGER-owned authenticated APIs. **Paid third-party AI inference APIs are not a required runtime dependency.** External model APIs must not be silently selected as a fallback. If no self-hosted model is available, the system must report that inference is unavailable rather than fabricate a result or switch to a paid provider.

### Android 4GB device requirement

The user's only development/control device is an Android phone with 4GB RAM. Treat it as a lightweight client, not as a server:

- The phone runs the responsive TIGER Studio/dashboard and browser-based project controls.
- Model weights, inference, database processes, builds, workers, persistent files and deployments run on remote TIGER CLOUD compute.
- Keep mobile pages lightweight, low-bandwidth tolerant, resumable after disconnects and usable on a 4GB device.
- Never require the phone to download or load a large model, run Docker/Kubernetes, compile production images, or host the database.
- Provide clear remote resource and deployment status in the mobile dashboard.

### Ownership, cost and deployment truth

TIGER CLOUD's control plane, APIs, deployment logic, integrations and product code are TIGER-owned. Use audited open-source infrastructure components where appropriate rather than rewriting low-level container, database or GPU drivers. The platform still needs real remote server hardware or a machine the user controls, with sufficient CPU/RAM/disk and GPU/VRAM for the selected model. Writing the software does not create free compute, electricity, bandwidth or permanent uptime.

The objective is **zero mandatory paid AI API usage**, not a false promise of zero infrastructure cost or unlimited free hosting. No paid server, domain, upgrade or other billable resource may be provisioned without explicit user approval. Keep resource quotas and cost guardrails enabled by default.

### Render independence

The production target is to host TIGER AI's frontend, backend, database, workers, storage and model runtime on TIGER CLOUD, with no permanent Render runtime dependency. Do not disable an existing deployment until the corresponding TIGER CLOUD service has passed live health checks, persistence/restart tests, backup restoration, authenticated end-to-end task execution and real self-hosted inference. A migration overlap is a safety gate, not a permanent dependency.

See [TIGER CLOUD's project guide](tiger-cloud/README.md) and [the development roadmap](DEVELOPMENT_ROADMAP.md) for phased acceptance criteria.


## TIGER CLOUD completion rule: every C1–C14 phase must reach 100%

C1 through C14 are mandatory delivery phases, not optional suggestions. Each phase remains **in progress** until every checklist item and its exit gate are implemented, tested, documented and supported by reviewable evidence. A percentage is an evidence-based measure of completed acceptance criteria—not a measure of how much code or documentation exists. See the phase-by-phase scoring and release rules in [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md#c1-c14-100-percent-completion-policy).

**100% means verified, not merely written:** passing automated tests, live deployment evidence where required, measured resource use, security and recovery checks, and an updated PROGRESS.md. No phase may be marked complete by inference or by a green mocked test alone. No paid infrastructure may be provisioned without explicit approval; main and existing production services remain protected until their respective gates and approvals are satisfied.


**Component-level audit:** [TIGER_CLOUD_COMPONENT_MATRIX.md](TIGER_CLOUD_COMPONENT_MATRIX.md) inventories each independently verifiable component in C1–C14, records its initial implementation/evidence status, and defines each phase's acceptance proof. Update this matrix together with PROGRESS.md whenever a component changes.
