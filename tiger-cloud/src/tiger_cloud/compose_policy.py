"""Fail-closed policy checks for the isolated model-runtime Compose config."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any


def validate_compose_policy(config: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    services = config.get("services")
    if not isinstance(services, dict):
        return ["services must be an object"]
    api = services.get("api")
    runtime = services.get("model-runtime")
    if not isinstance(api, dict) or not isinstance(runtime, dict):
        return ["compose must define api and model-runtime services"]

    image = runtime.get("image", "")
    if not isinstance(image, str) or not re.search(r"@sha256:[0-9a-f]{64}$", image):
        errors.append("model-runtime image must be pinned to an immutable sha256 digest")

    if runtime.get("ports"):
        errors.append("model-runtime must not publish host ports")
    exposed = {str(port).split("/")[0] for port in runtime.get("expose", [])}
    if "11434" not in exposed:
        errors.append("model-runtime must expose Ollama only on the private service network")

    api_ports = api.get("ports", [])
    if not any(
        isinstance(port, dict)
        and str(port.get("target")) == "8001"
        and port.get("host_ip") == "127.0.0.1"
        for port in api_ports
    ):
        errors.append("api port 8001 must bind to host loopback only")

    def mount(service: dict[str, Any], target: str) -> dict[str, Any] | None:
        for item in service.get("volumes", []):
            if isinstance(item, dict) and item.get("target") == target:
                return item
        return None

    api_environment = api.get("environment", {})
    persistent_required = (
        isinstance(api_environment, dict)
        and str(api_environment.get("TIGER_CLOUD_REQUIRE_PERSISTENT_MODEL_STORAGE", "")).lower() == "true"
    )
    if not persistent_required:
        errors.append("api must fail closed unless model artifacts use a persistent volume")

    artifact_target = "/var/lib/tiger-cloud/models"
    api_artifacts = mount(api, artifact_target)
    runtime_artifacts = mount(runtime, artifact_target)
    if api_artifacts is None or api_artifacts.get("read_only", False):
        errors.append("api must have a writable model-artifact volume")
    if runtime_artifacts is None or runtime_artifacts.get("read_only") is not True:
        errors.append("model-runtime must mount model artifacts read-only")
    if not mount(runtime, "/root/.ollama"):
        errors.append("model-runtime must use a persistent Ollama model volume")

    if api.get("read_only") is not True:
        errors.append("api root filesystem must be read-only")
    if "no-new-privileges:true" not in api.get("security_opt", []):
        errors.append("api must enable no-new-privileges")
    if "no-new-privileges:true" not in runtime.get("security_opt", []):
        errors.append("model-runtime must enable no-new-privileges")
    if not runtime.get("mem_limit"):
        errors.append("model-runtime must have an explicit memory limit")
    if not runtime.get("cpus"):
        errors.append("model-runtime must have an explicit CPU limit")
    if not isinstance(runtime.get("pids_limit"), int) or runtime["pids_limit"] < 1:
        errors.append("model-runtime must have a positive pids limit")
    return errors


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: python -m tiger_cloud.compose_policy <compose-config.json>", file=sys.stderr)
        return 2
    try:
        config = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"cannot read rendered Compose config: {exc}", file=sys.stderr)
        return 2
    errors = validate_compose_policy(config)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("isolated model-runtime Compose security policy: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
