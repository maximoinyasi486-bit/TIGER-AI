"""TIGER CLOUD control-plane status API.

Only reports capabilities that are configured in this deployment. It does not
pretend that environment variables alone prove a live GPU or model worker.
"""
import os
from fastapi import APIRouter, Depends
from .auth import UserRecord, require_user

router = APIRouter(prefix="/cloud", tags=["cloud-control-plane"])

def _configured(*names: str) -> bool:
    return all(bool(os.getenv(name, "").strip()) for name in names)

@router.get("/status")
async def cloud_status(user: UserRecord = Depends(require_user)):
    model_configured = _configured("TIGER_AI_MODEL_BASE_URL", "TIGER_AI_MODEL_NAME")
    gpu_configured = _configured("TIGER_CLOUD_GPU_WORKER_URL", "TIGER_CLOUD_GPU_WORKER_TOKEN")
    postgres_configured = bool(os.getenv("DATABASE_URL", "").strip())
    object_storage_configured = _configured(
        "TIGER_CLOUD_S3_ENDPOINT", "TIGER_CLOUD_S3_BUCKET",
        "TIGER_CLOUD_S3_ACCESS_KEY", "TIGER_CLOUD_S3_SECRET_KEY",
    )
    database_path = os.getenv("TIGER_AI_DATABASE_PATH", "data/tiger_ai.sqlite3")
    persistent_disk = database_path.startswith("/var/lib/") or database_path.startswith("/mnt/")
    return {
        "control_plane": {"status": "online", "version": "0.1.0"},
        "compute": {
            "status": "configured" if gpu_configured else "not_connected",
            "worker_endpoint_configured": gpu_configured,
            "gpu_inventory": [],
            "note": "A configured endpoint is not proof of a healthy GPU worker; worker handshake is not implemented yet.",
        },
        "models": {
            "status": "configured" if model_configured else "not_configured",
            "runtime": "openai_compatible" if model_configured else None,
            "model_id": os.getenv("TIGER_AI_MODEL_NAME") if model_configured else None,
            "deployment_controls": "not_implemented",
        },
        "database": {
            "status": "configured" if postgres_configured else "sqlite",
            "engine": "postgresql" if postgres_configured else "sqlite",
            "persistent_disk_path": persistent_disk,
            "note": "SQLite is single-process storage; production PostgreSQL migration is still required." if not postgres_configured else "Connection configured; database migration and connectivity checks are separate validation steps.",
        },
        "storage": {
            "status": "configured" if object_storage_configured else "local_only",
            "provider": "s3_compatible" if object_storage_configured else "local_workspace",
            "persistent_disk_path": persistent_disk,
            "note": "Object storage credentials are not configured." if not object_storage_configured else "Credentials configured; bucket access has not yet been verified.",
        },
        "services": {
            "api": "online",
            "gpu_scheduler": "not_implemented",
            "model_deployer": "not_implemented",
            "database_manager": "not_implemented",
            "storage_manager": "not_implemented",
        },
    }
