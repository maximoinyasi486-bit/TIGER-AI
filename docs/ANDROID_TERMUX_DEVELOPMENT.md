# Android / Termux development path (no hosting bill)

This guide uses an Android phone as a lightweight development and administration client. It does **not** turn Android into a production TIGER CLOUD server.

## What the phone can do

- Clone the TIGER-AI repository and inspect/edit documentation and source.
- Run Git, Python tooling, lightweight unit tests and small API experiments when memory permits.
- Prepare configuration templates and deployment checklists without storing production secrets in Git.
- Connect to a future Linux server over SSH.

## What must stay off the phone

Do not run the production Compose stack, PostgreSQL/MinIO persistent storage, daily backup runner, or Ollama model hosting on a 4 GB Android phone. Android may stop background processes, storage and power are limited, and the phone is not a reliable always-on host. Do not download multi-gigabyte model weights to the phone for this workflow.

The self-hosted PostgreSQL + MinIO stack in `infra/tiger-cloud-storage/` and the backend + Ollama stack in the repository root require a supported Linux server for real deployment. No server, public endpoint, persistent remote disk, or off-site backup is created by these local steps.

## 1. Install Termux safely

1. Install Termux from its official F-Droid page or the official Termux GitHub releases. Avoid unofficial APK mirrors.
2. Open Termux and update its package index:

```sh
pkg update && pkg upgrade
```

3. Install lightweight tools:

```sh
pkg install git python openssh nano
```

## 2. Get the project

```sh
mkdir -p ~/projects
cd ~/projects
git clone https://github.com/maximoinyasi486-bit/TIGER-AI.git
cd TIGER-AI
git switch feature/backend-ollama-deployment
git status --short --branch
```

If GitHub authentication is needed for a private repository or pushing changes, use a GitHub-supported authentication method. Never paste a personal access token into chat, a source file, or a shell command that will be saved in shell history.

## 3. Use an isolated Python environment

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
```

Install only the repository's documented development/test dependencies when needed. Some native Python packages may not build on Android/Termux; that is an environment limitation, not proof that the backend is broken. Do not install production services or attempt a full model download here.

## 4. Safe local checks

Start with source and Git checks:

```sh
git status --short --branch
git diff --check
python --version
```

For any Python test command, first inspect the repository's current test and dependency instructions. Run only lightweight tests that fit the phone's memory. Record the exact command and result; mark skipped or unsupported tests as **not run**, never as passed.

## 5. Connect to a future Linux host

When a Linux server is available, connect with SSH:

```sh
ssh USER@SERVER_HOST
```

Do not expose PostgreSQL (5432), MinIO (9000/9001), or Ollama (11434) directly to the public internet. Use firewall restrictions, private service networking, and an authenticated HTTPS reverse proxy for public API access.

## 6. Production gate (must be completed on a remote Linux host)

- Provision a Linux VPS/dedicated host with durable storage and sufficient RAM/CPU.
- Deploy the PostgreSQL + MinIO Compose stack from `infra/tiger-cloud-storage/`.
- Configure independent secrets outside Git and restrict network exposure.
- Configure encrypted off-site backups to a separate provider/account.
- Run and document a restore drill against disposable databases.
- Migrate SQLite data only after validating the PostgreSQL migration.
- Deploy the backend and model runtime on suitable compute; GPU inference requires compatible remote hardware.
- Verify HTTPS health, authenticated inference, persistence after restart, backup restore, monitoring and disk capacity.

**Current state:** this guide is preparation for phone-based development only. It does not claim that TIGER CLOUD storage, database, backups, GPU workers, or production hosting are deployed.
