from datetime import datetime, timezone
import json
from urllib.error import URLError

from tiger_cloud import host_agent
from tiger_cloud.host_capacity import HostCapacityReport


def sample_report():
    return HostCapacityReport(
        node_id="gpu-node-01", observed_at=datetime.now(timezone.utc),
        cpu_count=8, ram_total_mb=32768, ram_available_mb=24000,
        disk_total_gb=500, disk_free_gb=400,
        gpus=[{"name": "NVIDIA Test", "vram_total_mb": 16384, "vram_free_mb": 14000}],
        gpu_runtime="cuda", runtime_ready=True,
    )


def test_runtime_probe_marks_ready_only_after_http_200(monkeypatch):
    class Response:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *args): return False
    monkeypatch.setattr(host_agent.urllib.request, "urlopen", lambda *a, **k: Response())
    assert host_agent._runtime_is_ready("http://model-runtime:11434")


def test_runtime_probe_fails_closed(monkeypatch):
    def fail(*args, **kwargs):
        raise URLError("unavailable")
    monkeypatch.setattr(host_agent.urllib.request, "urlopen", fail)
    assert host_agent._runtime_is_ready("http://model-runtime:11434") is False


def test_post_heartbeat_sends_both_credentials_and_measured_report(monkeypatch):
    captured = {}
    class Response:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self): return b'{"accepted": true}'
    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = request.headers
        captured["body"] = json.loads(request.data)
        captured["timeout"] = timeout
        return Response()
    monkeypatch.setattr(host_agent.urllib.request, "urlopen", fake_urlopen)
    host_agent.post_heartbeat(
        sample_report(), api_url="http://api:8001",
        tenant_token="tenant-secret", host_token="host-secret",
    )
    assert captured["url"].endswith("/api/v1/model-hosts/heartbeat")
    assert captured["headers"]["Authorization"] == "Bearer tenant-secret"
    assert captured["headers"]["X-tiger-host-token"] == "host-secret"
    assert captured["body"]["gpus"][0]["vram_total_mb"] == 16384
    assert captured["timeout"] == 10


def test_post_heartbeat_rejects_plaintext_external_api():
    import pytest
    with pytest.raises(ValueError):
        host_agent.post_heartbeat(
            sample_report(), api_url="http://public.example",
            tenant_token="tenant-secret", host_token="host-secret",
        )
