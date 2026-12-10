from datetime import datetime, timedelta, timezone

import pytest

from tiger_cloud.scheduler import NodeCapacity, ResourceRequest, select_node


NOW = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)


def node(node_id="node-a", **overrides):
    values = dict(
        node_id=node_id, cpu_cores=32, memory_mb=131072, gpu_count=1,
        gpu_memory_mb=49152, status="online", last_heartbeat=NOW,
    )
    values.update(overrides)
    return NodeCapacity(**values)


def test_scheduler_selects_fresh_node_that_fits_gpu_memory():
    chosen = select_node(
        [node("too-small", gpu_memory_mb=16384), node("gpu-large")],
        ResourceRequest(cpu_cores=8, memory_mb=32768, gpu_count=1, gpu_memory_mb=40000),
        now=NOW,
    )
    assert chosen is not None
    assert chosen.node_id == "gpu-large"


def test_scheduler_rejects_stale_offline_and_draining_nodes():
    nodes = [
        node("stale", last_heartbeat=NOW - timedelta(minutes=5)),
        node("offline", status="offline"),
        node("draining", status="draining"),
    ]
    assert select_node(nodes, ResourceRequest(cpu_cores=1), now=NOW) is None


def test_scheduler_accounts_for_existing_reservations():
    candidate = node("reserved", reserved_cpu_cores=30, reserved_memory_mb=120000)
    assert select_node([candidate], ResourceRequest(cpu_cores=4, memory_mb=20000), now=NOW) is None


def test_scheduler_uses_deterministic_best_fit_then_node_id():
    selected = select_node(
        [node("z-node", cpu_cores=16), node("a-node", cpu_cores=16)],
        ResourceRequest(cpu_cores=8),
        now=NOW,
    )
    assert selected.node_id == "a-node"


def test_scheduler_rejects_invalid_requests_and_naive_clock():
    with pytest.raises(ValueError):
        ResourceRequest(cpu_cores=-1)
    with pytest.raises(ValueError):
        ResourceRequest(gpu_memory_mb=1024)
    with pytest.raises(ValueError):
        select_node([node()], ResourceRequest(cpu_cores=1), now=datetime(2026, 12, 10))
