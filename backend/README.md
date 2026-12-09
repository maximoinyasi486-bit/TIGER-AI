# TIGER AI Backend

## Requirements
- Python 3.11 or newer
- pip

## Install
From the repository root:

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r backend/requirements-dev.txt
```

On Windows, activate with `.venv\\Scripts\\activate`.

## Run the API and dashboard
From the repository root:

```bash
export TIGER_AI_AUTH_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
# Optional: execute persisted plans in the same API process
export TIGER_AI_ENABLE_WORKER=true
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

- Mobile-first workspace dashboard: `http://127.0.0.1:8000/`
- Health check: `http://127.0.0.1:8000/health`
- Interactive API docs: `http://127.0.0.1:8000/docs`

Set `TIGER_AI_AUTH_SECRET` to a random value of at least 32 bytes. Do not commit it or expose it in logs. The dashboard keeps the short-lived bearer token in browser session storage and supports sign-in, account creation, task creation/listing, task details/events, plan generation, cancellation, checkpoint resume, approval decisions, authenticated live SSE task progress with automatic cursor-based reconnect, and workspace artifact upload/list/download.

Optional database location:

```bash
export TIGER_AI_DATABASE_PATH="data/tiger_ai.sqlite3"
```

SQLite is a single-process development store. The optional worker runs inside the same FastAPI process. Do not run multiple production API/worker processes against this database; move to a shared transactional database and add process supervision first. The worker only claims tasks after a plan has been persisted.

## Model provider configuration

TIGER AI includes an OpenAI-compatible chat-completions adapter. Configure a real model endpoint explicitly to enable model-backed task planning.

Example for an Ollama server reachable from the backend:

```bash
export TIGER_AI_MODEL_BASE_URL="http://127.0.0.1:11434/v1"
export TIGER_AI_MODEL_NAME="qwen2.5:3b"
# Optional for providers that require authentication:
# export TIGER_AI_MODEL_API_KEY="..."
```

For remote Ollama, use a reachable private address protected by a firewall or private network tunnel. Do not expose an unauthenticated model server to the public internet. An Android phone with 4GB RAM should remain a dashboard client; run inference on suitable remote/self-hosted compute. Ollama and other free options still require compute, storage and electricity; hosted free quotas are not guaranteed.

The adapter's CI tests use mocked HTTP transport. They verify request formatting and failure handling, not live provider connectivity. Configure a real endpoint/model and perform a live inference smoke test before claiming live model execution works.

## Public web research configuration

The research increment exposes read-only `research.search_web` (optional DuckDuckGo HTML search, enabled only when `html.duckduckgo.com` is allowlisted), `research.collect_search_results`, `research.fetch_page` (one page), `research.collect_sources` (1–5 unique pages concurrently) and `research.build_evidence_dossier` tools through the typed tool gateway. The supervisor passes prior step results only to contextual tools, and the dossier may read only completed steps explicitly listed as dependencies. It is registered only when both settings below are present:

```bash
export TIGER_AI_RESEARCH_PROXY_URL="https://YOUR-TRUSTED-EGRESS-PROXY:PORT"
export TIGER_AI_RESEARCH_ALLOWED_DOMAINS="html.duckduckgo.com,www.who.int,www.unicef.org,example.org"
```

Use a proxy you control or have independently vetted. **The proxy is a mandatory security boundary:** it must resolve destination hostnames itself and deny loopback, private, link-local, multicast, reserved and otherwise non-public IPv4/IPv6 destinations. It must also prevent access to cloud metadata and internal services. TIGER AI disables environment-proxy inheritance, does not make direct requests, validates exact HTTPS hostnames against the allowlist and rejects redirects. Do not point this setting at an unknown/open proxy. A proxy configuration string alone is not proof that its egress policy is safe.

