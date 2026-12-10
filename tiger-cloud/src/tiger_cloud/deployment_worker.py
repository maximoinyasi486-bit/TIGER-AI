"""Supervised deployment queue worker.

This module deliberately contains no source-code builder or container launcher.
An executor must be injected by a separately reviewed isolation adapter. Never
run repository code in this process or mount the public API's Docker socket.
"""
from __future__ import annotations

import logging
import os
import threading
from datetime import datetime, timezone
from typing import Callable

from tiger_cloud.domain import DeploymentJobRecord

logger = logging.getLogger("tiger_cloud.deployment_worker")
DeploymentExecutor = Callable[[DeploymentJobRecord], dict]


class DeploymentWorker:
    """Claims tenant-scoped jobs and delegates only to an injected safe executor.

    The executor must be idempotent: lease loss can occur after an external side
    effect. A renewal thread fences completion if the database rejects renewal.
    The executor still needs its own bounded timeout and cancellation mechanism.
    """

    def __init__(
        self,
        repository,
        *,
        tenant_id: str,
        worker_id: str,
        executor: DeploymentExecutor,
        lease_seconds: int = 60,
    ) -> None:
        if not tenant_id or not worker_id:
            raise ValueError("tenant_id and worker_id are required")
        if not 10 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be between 10 and 3600")
        if not callable(executor):
            raise ValueError("a reviewed deployment executor is required")
        for method in (
            "claim_next_deployment_job",
            "renew_deployment_job_lease",
            "finish_deployment_job",
        ):
            if not callable(getattr(repository, method, None)):
                raise ValueError(f"repository does not implement {method}")
        self.repository = repository
        self.tenant_id = tenant_id
        self.worker_id = worker_id
        self.executor = executor
        self.lease_seconds = lease_seconds

    def _start_lease_renewer(self, job_id: str):
        stopped = threading.Event()
        lost = threading.Event()
        interval = max(1.0, self.lease_seconds / 3.0)

        def renew_loop() -> None:
            while not stopped.wait(interval):
                try:
                    renewed = self.repository.renew_deployment_job_lease(
                        tenant_id=self.tenant_id,
                        job_id=job_id,
                        worker_id=self.worker_id,
                        now=datetime.now(timezone.utc),
                        lease_seconds=self.lease_seconds,
                    )
                    if renewed is None:
                        lost.set()
                        logger.error("deployment job %s lease was rejected", job_id)
                        return
                except Exception:
                    # Fail closed: do not commit completion without a confirmed lease.
                    lost.set()
                    logger.exception("deployment job %s lease renewal failed", job_id)
                    return

        thread = threading.Thread(
            target=renew_loop,
            name=f"deployment-lease-{job_id[:12]}",
            daemon=True,
        )
        thread.start()
        return stopped, lost, thread

    def run_once(self) -> DeploymentJobRecord | None:
        job = self.repository.claim_next_deployment_job(
            tenant_id=self.tenant_id,
            worker_id=self.worker_id,
            now=datetime.now(timezone.utc),
            lease_seconds=self.lease_seconds,
        )
        if job is None:
            return None

        stopped, lease_lost, renewer = self._start_lease_renewer(job.job_id)
        succeeded = False
        result: dict
        try:
            result = self.executor(job)
            if not isinstance(result, dict):
                raise TypeError("deployment executor must return a dictionary")
            succeeded = True
        except Exception as exc:
            logger.exception("deployment job %s failed", job.job_id)
            result = {"error": type(exc).__name__, "message": str(exc)[:1000]}
        finally:
            stopped.set()
            renewer.join(timeout=max(2.0, self.lease_seconds / 3.0 + 1.0))

        if lease_lost.is_set():
            # A stale worker must never acknowledge a job after lease fencing.
            return None

        return self.repository.finish_deployment_job(
            tenant_id=self.tenant_id,
            job_id=job.job_id,
            worker_id=self.worker_id,
            success=succeeded,
            result=result,
            now=datetime.now(timezone.utc),
        )


    def serve(
        self,
        stop_event: threading.Event,
        *,
        idle_interval_seconds: float = 2.0,
    ) -> int:
        """Poll until stopped; return the number of jobs completed/acknowledged.

        Database/queue errors are logged and retried after a bounded wait. A
        running executor is not forcibly interrupted by this loop; the injected
        executor must enforce its own deadline and cancellation boundary.
        """
        if not 0.1 <= idle_interval_seconds <= 60:
            raise ValueError("idle_interval_seconds must be between 0.1 and 60")
        completed = 0
        while not stop_event.is_set():
            try:
                result = self.run_once()
                if result is not None:
                    completed += 1
                    continue
            except Exception:
                logger.exception("deployment worker poll failed; retrying")
            stop_event.wait(idle_interval_seconds)
        logger.info("deployment worker %s stopped after %s acknowledged job(s)", self.worker_id, completed)
        return completed


def main() -> None:
    """Fail closed until a dedicated sandboxed executor is configured."""
    if not os.getenv("TIGER_CLOUD_DEPLOYMENT_EXECUTOR_MODULE"):
        raise SystemExit(
            "Deployment worker is disabled: configure a reviewed isolated executor "
            "before starting workers. No arbitrary build or container execution is enabled."
        )
    raise SystemExit(
        "Custom executor loading is not enabled in this release; use the Python "
        "DeploymentWorker API from a reviewed supervisor."
    )


if __name__ == "__main__":
    main()
