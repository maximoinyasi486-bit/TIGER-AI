# TIGER CLOUD model runtime isolation

## Required topology

Run the control-plane API and the model server as separate processes, preferably
separate containers or separate hosts. The API talks to the model server only
through a private network endpoint configured with `TIGER_CLOUD_OLLAMA_URL`.
Do not run model weights or inference inside the FastAPI process.

The model server must not publish its inference port to the public interface.
Allow inbound inference traffic only from the API service/network. Keep the
control-plane API and model runtime on separate resource budgets so model
loading, generation, or out-of-memory failures cannot directly take down the
control plane.

## Container/host controls

- Use a dedicated model-serving image pinned to an explicit version or digest;
  do not deploy a floating `:latest` tag in production.
- Run the model server as a non-root user where the selected runtime supports it.
- Give it a dedicated persistent model directory; do not mount the host root,
  Docker socket, API source tree, or API secrets into the model container.
- Apply explicit CPU, RAM and (when applicable) GPU limits at the orchestrator.
  Set limits from measured model requirements, not guessed plan sizes.
- Restrict egress to approved model artifact sources during acquisition. Runtime
  inference should not need arbitrary internet access.
- Keep credentials in the platform secret store and never in model manifests,
  logs, image layers, or this repository.
- Use TLS and service authentication when the model server crosses a host or
  network trust boundary. A private URL alone is not authentication.
- Treat prompts and generated output as untrusted data. Never give the model
  server direct access to the control-plane database or repository credentials.

## Readiness verification

The authenticated `GET /api/v1/models/probe` endpoint checks the configured
private Ollama process via `/api/tags`. It returns only readiness, installed
model names and the adapter's supported API operations; it never returns the
runtime URL or raw upstream error details. A successful probe proves network
reachability and model inventory only. It does **not** prove that a model can
load, that its advertised coding capability is accurate, or that generation
quality/performance is acceptable. Those require a controlled inference smoke
test and measured RAM, disk, cold-start and tokens/second results.

## Current status

The code provides the authenticated probe and a provider-neutral runtime
boundary. A production-isolated model host, enforced resource limits, service
authentication across hosts, and a real model smoke test remain deployment
gates. No model host is provisioned by this change.

## Compose deployment template

A resource-bounded, private-network Compose topology is provided in
`compose.isolated-model-runtime.yaml`. It keeps port 11434 unpublished,
binds the API to loopback for a host reverse proxy, runs the API as its
non-root image user, and gives the model server explicit CPU/RAM limits.
The model image must be supplied as a verified immutable digest through
`OLLAMA_IMAGE`; CPU and memory limits must be measured and supplied through
`OLLAMA_CPU_LIMIT` and `OLLAMA_MEMORY_LIMIT`. PostgreSQL and tenant tokens
are external prerequisites and must be supplied through secret management.

This file is a deployment template, not evidence of a running host. Validate
the chosen image digest, hardware compatibility, limits, database reachability,
and an inference smoke test on the target host before declaring production
readiness. Do not expose the model-runtime port through a load balancer.

The artifact cache enforces both a global disk ceiling and a separate per-tenant
ceiling. Configure `TIGER_CLOUD_MODEL_CACHE_MAX_BYTES` for the whole cache and
`TIGER_CLOUD_MODEL_CACHE_TENANT_MAX_BYTES` for each tenant; the tenant limit
cannot exceed the global limit. The Compose template defaults these to 20 GiB
globally and 10 GiB per tenant, and deployments should size them to the actual
persistent volume.

## Verified tenant model activation

The API and Ollama runtime share the artifact volume at different mount
permissions: the API writes tenant-owned artifacts and the model server sees
the volume read-only. `POST /api/v1/models/{model_id}/activate` is restricted
to the authenticated tenant's registry entry, currently supports Ollama GGUF
manifests, re-hashes the tenant artifact immediately before activation, and
asks the private runtime to create a deterministic tenant-specific model name.
The registry is marked ready only after the runtime confirms model creation.
Generate/stream reject registrations that have not completed this activation
step and also confirm the model is present in the private runtime.

This is a controlled activation path, not proof that a model has been
downloaded from a live upstream source or that its quality/performance has
been evaluated. Runtime memory is still a shared host resource; production
deployment must enforce measured limits and monitor concurrent model loads.

## Model hardware budget gate

Model activation fails closed unless `TIGER_CLOUD_MODEL_HOST_RAM_MB` is set
to a measured RAM budget for the isolated model server. If a manifest declares
a RAM or VRAM requirement above the configured budget, activation is rejected
before any model is imported. Configure `TIGER_CLOUD_MODEL_HOST_VRAM_MB` to
the measured available VRAM (default 0 for CPU-only hosts). These are operator
inputs, not estimates generated by the API; they must reflect the actual
container/host limits with suitable headroom.
