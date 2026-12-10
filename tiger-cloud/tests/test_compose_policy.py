from tiger_cloud.compose_policy import validate_compose_policy


def valid_config():
    return {
        "services": {
            "api": {
                "ports": [{"target": 8001, "published": "8001", "host_ip": "127.0.0.1"}],
                "environment": {"TIGER_CLOUD_REQUIRE_PERSISTENT_MODEL_STORAGE": "true"},
                "volumes": [{"type": "volume", "target": "/var/lib/tiger-cloud/models"}],
                "read_only": True,
                "security_opt": ["no-new-privileges:true"],
            },
            "model-runtime": {
                "image": "ollama/ollama:0.5.7@sha256:" + "a" * 64,
                "ports": [],
                "expose": ["11434"],
                "volumes": [
                    {"type": "volume", "target": "/root/.ollama"},
                    {"type": "volume", "target": "/var/lib/tiger-cloud/models", "read_only": True},
                ],
                "security_opt": ["no-new-privileges:true"],
                "mem_limit": "7g",
                "cpus": 4.0,
                "pids_limit": 512,
            },
        }
    }


def test_valid_isolated_compose_config_passes():
    assert validate_compose_policy(valid_config()) == []


def test_rejects_floating_or_tag_only_runtime_image():
    config = valid_config()
    config["services"]["model-runtime"]["image"] = "ollama/ollama:latest"
    assert "model-runtime image must be pinned to an immutable sha256 digest" in validate_compose_policy(config)


def test_rejects_public_model_runtime_port():
    config = valid_config()
    config["services"]["model-runtime"]["ports"] = [{"target": 11434, "published": "11434", "host_ip": "0.0.0.0"}]
    assert "model-runtime must not publish host ports" in validate_compose_policy(config)


def test_rejects_api_binding_to_public_interface():
    config = valid_config()
    config["services"]["api"]["ports"][0]["host_ip"] = "0.0.0.0"
    assert "api port 8001 must bind to host loopback only" in validate_compose_policy(config)


def test_rejects_writable_model_artifact_mount_in_runtime():
    config = valid_config()
    config["services"]["model-runtime"]["volumes"][1]["read_only"] = False
    assert "model-runtime must mount model artifacts read-only" in validate_compose_policy(config)


def test_rejects_missing_resource_limits():
    config = valid_config()
    config["services"]["model-runtime"].pop("mem_limit")
    config["services"]["model-runtime"].pop("cpus")
    errors = validate_compose_policy(config)
    assert "model-runtime must have an explicit memory limit" in errors
    assert "model-runtime must have an explicit CPU limit" in errors


def test_rejects_privileged_runtime_configuration():
    config = valid_config()
    config["services"]["model-runtime"]["security_opt"] = []
    assert "model-runtime must enable no-new-privileges" in validate_compose_policy(config)


def test_rejects_api_without_persistent_model_storage_requirement():
    config = valid_config()
    config["services"]["api"]["environment"]["TIGER_CLOUD_REQUIRE_PERSISTENT_MODEL_STORAGE"] = "false"
    assert "api must fail closed unless model artifacts use a persistent volume" in validate_compose_policy(config)
