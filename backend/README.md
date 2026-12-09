# TIGER AI Backend

## Requirements
- Python 3.11 or newer
- pip

## Install
```bash
python -m venv .venv
. .venv/bin/activate
pip install -r backend/requirements-dev.txt
```

On Windows, activate with `.venv\\Scripts\\activate`.

## Run API
From the repository root:

```bash
uvicorn app.main:app --app-dir backend --reload
```

Health check: `http://127.0.0.1:8000/health`

Interactive API docs: `http://127.0.0.1:8000/docs`

## Run tests
From the repository root:

```bash
pytest backend/tests
```

The health endpoint is the only implemented API at this checkpoint. No agent execution or model integration is claimed yet.


## Model provider configuration (optional)

TIGER AI includes an OpenAI-compatible chat-completions adapter. It can connect to a self-hosted Ollama server or another compatible endpoint. The adapter is not enabled merely by installing TIGER AI; configure an endpoint and model explicitly.

Example for an Ollama server on the same machine as the backend:

```bash
export TIGER_AI_MODEL_BASE_URL="http://127.0.0.1:11434/v1"
export TIGER_AI_MODEL_NAME="qwen2.5:3b"
# Optional for providers that require authentication:
# export TIGER_AI_MODEL_API_KEY="..."
```

For a remote Ollama host, use its reachable private address and protect the connection with a firewall or private network tunnel. Do not expose an unauthenticated model server directly to the public internet. The Android device with 4GB RAM should remain a dashboard client; run inference on a suitable remote/self-hosted machine. Ollama and other free options still require compute, storage and electricity, and free hosted quotas are not guaranteed.

The adapter's CI tests use a mocked HTTP transport. They verify request formatting and failure handling, not live provider connectivity. Set a real endpoint/model and perform a live inference smoke test before marking the provider integration complete.
