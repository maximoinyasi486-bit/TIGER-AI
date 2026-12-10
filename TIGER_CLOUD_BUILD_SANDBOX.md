# TIGER CLOUD isolated build sandbox contract

Status: policy and validation code only. No build sandbox is currently launched by TIGER CLOUD, and no untrusted repository code is executed by the deployment worker. This document is not evidence of a provisioned gVisor or Kata host.

## Mandatory boundary

A future build executor must run as a separate service/account from the public FastAPI process. It must use a dedicated sandbox manager with gVisor (runsc) or Kata Containers, and must never mount the public API's Docker/container socket, host filesystem, cloud credentials, Kubernetes credentials, or tenant secrets.

The policy in tiger_cloud.sandbox_policy.SandboxPolicy is fail-closed:
- Immutable OCI image reference pinned by a 64-character SHA-256 digest.
- Non-root UID; read-only root filesystem; no-new-privileges.
- Drop all Linux capabilities and apply the runtime default seccomp profile.
- No network namespace connectivity (network=none) by default.
- Bounded memory, CPU, PIDs, disk and wall-clock timeout.
- Ephemeral workspace; no host mounts.
- Reject environment variables that expose host container or Kubernetes control.

## Required executor behavior before DEP-04 can pass

1. Verify the selected runtime is installed, configured and actually active.
2. Create a fresh disposable workspace and sandbox per job; never reuse tenant state.
3. Fetch source using a narrowly scoped, short-lived credential broker. Do not put credentials in the build environment or image layers.
4. Enforce cgroup v2 memory/CPU/PID limits, filesystem quota and hard timeout.
5. Deny outbound network by default. If dependency fetching is required, use a separate allowlisted proxy with DNS/IP rebinding protections and byte/time limits.
6. Capture bounded stdout/stderr, exit code, artifact digest and provenance.
7. Destroy sandbox and workspace in a finally path, including cancellation and worker crash recovery. Reconcile leaked sandboxes after restart.
8. Promote only immutable, scanned artifacts; never launch a mutable latest tag.
9. Verify isolation with hostile build tests: fork bomb, memory exhaustion, filesystem escape, metadata-service access, DNS rebinding, credential search, daemon-socket access and cross-tenant artifact access.

## Explicit non-claims

- The policy module does not call Docker, containerd, runsc or Kata.
- CI validation proves policy behavior, not kernel/runtime isolation.
- DeploymentWorker is a queue-processing contract, not a running daemon.
- A live build executor remains blocked until a dedicated sandbox host and independent security tests are available.


## Queue worker supervision

`DeploymentWorker.serve(stop_event, idle_interval_seconds=...)` now provides bounded polling, retry after queue errors, and cooperative graceful shutdown for an injected worker instance. Lease renewal remains active while a job executor runs. This is a reusable service loop, not a configured process entrypoint: a trusted supervisor must still construct the tenant-scoped repository and inject a reviewed sandbox executor. The current module entrypoint intentionally exits rather than loading arbitrary executor modules.


## Artifact attestation key lifecycle

The ArtifactKeyring supports versioned HMAC keys. A trusted control-plane integration injects the key set and active key ID from a secret manager or KMS-backed service. Signing uses only the active key; verification accepts retained historical key IDs so rotation does not invalidate existing artifacts. Retire an old key only after the retention window and after dependent attestations have been expired or re-signed.

This is a keyring interface and rotation behavior, not a deployed secret-manager integration. Do not put signing keys in tenant job payloads, repository files, container build arguments, dashboard storage, or ordinary application logs. Production acceptance still requires managed secret storage, access audit, rotation rehearsal, backup/recovery policy, and separation between builder and API identities.


## Secret-provider integration boundary

`ArtifactKeyProvider` is the narrow injection contract for a trusted control-plane secret manager or KMS adapter. `ArtifactKeyring.from_provider()` fails closed if the provider is missing, returns no keys, omits the active key, or supplies invalid key material. The provider must expose only retained verification keys and the active signing key to the signing service; it must not expose them to tenant jobs. No cloud-vendor SDK, credentials, or live KMS connection is configured by this interface alone. Production status remains blocked until a real provider is deployed and its access, rotation, audit and recovery behavior is exercised.
