from tiger_cloud.host_preflight import evaluate_host_facts


def test_host_preflight_accepts_measured_ram_disk_and_optional_cpu_host():
    facts = {
        "ram_available_mb": 12000,
        "cgroup_memory_limit_mb": 10000,
        "model_disk_free_gb": 80.0,
        "gpus": [],
    }
    assert evaluate_host_facts(facts, min_ram_mb=8192, min_disk_gb=50) == []


def test_host_preflight_uses_lower_of_host_and_container_memory():
    facts = {
        "ram_available_mb": 32000,
        "cgroup_memory_limit_mb": 4096,
        "model_disk_free_gb": 100.0,
        "gpus": [],
    }
    assert evaluate_host_facts(facts, min_ram_mb=8192, min_disk_gb=20) == [
        "available RAM budget 4096 MB is below required 8192 MB"
    ]


def test_host_preflight_rejects_unknown_memory_and_disk_measurements():
    facts = {"ram_available_mb": None, "cgroup_memory_limit_mb": None, "model_disk_free_gb": None, "gpus": []}
    errors = evaluate_host_facts(facts, min_ram_mb=4096, min_disk_gb=20)
    assert "could not measure available RAM or container memory limit" in errors
    assert "could not measure free model-disk capacity" in errors


def test_host_preflight_enforces_gpu_only_when_model_requires_it():
    facts = {
        "ram_available_mb": 16000,
        "cgroup_memory_limit_mb": 16000,
        "model_disk_free_gb": 100.0,
        "gpus": [],
    }
    assert evaluate_host_facts(facts, min_ram_mb=8000, min_disk_gb=40) == []
    assert evaluate_host_facts(facts, min_ram_mb=8000, min_disk_gb=40, require_gpu=True) == [
        "a supported NVIDIA GPU was required but none was detected"
    ]


def test_host_preflight_fails_when_disk_is_too_small():
    facts = {
        "ram_available_mb": 16000,
        "cgroup_memory_limit_mb": 16000,
        "model_disk_free_gb": 10.0,
        "gpus": [],
    }
    assert evaluate_host_facts(facts, min_ram_mb=8000, min_disk_gb=40) == [
        "free model disk 10.0 GB is below required 40 GB"
    ]
