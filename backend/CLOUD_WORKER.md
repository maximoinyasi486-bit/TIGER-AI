# TIGER CLOUD GPU worker (Ollama)

This is an opt-in worker for a separate Linux GPU host. The Render web service is
the control plane; it is not itself a GPU. Do not try to run model weights on the
Android dashboard phone.

## 1. Prepare the GPU host

Install NVIDIA drivers (if using NVIDIA), Python 3.11+, and Ollama. Start Ollama
and keep its API private to the worker host:

```bash
ollama serve
```

In another terminal, verify it locally:

```bash
curl http://127.0.0.1:11434/api/tags
```

The worker agent does not install GPU drivers or launch Ollama. It downloads model
weights through the already-running Ollama service. The host must have enough RAM,
VRAM, free disk and network bandwidth for the selected model.

## 2. Register a worker

1. Sign in to the TIGER CLOUD dashboard.
2. Open **GPU & Compute** and register a worker.
3. Copy the one-time worker token immediately. It cannot be retrieved later.
4. Keep the token private; do not paste it into public issue reports or commit it.

## 3. Run the agent

From a clone of this repository on the GPU host:

```bash
export TIGER_CLOUD_API_URL="https://tiger-ai-api-free.onrender.com"
export TIGER_CLOUD_WORKER_ID="WORKER_ID_FROM_DASHBOARD"
export TIGER_CLOUD_WORKER_TOKEN="ONE_TIME_TOKEN_FROM_DASHBOARD"
export OLLAMA_HOST="http://127.0.0.1:11434"
python backend/app/cloud_worker_agent.py
```

The agent sends a heartbeat, claims jobs assigned to its worker, pulls the model
through the Ollama HTTP API, and runs a real non-streaming chat request before
marking the deployment as running. A download alone is not treated as proof that
inference works. Set `TIGER_CLOUD_GPU_NAME` and `TIGER_CLOUD_GPU_MEMORY_MB`
explicitly when auto-detection through `nvidia-smi` is unavailable. The control-
plane URL must use HTTPS. If a separately secured HTTPS inference gateway is
available, set `TIGER_CLOUD_WORKER_PUBLIC_ENDPOINT`; the private loopback Ollama
URL is never published as a client endpoint. The agent currently
supports **Ollama only**. vLLM scheduling is rejected by this agent and must not
be marked as running.

## Security and current limits

- Worker credentials are stored as SHA-256 hashes in the control-plane registry.
- Worker API calls use TLS and bearer authentication. Never expose Ollama's
  unauthenticated API to the public internet.
- The agent only performs a fixed Ollama model-pull operation; it does not execute
  arbitrary shell commands from the cloud.
- A deployment is reported as running only after a real Ollama chat inference
  request returns non-empty output. This smoke test does not establish inference
  quality, throughput, availability or a production SLA.
- Worker registry metadata currently uses SQLite on the API service. On Render's
  ephemeral filesystem, this data can be lost on instance replacement. Attach a
  persistent disk or migrate the control plane to PostgreSQL before production.
- PostgreSQL management, S3 object storage, backups, GPU scheduling across
  multiple workers, and vLLM worker support are not yet implemented.
