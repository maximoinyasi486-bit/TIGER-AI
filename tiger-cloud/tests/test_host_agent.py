from datetime import timezone

from tiger_cloud import host_agent
from tiger_cloud.host_capacity import GPUDevice


def test_collect_host_report_uses_measured_capacity_and_fails_closed_on_runtime(monkeypatch, tmp_path):
    monkeypatch.setattr(host_agent, "_memory_mb", lambda: (65536, 42000))
    monkeypatch.setattr(host_agent, "_gpus", lambda: (
        [GPUDevice(name="NVIDIA Test", vram_total_mb=24576, vram_free_mb=22000)],
        "cuda", "550.1",
    ))
    report = host_agent.collect_host_report("gpu-node-01", str(tmp_path))

    assert report.node_id == "gpu-node-01"
    assert report.ram_total_mb == 65536
    assert report.ram_available_mb == 42000
    assert report.gpus[0].vram_free_mb == 22000
    assert report.gpu_runtime == "cuda"
    assert report.driver_version == "550.1"
    assert report.runtime_ready is False
    assert report.observed_at.tzinfo == timezone.utc


def test_collect_host_report_rejects_storage_path_that_is_a_file(tmp_path):
    storage_file = tmp_path / "not-a-directory"
    storage_file.write_text("not a directory", encoding="utf-8")
    try:
        host_agent.collect_host_report("gpu-node-01", str(storage_file))
    except RuntimeError as exc:
        assert "existing directory ancestor" in str(exc)
    else:
        raise AssertionError("invalid storage path must be rejected")
