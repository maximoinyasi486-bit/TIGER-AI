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
export TIGER_AI_RESEARCH_PROXY_TOKEN="GENERATE-A-RANDOM-32-CHARACTER-OR-LONGER-TOKEN"
```

This repository now includes an independently runnable TLS CONNECT proxy: `python -m backend.app.egress_proxy`. Configure it with `TIGER_EGRESS_LISTEN` (default `0.0.0.0:8443`), `TIGER_EGRESS_TLS_CERT`, `TIGER_EGRESS_TLS_KEY`, `TIGER_EGRESS_ALLOWED_HOSTS`, and `TIGER_EGRESS_AUTH_TOKEN` (32 characters minimum). The application and proxy must use the same token. Keep the proxy listener on a private network/firewall and allow only the API workload to reach it. Issue a certificate trusted by the API for the proxy DNS name. Run it as a separate supervised service/container with a read-only certificate mount, non-root identity, outbound firewall policy, resource limits and monitored certificate rotation; this code does not provision or deploy infrastructure.

The proxy accepts authenticated CONNECT requests only on port 443. It resolves each hostname for every new connection, rejects the entire DNS answer set if any IPv4/IPv6 answer is non-global, and connects to a validated sockaddr directly (no second hostname lookup). The destination TLS handshake remains inside the tunnel, so the HTTP client validates the original hostname and certificate. The proxy enforces exact hostnames and logs only generic event/component fields. CONNECT tunnels are capped at 64 concurrent connections, 10-second DNS/connect timeout, 60-second idle read timeout and 2 MiB per direction. The application additionally caps HTTP bodies at 512 KiB, rejects redirects, and disables environment proxy inheritance. Each followed redirect through an HTTP client would require another CONNECT and pass the proxy policy; TIGER AI itself refuses redirects.

Use a proxy you control or have independently vetted. **The proxy is a mandatory security boundary.** The included implementation provides the controls above; production use still requires independent review, a trusted certificate, private listener access and network-level egress restrictions. The API must not be granted an alternate direct Internet path if policy requires proxy-only access. A proxy configuration string alone is not proof that deployment is correct.

Local CONNECT integration test status (2026-12-11): OpenSSL CLI 3.6.5 generated temporary test CAs and SAN-bearing server certificates without importing `cryptography.x509`. The local HTTPS CONNECT proxy and origin integration verifies trusted success, untrusted-chain rejection, wrong-hostname rejection, proxy bearer authentication, allowlist denial, and configured proxy use despite hostile environment proxy variables. Resolver tests verify full-answer-set rejection and connection to the validated socket address; connection setup and active-tunnel cancellation cleanup plus tunnel byte/idle limits are tested locally. The focused proxy/research/browser suite passed 73 tests with no skips. The full backend suite passed 285 tests, with 1 PostgreSQL integration test skipped because `TIGER_TEST_POSTGRES_URL` is unset (9 warnings). External deployment, firewall/network isolation, production DNS behavior, concurrency saturation/shutdown under deployment, live research/provider inference, and semantic citation correctness remain unverified.

The fetcher accepts only HTML and UTF-8 plain text, rejects redirects, applies a 15-second timeout, caps response bytes at 512 KiB and extracted text at 12,000 characters, and returns source URL/title, retrieval time, citation ID and SHA-256 hash. To fit the 64 KiB durable checkpoint limit, tool outputs are excerpted: 3,500 characters for a single page, 1,400 characters per collected source and 1,200 characters per dossier source; SHA-256 still identifies the full extracted text. Page text is explicitly marked untrusted; scripts are never executed. The dossier compiles cited source excerpts. Optional model-backed synthesis is available only with an explicitly configured provider and is not independent fact verification. Search results are filtered to exact allowlisted HTTPS hostnames, and result URLs are revalidated before fetching. The supervisor passes prior outputs only to contextual tools and prunes consumed dependency results before checkpointing. Browser automation and final report/artifact packaging remain incomplete. Deterministic proxy tests verify local policy logic only; no live proxy deployment or network security has been externally verified.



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
- Authentication now includes authenticated email verification and per-account issuance throttling. Account recovery, broader login abuse controls, refresh-token rotation and independent security review remain open.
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



### Email verification and TIGER CLOUD access

Authenticated clients request verification with `POST /auth/email/verification-request`; confirmation uses `POST /auth/email/confirm` with `{ "token": "…" }`. Tokens are generated with `secrets`, stored only as SHA-256 hashes, expire after 30 minutes by default (`TIGER_AI_EMAIL_VERIFICATION_TTL_SECONDS`, bounded to 5–120 minutes), are single-use, and older outstanding tokens are revoked on reissue. A one-minute per-account request cooldown is enforced in the account database. The confirmation endpoint requires the same authenticated account that requested the message. Changing an account email requires its current password and clears verification/revokes pending tokens.

SMTP is optional. Configure `TIGER_AI_SMTP_HOST`, `TIGER_AI_SMTP_PORT`, `TIGER_AI_SMTP_FROM`, and, when required by the provider, `TIGER_AI_SMTP_USERNAME` and `TIGER_AI_SMTP_PASSWORD`. Gmail uses `smtp.gmail.com`, port `587` with STARTTLS (default), or port `465` with `TIGER_AI_SMTP_USE_SSL=true`; Gmail requires an app password when 2-Step Verification is enabled. Set `TIGER_AI_PUBLIC_BASE_URL` to the externally reachable dashboard origin so links target the right site. Secrets are read only from environment variables and are never returned or logged. If SMTP is absent or fails, the authenticated API and dashboard report that state; no delivery is claimed.

Only the persisted account email `maximoinyasi486@gmail.com` with successful email verification receives server-derived `developer_access` and user-facing TIGER CLOUD access. Other accounts retain TIGER AI functionality and receive HTTP 403 from Cloud APIs. Cloud worker routes continue to use their separate worker-token authentication. The dashboard puts confirmation tokens in the URL fragment, removes the fragment from browser history before submitting, and does not persist tokens in browser storage. Browser/device rendering and live Gmail delivery have not been verified here.

### Separate proxy deployment and live verification — 2026-12-11

`Egress.Dockerfile` builds a separate non-root proxy container. `compose.yaml` connects the API to the proxy by the Compose service name on the private Compose network and does not publish the proxy port. Generate a random proxy token (for example, `python -c 'import secrets; print(secrets.token_urlsafe(48))'`) and set the same value in the API and proxy environment. Configure the identical exact hostname allowlist on both. Store `egress.crt`, `egress.key` and `egress-ca.crt` under the local `secrets/` directory; the proxy certificate needs `egress-proxy` in its SAN. The API and the proxy TLS health check trust that CA. The config imposes CPU/memory bounds, 32 Compose tunnels by default, idle timeout, and the proxy's directional byte limit. SIGINT/SIGTERM closes the listener and drains active handlers for up to 30 seconds before cancellation. No secret material belongs in Git.

Token rotation is a coordinated two-service change: generate a new value in a secret manager, update both service settings to the exact same value, restart the proxy and API in a short maintenance window, then verify an authenticated proxy request. The proxy accepts one active token, so the old token stops working when the proxy restarts. Never put tokens in source, command arguments, logs, or verification output. The live check reads `TIGER_EGRESS_VERIFY_TOKEN` from its process environment.

Compose networking provides private service discovery and no external proxy listener, but does not restrict the API container's own outbound network. If policy requires proxy-only Internet egress, add and verify host/network firewall rules that deny backend direct Internet connections while permitting required private service traffic. Application-level proxy routing is not external firewall isolation.

Render services in one workspace and region can use private service networking, so a web API can call a private proxy using its internal service address. This does not restrict the API's outbound Internet access. Render does not document a per-service outbound firewall control; private networking and inbound IP rules do not provide that guarantee. The `starter` plans in `render.yaml` are service plan selections, not a free deployment plan; costs and quotas depend on Render's current terms. The manifest has not been applied or validated in a Render workspace.

Before deploying, manually provision these Render Secret Files on the named service. Render mounts each at `/etc/secrets/<filename>`:

| Service | Secret File name | Required mounted path | Contents |
| --- | --- | --- | --- |
| `tiger-ai-api` | `egress-ca.crt` | `/etc/secrets/egress-ca.crt` | CA certificate that verifies the proxy's TLS certificate |
| `tiger-ai-egress-proxy` | `egress.crt` | `/etc/secrets/egress.crt` | Proxy TLS certificate and any required chain |
| `tiger-ai-egress-proxy` | `egress.key` | `/etc/secrets/egress.key` | Private key matching `egress.crt` |
| `tiger-ai-egress-proxy` | `egress-ca.crt` | `/etc/secrets/egress-ca.crt` | CA bundle used by the proxy's TLS health check |

The proxy certificate SAN must contain the exact DNS hostname configured in `TIGER_AI_RESEARCH_PROXY_URL` (the internal proxy service hostname when using private networking). The API CA path is `/etc/secrets/egress-ca.crt`; the proxy cert/key paths are `/etc/secrets/egress.crt` and `/etc/secrets/egress.key`, and its `SSL_CERT_FILE` is `/etc/secrets/egress-ca.crt`. Provision the files manually for each service; `render.yaml` cannot carry their contents.

`python backend/scripts/verify_live_egress.py --help` validates the opt-in verification interface without contacting a service. Live execution requires `TIGER_EGRESS_VERIFY_TOKEN` in the environment, proxy URL, exact hostname allowlist, public allowed HTTPS URL, and a known redirecting URL on that allowlist. Never pass the token on a command line. The check verifies HTTPS, denial for the fixed reserved `.invalid` hostname, invalid-auth rejection, and non-following of a 3xx response. It resolves candidate public destination hostnames first and rejects any non-global answer. JSON output includes DNS addresses, status/outcome, and `external_firewall_verified: false`; it never prints the token or response bodies. No deployment credentials are available here, so live proxy verification remains pending.

Separate evidence gates: local tests cover implementation behavior; live external verification has not run; deployment/private networking/firewall verification has not run; provider inference has not run. A real bounded research-to-artifact task still needs an actual allowlisted source, deployed trusted proxy, configured compatible model endpoint and successful chat completion, plus retained task/event/dossier/report artifact evidence and user approval. No live model response is fabricated or replaced with a mock.

Final local validation for this audit: focused proxy/research/browser **80 passed, 5 warnings**; full backend **292 passed, 1 skipped, 9 warnings** (PostgreSQL integration skipped because `TIGER_TEST_POSTGRES_URL` is unset). `pip check`, `compileall`, blueprint JSON validation, script help, Compose YAML parse and `git diff --check` passed.

#### Deployment configuration correction — local verification (2026-12-11)
The Compose CA secret target is explicitly `/run/secrets/egress-ca.crt` for both API and proxy, and API/proxy CA environment paths match. Render's manually provisioned files and paths are listed above, including the proxy health-check CA; the proxy certificate SAN must match the API's configured proxy hostname. The live verifier accepts its token only through `TIGER_EGRESS_VERIFY_TOKEN`; its CLI rejects `--token` without echoing unknown values. Docker-free deployment/CLI tests passed **8 tests**. Focused proxy/research/browser plus deployment tests passed **88 tests, 5 warnings**. The full backend suite passed **300 tests, 1 skipped, 9 warnings** (PostgreSQL integration skipped because `TIGER_TEST_POSTGRES_URL` is unset). `pip check`, `compileall`, blueprint JSON, Compose/Render YAML parsing, verifier `--help`, and `git diff --check` passed. Docker is unavailable, so no image build or Compose runtime test was run. Live deployment, firewall behavior, and external research remain unverified; Phase 3 remains in progress.
