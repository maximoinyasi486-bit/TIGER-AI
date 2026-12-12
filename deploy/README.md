# TIGER AI backend + Ollama deployment

This stack runs the FastAPI backend and a self-hosted Ollama model on a **separate Linux host/server**. It is not intended to run on the user's 4GB Android phone. For a 3B quantized model, use a host with adequate memory (8GB RAM is a practical starting point; more is preferable), free disk space for model weights, and stable power/network.

## 1. Prepare secrets

From the repository root:

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Paste the generated value into `.env` as `TIGER_AI_AUTH_SECRET`. Keep `.env` private; it is ignored by Git. Never paste the secret into chat or commit it.

## 2. Start services

Install Docker Engine and the Docker Compose plugin, then run:

```bash
docker compose up -d --build
docker compose exec ollama ollama pull qwen2.5:3b
```

The API is bound to host loopback at `127.0.0.1:8000`. Ollama is reachable only inside the Compose network and is not published on a public host port. The SQLite database and model weights persist in named volumes.

Check backend health:

```bash
curl --fail http://127.0.0.1:8000/health
docker compose logs --tail=100 api ollama
```

Check model availability inside Ollama:

```bash
docker compose exec ollama ollama list
```

## 3. Publish securely for the Android app

Put a trusted HTTPS reverse proxy (for example, Caddy or Nginx with a valid TLS certificate) in front of `127.0.0.1:8000`. Point the Android app at that HTTPS origin. Do not expose port 8000 or Ollama port 11434 directly to the public internet. Configure firewall rules to allow only HTTPS to the reverse proxy.

The API uses bearer-token authentication. Create an account through the dashboard/API after the HTTPS endpoint is available. Protect account creation and the service with rate limits and monitoring before public production use.

## 4. Verify real inference

The provider-status endpoint is authenticated. After signing in, call `GET /system/providers/status` with the bearer token and confirm model connectivity is `reachable`. Then create a small planning task and confirm it completes using the configured model. A successful model-list probe alone does **not** prove chat inference.

## 5. Resource and operational limits

- The Android 4GB phone is a client only; it does not host Ollama.
- The included Compose stack is a single-host deployment baseline, not a hardened multi-tenant SaaS deployment.
- SQLite and the in-process worker are single-process only. Do not scale API replicas with this database/worker design.
- Back up the `tiger_ai_data` and `ollama_models` volumes.
- Research tools remain disabled unless a separately controlled HTTPS egress proxy and exact domain allowlist are configured. Do not use an unknown/open proxy.
- No cloud server, DNS name, TLS certificate, account or provider has been provisioned by this repository change. Those require an actual host/domain and the owner's credentials.
