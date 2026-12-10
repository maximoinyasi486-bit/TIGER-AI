from datetime import datetime, timezone
import threading

import pytest

from tiger_cloud.domain import DeploymentRecord, ServiceRecord
from tiger_cloud.deployment_worker import DeploymentWorker
from tiger_cloud.sql_repository import SqlAlchemyRepository


@pytest.fixture
def repository(tmp_path):
    repo = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'worker.db'}", create_schema=True)
    repo.register_service(ServiceRecord(service_id="worker-svc", tenant_id="tenant-a", name="worker"))
    repo.create_deployment(DeploymentRecord(
        deployment_id="worker-dep", tenant_id="tenant-a", service_id="worker-svc",
    ))
    yield repo
    repo.close()


def enqueue(repository, job_id="job-1"):
    return repository.enqueue_deployment_job(
        tenant_id="tenant-a",
        deployment_id="worker-dep",
        job_id=job_id,
        now=datetime.now(timezone.utc),
        payload={"revision": "abc"},
        max_attempts=2,
    )


def test_worker_claims_executes_and_finishes_tenant_job(repository):
    enqueue(repository)
    seen = []
    worker = DeploymentWorker(
        repository,
        tenant_id="tenant-a",
        worker_id="worker-a",
        executor=lambda job: seen.append(job.job_id) or {"artifact": "sha256:abc"},
    )

    result = worker.run_once()

    assert seen == ["job-1"]
    assert result.state.value == "succeeded"
    assert result.result == {"artifact": "sha256:abc"}
    assert result.lease_owner is None


def test_worker_records_executor_failure_for_bounded_retry(repository):
    enqueue(repository)

    def fail(_job):
        raise RuntimeError("builder unavailable")

    worker = DeploymentWorker(
        repository, tenant_id="tenant-a", worker_id="worker-a", executor=fail,
    )
    result = worker.run_once()

    assert result.state.value == "queued"
    assert result.attempt_count == 1
    assert result.result == {
        "error": "RuntimeError", "message": "builder unavailable",
    }


def test_worker_never_claims_another_tenants_job(repository):
    enqueue(repository, "private-job")
    worker = DeploymentWorker(
        repository,
        tenant_id="tenant-b",
        worker_id="worker-b",
        executor=lambda _job: pytest.fail("cross-tenant executor invocation"),
    )

    assert worker.run_once() is None
    assert repository.list_deployment_jobs(tenant_id="tenant-a")[0].state.value == "queued"


def test_worker_requires_an_explicit_executor(repository):
    with pytest.raises(ValueError, match="executor"):
        DeploymentWorker(
            repository, tenant_id="tenant-a", worker_id="worker-a", executor=None,
        )


def test_worker_rejects_unbounded_lease(repository):
    with pytest.raises(ValueError, match="lease_seconds"):
        DeploymentWorker(
            repository,
            tenant_id="tenant-a",
            worker_id="worker-a",
            executor=lambda _job: {},
            lease_seconds=99999,
        )


def test_worker_renews_lease_during_long_running_execution(repository, monkeypatch):
    enqueue(repository)
    renewals = []
    original = repository.renew_deployment_job_lease

    def record_renewal(**kwargs):
        renewed = original(**kwargs)
        renewals.append(renewed)
        return renewed

    monkeypatch.setattr(repository, "renew_deployment_job_lease", record_renewal)
    started = threading.Event()

    def slow_executor(_job):
        started.set()
        threading.Event().wait(3.6)
        return {"completed": True}

    worker = DeploymentWorker(
        repository,
        tenant_id="tenant-a",
        worker_id="worker-a",
        executor=slow_executor,
        lease_seconds=10,
    )
    result = worker.run_once()

    assert started.is_set()
    assert renewals and renewals[0] is not None
    assert result.state.value == "succeeded"


def test_worker_does_not_finish_after_lease_is_lost(repository, monkeypatch):
    enqueue(repository)
    lost = threading.Event()
    lost.set()

    class NoopThread:
        def join(self, timeout=None):
            return None

    monkeypatch.setattr(
        DeploymentWorker,
        "_start_lease_renewer",
        lambda _self, _job_id: (threading.Event(), lost, NoopThread()),
    )
    monkeypatch.setattr(
        repository,
        "finish_deployment_job",
        lambda **_kwargs: pytest.fail("stale worker must not finish a job"),
    )
    worker = DeploymentWorker(
        repository,
        tenant_id="tenant-a",
        worker_id="worker-a",
        executor=lambda _job: {"completed": True},
        lease_seconds=10,
    )
    assert worker.run_once() is None



def test_worker_serve_polls_until_graceful_stop(repository, monkeypatch):
    worker = DeploymentWorker(
        repository,
        tenant_id="tenant-a",
        worker_id="worker-a",
        executor=lambda _job: {},
    )
    stop = threading.Event()
    calls = []

    def idle_once():
        calls.append(True)
        if len(calls) == 3:
            stop.set()
        return None

    monkeypatch.setattr(worker, "run_once", idle_once)
    acknowledged = worker.serve(stop, idle_interval_seconds=0.1)

    assert acknowledged == 0
    assert len(calls) == 3


def test_worker_serve_counts_acknowledged_jobs(repository, monkeypatch):
    worker = DeploymentWorker(
        repository,
        tenant_id="tenant-a",
        worker_id="worker-a",
        executor=lambda _job: {},
    )
    stop = threading.Event()
    calls = []

    class Completed:
        pass

    def complete_twice():
        calls.append(True)
        if len(calls) == 2:
            stop.set()
        return Completed()

    monkeypatch.setattr(worker, "run_once", complete_twice)
    assert worker.serve(stop, idle_interval_seconds=0.1) == 2


@pytest.mark.parametrize("interval", [0, 0.09, 60.1, 100])
def test_worker_serve_rejects_unbounded_poll_interval(repository, interval):
    worker = DeploymentWorker(
        repository,
        tenant_id="tenant-a",
        worker_id="worker-a",
        executor=lambda _job: {},
    )
    with pytest.raises(ValueError, match="idle_interval_seconds"):
        worker.serve(threading.Event(), idle_interval_seconds=interval)
