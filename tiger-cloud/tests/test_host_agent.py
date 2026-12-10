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


def test_memory_measurement_respects_cgroup_v2_limit(tmp_path):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal:       131072000 kB\\nMemAvailable:    98304000 kB\\n", encoding="ascii")
    (tmp_path / "memory.max").write_text(str(8 * 1024**3), encoding="ascii")
    (tmp_path / "memory.current").write_text(str(3 * 1024**3), encoding="ascii")
    total, available = host_agent._memory_mb(meminfo, tmp_path)
    assert total == 8192
    assert available == 5120


def test_memory_measurement_respects_cgroup_v1_limit(tmp_path):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal:       131072000 kB\\nMemAvailable:    98304000 kB\\n", encoding="ascii")
    memory = tmp_path / "memory"
    memory.mkdir()
    (memory / "memory.limit_in_bytes").write_text(str(6 * 1024**3), encoding="ascii")
    (memory / "memory.usage_in_bytes").write_text(str(2 * 1024**3), encoding="ascii")
    total, available = host_agent._memory_mb(meminfo, tmp_path)
    assert total == 6144
    assert available == 4096


def test_cpu_count_respects_cgroup_v2_quota_and_cpuset(tmp_path):
    (tmp_path / "cpu.max").write_text("200000 100000", encoding="ascii")
    (tmp_path / "cpuset.cpus.effective").write_text("0-3", encoding="ascii")
    assert host_agent._cpu_count(tmp_path, host_count=16) == 2


def test_cpu_count_respects_cgroup_v1_quota(tmp_path):
    cpu = tmp_path / "cpu"
    cpu.mkdir()
    (cpu / "cpu.cfs_quota_us").write_text("150000", encoding="ascii")
    (cpu / "cpu.cfs_period_us").write_text("100000", encoding="ascii")
    assert host_agent._cpu_count(tmp_path, host_count=16) == 1
