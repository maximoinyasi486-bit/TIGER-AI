"""Supervised deployment queue worker.

This module deliberately contains no source-code builder or container launcher.
An executor must be injected by a separately reviewed isolation adapter. Never
run repository code in this process or mount the public API's Docker socket.
"""
from __future__ import annotations

import logging
import os
import signal
import time
from datetime import datetime, timezone
from typing import Callable

from tiger_cloud.domain import DeploymentJobRecord

logger = logging.getLogger("tiger_cloud.deployment_worker")
DeploymentExecutor = Callable[[DeploymentJobRecord], dict]


class DeploymentWorker:
    """Claims tenant-scoped jobs and delegates only to an injected safe executor.

    The executor contract is intentionally narrow: it receives a claimed job and
    returns a JSON-serializable result. It must be idempotent because a worker can
    lose its lease after an external side effect. Execution time must be bounded
    below lease_seconds until a renewable supervisor is configured.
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
        for method in ("claim_next_deployment_job", "finish_deployment_job"):
            if not callable(getattr(repository, method, None)):
                raise ValueError(f"repository does not implement {method}")
        self.repository = repository
        self.tenant_id = tenant_id
        self.worker_id = worker_id
        self.executor = executor
        self.lease_seconds = lease_seconds

    def run_once(self) -> DeploymentJobRecord | None:
        now = datetime.now(timezone.utc)
        job = self.repository.claim_next_deployment_job(
            tenant_id=self.tenant_id,
            worker_id=self.worker_id,
            now=now,
            lease_seconds=self.lease_seconds,
        )
        if job is None:
            return None

        succeeded = False
        result: dict
        try:
            result = self.executor(job)
            if not isinstance(result, dict):
                raise TypeError("deployment executor must return a dictionary")
            succeeded = True
        except Exception as exc:  # executor failures become bounded queue retries
            logger.exception("deployment job %s failed", job.job_id)
            result = {"error": type(exc).__name__, "message": str(exc)[:1000]}

        finished = self.repository.finish_deployment_job(
            tenant_id=self.tenant_id,
            job_id=job.job_id,
            worker_id=self.worker_id,
            success=succeeded,
            result=result,
            now=datetime.now(timezone.utc),
        )
        # None means lease fencing rejected this worker; never report success.
        return finished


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
