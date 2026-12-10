import pytest
from pydantic import ValidationError

from tiger_cloud.sandbox_policy import SandboxPolicy


IMAGE = "registry.example.invalid/tiger/build@sha256:" + ("a" * 64)


def test_default_sandbox_policy_is_restrictive():
    policy = SandboxPolicy(image=IMAGE)
    requirements = policy.runtime_requirements()

    assert requirements["runtime"] == "runsc"
    assert requirements["network"] == "none"
    assert requirements["read_only_root"] is True
    assert requirements["no_new_privileges"] is True
    assert requirements["drop_all_capabilities"] is True
    assert requirements["host_mounts"] == []
    assert requirements["memory_bytes"] == 2048 * 1024 * 1024


@pytest.mark.parametrize("image", [
    "registry.example.invalid/tiger/build:latest",
    "registry.example.invalid/tiger/build@sha256:abcd",
    "registry.example.invalid/tiger/build@sha256:" + ("z" * 64),
])
def test_sandbox_rejects_mutable_or_invalid_image_digest(image):
    with pytest.raises(ValidationError):
        SandboxPolicy(image=image)


def test_sandbox_rejects_host_mounts():
    with pytest.raises(ValidationError, match="host mounts"):
        SandboxPolicy(image=IMAGE, host_mounts=("/var/run/docker.sock:/var/run/docker.sock",))


@pytest.mark.parametrize("environment", [
    {"DOCKER_HOST": "unix:///var/run/docker.sock"},
    {"CONTAINER_HOST": "tcp://127.0.0.1:2375"},
    {"KUBECONFIG": "/root/.kube/config"},
])
def test_sandbox_rejects_host_container_control_credentials(environment):
    with pytest.raises(ValidationError, match="environment"):
        SandboxPolicy(image=IMAGE, environment=environment)


def test_sandbox_rejects_privileged_or_networked_policy_overrides():
    with pytest.raises(ValidationError):
        SandboxPolicy(image=IMAGE, network="bridge")
    with pytest.raises(ValidationError):
        SandboxPolicy(image=IMAGE, read_only_root=False)
    with pytest.raises(ValidationError):
        SandboxPolicy(image=IMAGE, no_new_privileges=False)


@pytest.mark.parametrize("field,value", [
    ("memory_mb", 128),
    ("cpu_millis", 50),
    ("pids_limit", 4),
    ("disk_mb", 64),
    ("timeout_seconds", 5),
    ("uid", 0),
])
def test_sandbox_rejects_unsafe_resource_limits(field, value):
    with pytest.raises(ValidationError):
        SandboxPolicy(image=IMAGE, **{field: value})


def test_sandbox_rejects_unknown_policy_fields():
    with pytest.raises(ValidationError):
        SandboxPolicy(image=IMAGE, privileged=True)