The fetcher accepts only HTML and UTF-8 plain text, rejects redirects, applies a 15-second timeout, caps response bytes at 512 KiB and extracted text at 12,000 characters, and returns source URL/title, retrieval time, citation ID and SHA-256 hash. To fit the 64 KiB durable checkpoint limit, tool outputs are excerpted: 3,500 characters for a single page, 1,400 characters per collected source and 1,200 characters per dossier source; SHA-256 still identifies the full extracted text. Page text is explicitly marked untrusted; scripts are never executed. The dossier compiles cited source excerpts. Optional model-backed synthesis is available only with an explicitly configured provider and is not independent fact verification. Search results are filtered to exact allowlisted HTTPS hostnames, and result URLs are revalidated before fetching. The supervisor passes prior outputs only to contextual tools and prunes consumed dependency results before checkpointing. Browser automation and final report/artifact packaging remain incomplete. Mocked CI tests do not prove live proxy connectivity.



### Optional model-backed synthesis

The `research.synthesize_dossier` tool is registered only when both `TIGER_AI_MODEL_BASE_URL` and `TIGER_AI_MODEL_NAME` are configured in addition to the research proxy/allowlist. It uses the same OpenAI-compatible adapter as task planning. A local Ollama endpoint can be used without a paid API key; hosted providers may incur charges and free quotas are not guaranteed. The tool requires the generated report to cite only IDs from the supplied dossier, bounds report size, and marks independent verification as not performed. If no model is configured, the synthesis tool is not registered and TIGER AI does not fabricate a report.

## Implemented backend capabilities

- Optional `browser.open_page` read-only navigation tool, registered only alongside configured strict research egress; each task has an isolated bounded in-memory navigation history, page text is untrusted, and scripts/cookies/downloads/persistent profiles are not supported.

- Authenticated `GET /system/providers/status` reports configured provider/model identity, registered research capabilities and worker state without exposing secrets; it probes the configured OpenAI-compatible model-list endpoint with a five-second cap and reports only `reachable`/`unreachable` (missing configuration remains `not_checked`). Reachability does not prove chat inference; live completion smoke testing remains required.

- Registration, login, logout and account-wide bearer-token revocation.
- Authenticated task create/list/detail, cancellation, paginated event history, checkpoint creation/listing and failed-task resume.
- Workspace-scoped plan persistence and model-backed planning endpoint.
- Dependency-aware `PlanTaskExecutor` with typed allowlisted tools, step/tool budgets and per-step checkpoints.
- Durable approval queue: tasks pause before approval-required tool dispatch; approval resumes from a checkpoint, rejection cancels, and approvals are consumed once against the exact action arguments.
- Sensitive argument names are rejected from model-generated plans and redacted in approval views.
- Cooperative SQLite worker with atomic claims, leases, heartbeats, stale-worker fencing and checkpoint recovery.
- Bounded retries only for `RetryableExecutionError`, which tool adapters may raise only when failure is guaranteed to precede external side effects. Ambiguous timeouts and unclassified exceptions are not retried.
- Mobile-first dashboard for tasks, plans, approvals, authenticated Server-Sent Events (SSE) progress streaming with cursor-based reconnect, artifact upload/download, keyboard-visible focus indicators, polite live status announcements and reduced-motion support. Full assistive-technology/device audit remains pending.
- Workspace file tools for bounded UTF-8 text read/list/write; writes require explicit approval.
- Authenticated artifact APIs and dashboard controls support upload/list/download for PDF, DOCX, XLSX, TXT, Markdown, CSV, PNG, JPEG and WebP files. The typed read-only `workspace.artifact.extract` tool parses uploaded PDF/DOCX/XLSX files with the same extraction limits as `workspace.document.read`. The typed `workspace.artifact.create_text` tool creates Markdown, CSV or plain-text deliverables (48 KiB maximum) only after explicit approval. Uploads are streamed with a 10 MiB per-file limit, each workspace is capped at 100 artifacts, names are validated, and downloads use attachment disposition. Active-content and executable file extensions (including HTML, SVG, scripts and macro-enabled Office formats) are not accepted. Artifacts are stored under workspace-specific directories and never executed.
- Read-only `workspace.document.read` extracts bounded text/data from PDF, DOCX and XLSX files inside the authenticated workspace. It enforces a 10 MiB file limit, bounded output/pages/paragraphs/sheets/rows/cells, blocks path traversal/symlinks/credential files through the shared workspace resolver, and never executes macros or embedded code. Extracted content is marked untrusted. DOCX/XLSX ZIP archives are checked for member count, uncompressed size and extreme compression ratios before parsing. GitHub Actions run `48350600954` passed **156 tests** including document extraction from uploaded artifacts, artifact integrity, upload/download, tenant isolation and archive/path safety cases. PDF export, richer report rendering, generated spreadsheet packaging, conversion/export and OCR remain unimplemented.
- Optional same-process background worker, enabled with `TIGER_AI_ENABLE_WORKER=true`; planner prompts include the registered tool catalog and reject invented tools.

