from datetime import timezone
from pathlib import Path

from tiger_cloud import host_agent


def test_collect_host_report_uses_measured_capacity_and_fails_closed_on_runtime():
    def memory():
        return 65536, 42000

    def gpus():
        from tiger_cloud.host_capacity import GPUDevice
        return [GPUDevice(name="NVIDIA Test", vram_total_mb=24576, vram_free_mb=22000)], "cuda", "550.1"

    host_agent._memory_mb = memory
    host_agent._gpus = gpus
    report = host_agent.collect_host_report("gpu-node-01", "/tmp/tiger-models")

    assert report.node_id == "gpu-node-01"
    assert report.ram_total_mb == 65536
    assert report.ram_available_mb == 42000
    assert report.gpus[0].vram_free_mb == 22000
    assert report.gpu_runtime == "cuda"
    assert report.driver_version == "550.1"
    assert report.runtime_ready is False
    assert report.observed_at.tzinfo == timezone.utc


def test_collect_host_report_rejects_storage_without_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(host_agent.Path, "exists", lambda self: False)
    monkeypatch.setattr(host_agent.Path, "is_dir", lambda self: False)
    try:
        host_agent.collect_host_report("gpu-node-01", str(tmp_path / "missing"))
    except RuntimeError as exc:
        assert "existing directory ancestor" in str(exc)
    else:
        raise AssertionError("invalid storage path must be rejected")
