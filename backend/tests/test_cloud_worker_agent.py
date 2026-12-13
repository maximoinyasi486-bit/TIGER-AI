import json

import pytest

from backend.app import cloud_worker_agent as agent


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


def test_worker_gpu_info_uses_explicit_real_host_inventory(monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_GPU_NAME", "NVIDIA Test GPU")
    monkeypatch.setenv("TIGER_CLOUD_GPU_MEMORY_MB", "16384")
    monkeypatch.setattr(agent.subprocess, "run", lambda *args, **kwargs: pytest.fail("nvidia-smi should not run when explicit inventory is set"))

    assert agent.gpu_info() == {
        "gpu_name": "NVIDIA Test GPU",
        "gpu_memory_mb": 16384,
        "driver": None,
        "runtime": "ollama",
    }


def test_worker_rejects_invalid_gpu_memory(monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_GPU_NAME", "NVIDIA Test GPU")
    monkeypatch.setenv("TIGER_CLOUD_GPU_MEMORY_MB", "0")

    with pytest.raises(RuntimeError, match="greater than zero"):
        agent.gpu_info()


def test_worker_requires_a_real_nonempty_ollama_inference_result(monkeypatch):
    monkeypatch.setattr(agent, "OLLAMA", "http://127.0.0.1:11434")
    monkeypatch.setattr(agent, "urlopen", lambda request, timeout: FakeResponse({"message": {"content": "OK"}}))

    assert agent.ollama_infer("qwen2.5-coder:7b") == "OK"


def test_worker_does_not_report_empty_ollama_inference_as_running(monkeypatch):
    monkeypatch.setattr(agent, "OLLAMA", "http://127.0.0.1:11434")
    monkeypatch.setattr(agent, "urlopen", lambda request, timeout: FakeResponse({"message": {"content": ""}}))

    with pytest.raises(RuntimeError, match="empty response"):
        agent.ollama_infer("qwen2.5-coder:7b")


def test_ollama_runtime_adapter_delegates_to_real_install_and_inference(monkeypatch):
    observed = []
    monkeypatch.setattr(agent, "ollama_pull", lambda model, timeout_seconds: observed.append(("install", model, timeout_seconds)))
    monkeypatch.setattr(agent, "ollama_infer", lambda model, timeout_seconds=None: observed.append(("infer", model, timeout_seconds)) or "verified")
    runtime = agent.OllamaRuntimeAdapter()

    runtime.install_model("qwen2.5:3b", timeout_seconds=120)
    result = runtime.verify_inference("qwen2.5:3b", timeout_seconds=60)

    assert runtime.runtime_id == "ollama"
    assert observed == [("install", "qwen2.5:3b", 120), ("infer", "qwen2.5:3b", 60)]
    assert result == "verified"


def test_worker_status_report_includes_claim_attempt(monkeypatch):
    calls = []
    monkeypatch.setattr(agent, "API", "https://cloud.example.test")
    monkeypatch.setattr(agent, "WORKER_ID", "worker-123")
    monkeypatch.setattr(agent, "TOKEN", "worker-token")
    monkeypatch.setattr(agent, "request", lambda *args, **kwargs: calls.append((args, kwargs)) or {"status": "running"})

    result = agent.update({"deployment_id": "deployment-456", "attempt": 2}, "running")

    assert result == {"status": "running"}
    assert calls[0][0][0] == "https://cloud.example.test/cloud/gpu/workers/worker-123/jobs/deployment-456/status"
    assert calls[0][0][2] == {"status": "running", "attempt": 2, "endpoint": None, "error": None}
