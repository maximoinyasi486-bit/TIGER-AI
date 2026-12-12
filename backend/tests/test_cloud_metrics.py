from backend.app import cloud_metrics


def test_unavailable_system_uptime_is_not_misreported(monkeypatch):
    monkeypatch.setattr(cloud_metrics, "_system_uptime", lambda: None)

    metrics = cloud_metrics.host_metrics()

    assert metrics["uptime_seconds"] == 0
    assert metrics["uptime_scope"] == "not_available"
    assert metrics["api_process_uptime_seconds"] >= 0


def test_system_uptime_is_reported_with_correct_scope(monkeypatch):
    monkeypatch.setattr(cloud_metrics, "_system_uptime", lambda: 12345)

    metrics = cloud_metrics.host_metrics()

    assert metrics["uptime_seconds"] == 12345
    assert metrics["uptime_scope"] == "system_since_boot"


def test_cpu_metrics_report_unavailable_when_proc_stat_is_blocked(monkeypatch):
    def blocked_read_text(self, *args, **kwargs):
        if str(self) == "/proc/stat":
            raise PermissionError("Android restricts /proc/stat")
        raise AssertionError("Unexpected file access")

    monkeypatch.setattr(cloud_metrics.Path, "read_text", blocked_read_text)

    metrics = cloud_metrics._cpu_metrics()

    assert metrics["utilization_percent"] is None
    assert metrics["utilization_status"] == "not_available"