## Important limitations

- No production worker process supervisor or always-on deployment is included. `TaskWorker.serve()` is a cooperative in-process polling loop.
- The canonical executor factory registers workspace-scoped text read/list/write tools with trusted context, path/symlink/credential protections and approval-gated writes. An end-to-end test proves a plan can pause for approval, resume and write a file. Isolated browser automation, search-engine discovery, multi-source research synthesis, document parsing is available and artifact upload/download are implemented; generated artifact packaging and conversion remain incomplete. The bounded research page-fetch tool is available only with the explicit proxy/allowlist configuration described above.
- No live inference endpoint is configured or verified in the repository.
- The approval UI is basic; external side-effect idempotency and independent security review remain outstanding.
- SQLite is not suitable for multi-process production operation.
- Authentication still needs rate limiting, email verification/recovery, stronger token lifecycle controls and security review.
- These components are a working foundation, not full Manus/Codex feature parity or a production SaaS release.

## Run tests
From the repository root:

```bash
pytest backend/tests -q
```

GitHub Actions is the authoritative hosted validation record. Do not treat a locally inferred result or a mocked provider test as proof of live connectivity.


## Cited research report artifacts

When a real model provider and the research egress proxy are configured, the gateway also registers `research.publish_report`. A plan can pass the completed evidence dossier and model synthesis step IDs to this tool. It verifies that both are completed declared dependencies and that report citations resolve to the dossier's source IDs, then packages the report with source titles, HTTPS URLs, retrieval timestamps, model identity and explicit verification limits. The tool requires explicit user approval before it writes a Markdown artifact. The artifact is stored in the authenticated workspace library and downloaded through `GET /artifacts/{artifact_id}/download`. This feature does not independently fact-check source claims and is unavailable when no real model provider is configured.


### Model endpoint transport security
If `TIGER_AI_MODEL_API_KEY` is set, the provider requires an HTTPS endpoint unless the endpoint host is loopback (`localhost`, `127.0.0.1` or `::1`). This prevents sending bearer credentials to a remote provider over unencrypted HTTP. Keyless HTTP remains available for trusted local/self-hosted inference endpoints; remote keyless HTTP is not recommended and should be protected by a private network. A configured endpoint is not proof of connectivity: perform a live inference smoke test before enabling production workflows.


### Provider connectivity status
The authenticated provider-status route performs a bounded reachability probe against the configured model-list endpoint. The probe does not follow redirects, is capped at five seconds, and returns only `reachable` or `unreachable`; no configured endpoint remains `not_checked`. This confirms endpoint reachability only, not successful chat completion, model quality, available quota or production readiness. A real inference smoke test is still required before enabling production workflows.


### Connectivity probe test scope
The connectivity probe is covered by mocked-transport tests for the model-list URL, bearer-header forwarding, redirect rejection and network errors. Backend CI run [48358307515](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48358307515) passed 164 tests. These tests validate adapter behavior, not live endpoint availability or successful model inference.


## Coding workspace tools

The task planner can use the typed `coding.code.search` tool to find matching lines in source-like UTF-8 files already present in the authenticated workspace. Search is bounded to 300 files and 100 matches, skips credential paths, symlinks, generated directories and files larger than 48 KiB, and returns relative paths with line numbers. The existing `workspace.file.read` and `workspace.file.list` tools inspect files; `workspace.file.write` performs workspace-scoped writes only after explicit user approval.

These tools do not yet clone or index a GitHub repository, write to a remote branch, execute shell commands, or run tests in an isolated sandbox. Those are separate Codex Phase 4 release gates. Never treat workspace-local file editing as a completed GitHub coding workflow.


## GitHub repository coding tools

