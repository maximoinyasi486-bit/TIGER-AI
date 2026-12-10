# OpenAI-compatible integration with TIGER AI

TIGER CLOUD exposes the subset of the OpenAI API used by TIGER AI's existing
provider router:

- `GET /v1/models` lists only models that belong to the authenticated tenant
  and have completed verified activation.
- `POST /v1/chat/completions` accepts chat messages, max_tokens, temperature
  and streaming requests. The public tenant model ID is mapped to the
  tenant-specific private Ollama model alias.
- Both endpoints require `Authorization: Bearer <tenant-token>`.

## Same-host configuration

When the TIGER AI backend and TIGER CLOUD API share the same host network
namespace, configure the existing TIGER AI backend with:

```dotenv
TIGER_AI_MODEL_BASE_URL=http://127.0.0.1:8001/v1
TIGER_AI_MODEL_NAME=<public-tenant-model-id>
TIGER_AI_MODEL_API_KEY=<tenant-bearer-token>
TIGER_AI_MODEL_TIMEOUT_SECONDS=120
```

The API Compose template binds port 8001 to loopback only. Do not publish that
port directly to the public internet. If the services run on separate hosts or
in separate network namespaces, use a TLS-terminating private ingress and set
the HTTPS base URL; the TIGER AI provider deliberately rejects bearer tokens
over non-loopback plaintext HTTP.

On the TIGER CLOUD side, configure `TIGER_CLOUD_TENANT_TOKENS` through secret
management as a JSON mapping from bearer tokens to tenant IDs. Configure the
measured RAM/VRAM budgets, acquire the model artifact from an approved source,
register it, and call its tenant-scoped activation endpoint before expecting it
to appear in `/v1/models`.

This bridge enables TIGER AI's existing `ModelRouter` and
`ModelBackedPlanner` to use the self-hosted TIGER CLOUD model without an
OpenAI API key. It does not imply a model host has been provisioned or that
live inference has been tested in production.