Set `TIGER_AI_GITHUB_ALLOWED_REPOS` to a comma-separated list of exact `owner/name` repositories. Only those repositories are visible to the agent. With this allowlist, `github.repo.inspect` reads the repository tree and discovers `AGENTS.md`/README instructions, and `github.repo.read_file` reads bounded UTF-8 text files. Both are read-only and use the public GitHub API when no token is configured.

To enable remote branch writes, set `TIGER_AI_GITHUB_TOKEN` as a server-side secret with only the required repository Contents read/write permission. Never put it in `.env.example`, prompts, or commits. With a token, the gateway additionally registers approval-gated `github.repo.branch.create` and `github.repo.file.write`. Writes are restricted to `tiger-ai/<current task UUID>`; the service rejects `main`, arbitrary branches, paths containing traversal, credential files and oversized files. The token is never returned by status endpoints or tool results. GitHub OAuth installation, PR opening/review and CI-driven sandbox execution remain future gates; this token-backed integration is not a substitute for a full GitHub App OAuth flow.


## Static code validation

The coding agent exposes `coding.code.validate` for non-executing syntax/config checks of bounded Python, JSON, TOML and XML files in the authenticated workspace. It skips credential paths, symlinks, generated directories and files above 64 KiB. It does not import modules, execute user code, install packages or run arbitrary shell commands. A process/network-isolated test runner is a separate security milestone and is not yet enabled.


## Python symbol navigation

The coding agent exposes `coding.symbols.search` to locate Python classes, functions, async functions and class methods with source line ranges. It uses AST parsing only and does not import or execute project modules. The scan is bounded and excludes sensitive paths, symlinks and generated directories.


### Draft pull requests

When a server-side GitHub token is configured, `github.repo.pull_request.create` is registered as a high-impact tool requiring explicit approval. It can create a **draft** PR only, from the trusted task branch `tiger-ai/<task UUID>` to the repository's default branch. The caller cannot choose another head or base branch, and this tool cannot merge PRs. No live PR creation is enabled until the server token and repository permissions are configured.


### Atomic multi-file patches

When a server-side GitHub token is configured, `github.repo.patch.apply` can apply up to 20 UTF-8 text-file changes (256 KiB combined) as one commit on the current task's `tiger-ai/<task UUID>` branch. It uses the Git Trees/Commits API and updates the branch ref with `force=false`, so a concurrent update is rejected rather than overwritten. Duplicate paths, path traversal, credential files and oversized patches are rejected. This is an approval-gated write tool; no live remote write is enabled without server-side token configuration.


## Opt-in isolated Python test runner

The optional coding.tests.run tool is registered only when both TIGER_AI_SANDBOX_DOCKER_SOCKET and TIGER_AI_SANDBOX_IMAGE are configured. It requires explicit user approval and accepts only a fixed python -m pytest invocation against a Python test file beneath tests/ (or the top-level tests directory); callers cannot provide shell commands, executables or arbitrary command arguments.

Build the sandbox image from the repository root:

    docker build -f backend/sandbox/Dockerfile -t tiger-ai-test-sandbox:1 .

Set the two environment variables to the local Docker Engine Unix socket and prebuilt image tag. The runner creates a disposable workspace snapshot that excludes credential paths, symlinks and generated directories. The container runs as UID 65534 with network mode none, read-only root filesystem and workspace mount, all Linux capabilities dropped, no-new-privileges, 512 MiB memory, 0.5 CPU, 128 PIDs, a 64 MiB no-exec tmpfs and a maximum 120-second timeout. Snapshot limits are 2,000 files, 50 MiB total and 2 MiB per file. Containers are force-removed after execution and logs are bounded.

Deployment warning: access to a Docker Engine socket is highly privileged and can amount to host-level control if the API process is compromised. Never expose the socket over public networking or mount it into an internet-facing service without a restricted socket proxy and a separately hardened host. The backend CI suite passed [197 tests, 9 warnings](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48394448158), including mock Docker API, approval, secret-filtering and timeout-cleanup coverage. Real Docker Engine integration remains pending. The current Render deployment has no Docker socket or sandbox image configured; therefore this capability is not available to live tasks yet. Arbitrary shell execution remains disabled.
