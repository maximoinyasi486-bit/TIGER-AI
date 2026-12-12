"""TIGER CLOUD control-plane API.

Workspace-scoped registry for GPU workers and model deployment intents.
GPU workers must explicitly register and heartbeat; configured URLs alone are
never reported as live compute. Model serving remains on a separately managed
OpenAI-compatible runtime until a worker adapter is installed.
"""
from __future__ import annotations
import asyncio
import hashlib, json, os, secrets, sqlite3
from datetime import datetime, timezone, timedelta
from pathlib import Path
from uuid import UUID, uuid4
from typing import Literal
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, text as sql_text
from .auth import UserRecord, require_user
from .openai_compatible import OpenAICompatibleProvider
from .object_storage import ObjectStorageNotConfigured, S3ObjectStorage
from .database import connect_database
from .cloud_metrics import host_metrics
from .cloud_contracts import (
    CloudJobState, DEPLOYMENT_LEASE_SECONDS, MAX_DEPLOYMENT_ATTEMPTS,
)

router = APIRouter(prefix="/cloud", tags=["cloud"])
def require_active_user(request: Request, user: UserRecord = Depends(require_user)) -> UserRecord:
    store = getattr(request.app.state, "task_store", None)
    if store is None:
        raise HTTPException(503, "Account store is not ready")
    version = store.get_token_version(user.user_id, user.workspace_id)
    if version is None or version != user.token_version:
        raise HTTPException(401, "Session has been revoked or account no longer exists")
    identity = store.get_account_identity(user.user_id, user.workspace_id)
    if identity is None:
        raise HTTPException(401, "Account no longer exists")
    if identity["email"].strip().casefold() != "maximoinyasi486@gmail.com" or not identity["email_verified"]:
        raise HTTPException(403, "TIGER CLOUD access is restricted to the verified developer account")
    return user
def _db_path() -> str:
    configured = os.getenv("TIGER_CLOUD_CONTROL_DB", "").strip()
    if configured: return configured
    base = os.getenv("TIGER_AI_DATABASE_PATH", "data/tiger_ai.sqlite3")
    return str(Path(base).with_name("tiger_cloud_control.sqlite3"))
def _connect():
    postgres_url = os.getenv("TIGER_CLOUD_POSTGRES_URL", "").strip()
    if postgres_url:
        return connect_database(postgres_url)
    return connect_database(_db_path())
def _init():
    with _connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS gpu_workers(
          worker_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, name TEXT NOT NULL,
          endpoint TEXT, token_hash TEXT NOT NULL, status TEXT NOT NULL,
          gpu_name TEXT, gpu_memory_mb INTEGER, driver TEXT, runtime TEXT,
          last_seen TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_gpu_workers_workspace ON gpu_workers(workspace_id,created_at)")
        db.execute("""CREATE TABLE IF NOT EXISTS model_deployments(
          deployment_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, model_id TEXT NOT NULL,
          runtime TEXT NOT NULL, worker_id TEXT, status TEXT NOT NULL,
          endpoint TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
          FOREIGN KEY(worker_id) REFERENCES gpu_workers(worker_id))""")
        cols={x["name"] for x in db.execute("PRAGMA table_info(model_deployments)")}
        if "error_text" not in cols: db.execute("ALTER TABLE model_deployments ADD COLUMN error_text TEXT")
        if "lease_expires_at" not in cols: db.execute("ALTER TABLE model_deployments ADD COLUMN lease_expires_at TEXT")
        if "attempt_count" not in cols: db.execute("ALTER TABLE model_deployments ADD COLUMN attempt_count INTEGER NOT NULL DEFAULT 0")
        db.execute("CREATE INDEX IF NOT EXISTS idx_model_deployments_workspace ON model_deployments(workspace_id,created_at)")
        db.execute("""CREATE TABLE IF NOT EXISTS cloud_audit_events(
          event_id INTEGER PRIMARY KEY AUTOINCREMENT, workspace_id TEXT NOT NULL,
          actor_id TEXT NOT NULL, event_type TEXT NOT NULL, resource_id TEXT NOT NULL,
          details TEXT NOT NULL, created_at TEXT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_cloud_audit_workspace ON cloud_audit_events(workspace_id,event_id)")
        db.execute("""CREATE TABLE IF NOT EXISTS cloud_metric_samples(
          sample_id INTEGER PRIMARY KEY AUTOINCREMENT, workspace_id TEXT NOT NULL,
          observed_at TEXT NOT NULL, metrics TEXT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_cloud_metrics_workspace_time ON cloud_metric_samples(workspace_id,observed_at)")
        db.execute("""CREATE TABLE IF NOT EXISTS cloud_alerts(
            alert_id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            severity TEXT NOT NULL,
            code TEXT NOT NULL,
            message TEXT NOT NULL,
            status TEXT NOT NULL,
            first_seen TEXT NOT NULL,
            last_seen TEXT NOT NULL,
            resolved_at TEXT,
            details TEXT NOT NULL,
            UNIQUE(workspace_id,fingerprint)
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_cloud_alerts_workspace_status ON cloud_alerts(workspace_id,status,last_seen)")
        db.execute("""CREATE TABLE IF NOT EXISTS cloud_alert_notifications(
            notification_id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            alert_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            severity TEXT NOT NULL,
            code TEXT NOT NULL,
            message TEXT NOT NULL,
            created_at TEXT NOT NULL,
            read_at TEXT
        )""")
        db.execute("""CREATE INDEX IF NOT EXISTS idx_cloud_notifications_workspace
                      ON cloud_alert_notifications(workspace_id,read_at,created_at)""")
def _database_url() -> str:
    return (os.getenv("TIGER_CLOUD_POSTGRES_URL") or os.getenv("TIGER_CLOUD_DATABASE_URL") or os.getenv("DATABASE_URL") or "").strip()

def _probe_postgres_url(url: str) -> str:
    if not url:
        return "not_configured"
    try:
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://"):]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        engine = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 3})
        try:
            with engine.connect() as connection:
                connection.execute(sql_text("SELECT 1"))
            return "reachable"
        finally:
            engine.dispose()
    except Exception:
        # Never expose credentials, hostnames, or driver exception details.
        return "unreachable"


def _postgres_connectivity() -> str:
    """Probe the configured Cloud Control PostgreSQL target."""
    return _probe_postgres_url(_database_url())


def _task_postgres_connectivity() -> str:
    """Probe the PostgreSQL target selected by the TIGER AI task store."""
    return _probe_postgres_url(os.getenv("TIGER_AI_POSTGRES_URL", "").strip())


def _object_storage_settings() -> dict[str, str]:
    return {
        "endpoint": (os.getenv("TIGER_CLOUD_OBJECT_ENDPOINT_URL") or os.getenv("TIGER_CLOUD_S3_ENDPOINT_URL") or os.getenv("TIGER_CLOUD_S3_ENDPOINT") or "").strip(),
        "bucket": (os.getenv("TIGER_CLOUD_OBJECT_BUCKET") or os.getenv("TIGER_CLOUD_S3_BUCKET") or "").strip(),
        "access_key": (os.getenv("TIGER_CLOUD_OBJECT_ACCESS_KEY_ID") or os.getenv("TIGER_CLOUD_S3_ACCESS_KEY") or os.getenv("AWS_ACCESS_KEY_ID") or "").strip(),
        "secret_key": (os.getenv("TIGER_CLOUD_OBJECT_SECRET_ACCESS_KEY") or os.getenv("TIGER_CLOUD_S3_SECRET_KEY") or os.getenv("AWS_SECRET_ACCESS_KEY") or "").strip(),
    }

def _object_storage_configured() -> bool:
    settings = _object_storage_settings()
    # Endpoint is optional for AWS S3; bucket and explicit credentials are required
    # before this API advertises a configured object-store connection.
    return bool(settings["bucket"] and settings["access_key"] and settings["secret_key"])

def _object_storage_connectivity() -> str:
    try:
        return S3ObjectStorage.from_env().check()
    except ObjectStorageNotConfigured:
        return "not_configured"
    except Exception:
        return "unreachable"

def _persistent_storage_path_configured() -> bool:
    configured = os.getenv("TIGER_CLOUD_STORAGE_PATH", "").strip()
    if not configured:
        return False
    path = Path(configured).expanduser()
    return path.exists() and path.is_dir()

def _now(): return datetime.now(timezone.utc).isoformat()
def _workspace(user: UserRecord): return str(user.workspace_id)
def _record_metric_sample(workspace_id: str, metrics: dict) -> None:
    """Persist bounded metric history and evaluate alerts on every observation."""
    _init()
    observed_at = _now()
    with _connect() as db:
        latest = db.execute(
            "SELECT observed_at FROM cloud_metric_samples WHERE workspace_id=? ORDER BY observed_at DESC LIMIT 1",
            (workspace_id,),
        ).fetchone()
        should_insert = not (
            latest and datetime.fromisoformat(latest["observed_at"])
            > datetime.now(timezone.utc) - timedelta(seconds=60)
        )
        if should_insert:
            db.execute(
                "INSERT INTO cloud_metric_samples(workspace_id,observed_at,metrics) VALUES(?,?,?)",
                (workspace_id, observed_at, json.dumps(metrics, sort_keys=True, separators=(",", ":"))),
            )
            cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
            db.execute(
                "DELETE FROM cloud_metric_samples WHERE workspace_id=? AND observed_at<?",
                (workspace_id, cutoff),
            )
    _evaluate_metric_alerts(workspace_id, metrics)


def _metric_alert_threshold(name: str, default: float = 90.0) -> float:
    """Read a validated percentage threshold; invalid configuration uses the safe default."""
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if 1.0 <= value <= 100.0 else default


def _evaluate_metric_alerts(workspace_id: str, metrics: dict) -> None:
    """Open, deduplicate, and resolve tenant-scoped resource threshold alerts."""
    checks = []

    cpu = metrics.get("cpu") or {}
    cpu_value = cpu.get("utilization_percent")
    if isinstance(cpu_value, (int, float)) and not isinstance(cpu_value, bool):
        checks.append((
            "cpu_utilization_high",
            float(cpu_value),
            _metric_alert_threshold("TIGER_CLOUD_ALERT_CPU_PERCENT"),
            "CPU utilization",
        ))

    memory = metrics.get("memory_bytes") or {}
    if isinstance(memory, dict):
        total, used = memory.get("total"), memory.get("used")
        if isinstance(total, (int, float)) and total > 0 and isinstance(used, (int, float)):
            checks.append((
                "memory_utilization_high",
                100.0 * used / total,
                _metric_alert_threshold("TIGER_CLOUD_ALERT_MEMORY_PERCENT"),
                "Memory utilization",
            ))

    disk = metrics.get("disk_bytes") or {}
    if isinstance(disk, dict):
        total, used = disk.get("total"), disk.get("used")
        if isinstance(total, (int, float)) and total > 0 and isinstance(used, (int, float)):
            checks.append((
                "disk_utilization_high",
                100.0 * used / total,
                _metric_alert_threshold("TIGER_CLOUD_ALERT_DISK_PERCENT"),
                "Disk utilization",
            ))

    now = _now()
    with _connect() as db:
        for code, value, threshold, label in checks:
            fingerprint = code
            breached = value >= threshold
            existing = db.execute(
                "SELECT alert_id,status,severity,code,message FROM cloud_alerts WHERE workspace_id=? AND fingerprint=?",
                (workspace_id, fingerprint),
            ).fetchone()

            if breached:
                severity = "critical" if value >= min(99.0, threshold + 5.0) else "warning"
                message = f"{label} is {value:.1f}%, meeting or exceeding the {threshold:.1f}% threshold."
                details = {"observed_percent": round(value, 2), "threshold_percent": threshold}
                if existing is None:
                    alert_id = str(uuid4())
                    db.execute(
                        """INSERT INTO cloud_alerts(
                            alert_id,workspace_id,fingerprint,severity,code,message,status,
                            first_seen,last_seen,resolved_at,details
                        ) VALUES(?,?,?,?,?,?,'active',?,?,NULL,?)""",
                        (alert_id, workspace_id, fingerprint, severity, code, message,
                         now, now, json.dumps(details, sort_keys=True)),
                    )
                    _record_cloud_event(
                        db, workspace_id, "system", "cloud.alert.opened", alert_id, details
                    )
                    _record_cloud_notification(
                        db, workspace_id, alert_id, "opened",
                        severity, code, message,
                    )
                else:
                    db.execute(
                        """UPDATE cloud_alerts SET severity=?,message=?,status='active',
                           last_seen=?,resolved_at=NULL,details=? WHERE workspace_id=? AND fingerprint=?""",
                        (severity, message, now, json.dumps(details, sort_keys=True),
                         workspace_id, fingerprint),
                    )
                    if existing["status"] != "active":
                        _record_cloud_event(
                            db, workspace_id, "system", "cloud.alert.reopened",
                            existing["alert_id"], details,
                        )
                        _record_cloud_notification(
                            db, workspace_id, existing["alert_id"], "reopened",
                            severity, code, message,
                        )
            elif existing is not None and existing["status"] == "active":
                db.execute(
                    """UPDATE cloud_alerts SET status='resolved',resolved_at=?,last_seen=?
                       WHERE workspace_id=? AND fingerprint=?""",
                    (now, now, workspace_id, fingerprint),
                )
                _record_cloud_event(
                    db, workspace_id, "system", "cloud.alert.resolved",
                    existing["alert_id"], {"recovered_at": now},
                )
                _record_cloud_notification(
                    db, workspace_id, existing["alert_id"], "resolved",
                    existing["severity"], existing["code"], existing["message"],
                )


def _active_metric_alerts(workspace_id: str) -> list[dict]:
    _init()
    with _connect() as db:
        rows = db.execute(
            """SELECT alert_id,severity,code,message,status,first_seen,last_seen,details
               FROM cloud_alerts WHERE workspace_id=? AND status='active'
               ORDER BY first_seen DESC""",
            (workspace_id,),
        ).fetchall()
    return [
        {**dict(row), "details": json.loads(row["details"])}
        for row in rows
    ]

def collect_developer_metrics_once(task_store) -> bool:
    """Collect host metrics only for the persisted, verified developer account."""
    account = task_store.get_user_by_email("maximoinyasi486@gmail.com")
    if not account:
        return False

    identity = task_store.get_account_identity(
        account["user_id"], account["workspace_id"]
    )
    if (
        not identity
        or identity["email"].strip().casefold() != "maximoinyasi486@gmail.com"
        or not identity["email_verified"]
    ):
        return False

    _init()
    metrics = host_metrics()
    _record_metric_sample(str(account["workspace_id"]), metrics)
    return True


async def cloud_metrics_collector(stop_event, task_store, interval_seconds: int = 60):
    """Background sampling loop; exits cleanly when the application shuts down."""
    while not stop_event.is_set():
        # Let request-driven monitoring provide the initial snapshot.
        # The collector then maintains history at the configured interval.
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
            break
        except asyncio.TimeoutError:
            pass

        try:
            await asyncio.to_thread(collect_developer_metrics_once, task_store)
        except asyncio.CancelledError:
            raise
        except Exception:
            import logging
            logging.getLogger(__name__).exception(
                "Background cloud metrics collection failed"
            )


def _recent_metric_samples(workspace_id: str, limit: int = 24) -> list[dict]:
    _init()
    with _connect() as db:
        rows = db.execute(
            "SELECT observed_at,metrics FROM cloud_metric_samples WHERE workspace_id=? ORDER BY observed_at DESC LIMIT ?",
            (workspace_id, limit),
        ).fetchall()
    return [{"observed_at": row["observed_at"], "metrics": json.loads(row["metrics"])} for row in reversed(rows)]
def _record_cloud_event(db, workspace_id: str, actor_id: str, event_type: str, resource_id: str, details: dict):
    db.execute(
        "INSERT INTO cloud_audit_events(workspace_id,actor_id,event_type,resource_id,details,created_at) VALUES(?,?,?,?,?,?)",
        (workspace_id, actor_id, event_type, resource_id, json.dumps(details, sort_keys=True, separators=(",", ":")), _now()),
    )
def _record_cloud_notification(
    db, workspace_id, alert_id, event_type, severity, code, message
):
    db.execute(
        """INSERT INTO cloud_alert_notifications(
            notification_id,workspace_id,alert_id,event_type,severity,code,
            message,created_at,read_at
        ) VALUES(?,?,?,?,?,?,?,?,NULL)""",
        (str(uuid4()), workspace_id, alert_id, event_type,
         severity, code, message, _now()),
    )


class WorkerCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    endpoint: str | None = Field(default=None, max_length=500)
class WorkerHeartbeat(BaseModel):
    gpu_name: str = Field(min_length=2, max_length=120)
    gpu_memory_mb: int = Field(gt=0, le=2_000_000)
    driver: str | None = Field(default=None, max_length=100)
    runtime: str | None = Field(default=None, max_length=100)
class DeploymentStatusUpdate(BaseModel):
    status: Literal["running", "failed"]
    attempt: int = Field(ge=1, le=MAX_DEPLOYMENT_ATTEMPTS)
    endpoint: str | None = Field(default=None, max_length=500)
    error: str | None = Field(default=None, max_length=1000)

class ModelDeploymentCreate(BaseModel):
    model_id: str = Field(min_length=1, max_length=200)
    runtime: str = Field(default="ollama", pattern="^(ollama|vllm|openai_compatible)$")
    worker_id: UUID | None = None
@router.get("/status")
async def cloud_status(user: UserRecord = Depends(require_active_user)):
    _init()
    with _connect() as db:
        workers = db.execute("SELECT status,last_seen FROM gpu_workers WHERE workspace_id=?", (_workspace(user),)).fetchall()
        deployments = db.execute("SELECT status FROM model_deployments WHERE workspace_id=?", (_workspace(user),)).fetchall()
    model_configured = bool(os.getenv("TIGER_AI_MODEL_BASE_URL","").strip() and os.getenv("TIGER_AI_MODEL_NAME","").strip())
    postgres = bool(_database_url())
    postgres_connectivity = _postgres_connectivity()
    task_postgres_connectivity = _task_postgres_connectivity()
    task_postgres = bool(os.getenv("TIGER_AI_POSTGRES_URL", "").strip())
    control_postgres = bool(os.getenv("TIGER_CLOUD_POSTGRES_URL", "").strip())
    runtime_database_engine = "postgresql" if task_postgres and control_postgres else ("mixed" if task_postgres or control_postgres else "sqlite")
    s3 = _object_storage_configured()
    active_workers = sum(1 for w in workers if w["status"]=="online" and w["last_seen"] and datetime.fromisoformat(w["last_seen"]) > datetime.now(timezone.utc)-timedelta(seconds=90))
    return {
      "control_plane":{"status":"online","version":"0.2.0"},
      "compute":{"status":"online" if active_workers else "not_connected","registered_workers":len(workers),"online_workers":active_workers,"gpu_inventory":[]},
      "models":{"status":"configured" if model_configured else "not_configured","runtime":"openai_compatible" if model_configured else None,"model_id":os.getenv("TIGER_AI_MODEL_NAME") if model_configured else None,"deployments":len(deployments),"running_deployments":sum(x["status"]=="running" for x in deployments)},
      "database":{"status":"postgresql_runtime" if runtime_database_engine == "postgresql" else ("mixed_runtime" if runtime_database_engine == "mixed" else "sqlite_runtime"),"engine":runtime_database_engine,"runtime_engine":runtime_database_engine,"postgres_target_configured":postgres,"postgres_connectivity":postgres_connectivity,"task_postgres_connectivity":task_postgres_connectivity,"note":"Task and control-plane stores use PostgreSQL." if runtime_database_engine == "postgresql" else ("Only one runtime store is configured for PostgreSQL; configure both TIGER_AI_POSTGRES_URL and TIGER_CLOUD_POSTGRES_URL." if runtime_database_engine == "mixed" else "SQLite runtime is active; PostgreSQL URLs are not configured.")},
      "storage":{"status":"configured" if s3 else "local_only","provider":"s3_compatible" if s3 else "local_workspace","object_storage_connectivity":_object_storage_connectivity()},
      "services":{"api":"online","gpu_registry":"online","gpu_scheduler":"not_implemented","model_deployer":"registry_only","database_manager":"not_implemented","storage_manager":"configured" if s3 else "not_configured"},
    }
@router.get("/gpu/workers")
async def list_gpu_workers(user: UserRecord = Depends(require_active_user)):
    _init()
    with _connect() as db:
        rows=db.execute("SELECT worker_id,name,endpoint,status,gpu_name,gpu_memory_mb,driver,runtime,last_seen,created_at FROM gpu_workers WHERE workspace_id=? ORDER BY created_at DESC",(_workspace(user),)).fetchall()
    result=[]
    for row in rows:
        item=dict(row)
        if item["last_seen"] and datetime.fromisoformat(item["last_seen"]) < datetime.now(timezone.utc)-timedelta(seconds=90): item["status"]="offline"
        result.append(item)
    return result
@router.post("/gpu/workers",status_code=201)
async def register_gpu_worker(payload: WorkerCreate, user: UserRecord = Depends(require_active_user)):
    _init(); wid=str(uuid4()); token=secrets.token_urlsafe(36); now=_now()
    with _connect() as db:
        db.execute("INSERT INTO gpu_workers(worker_id,workspace_id,name,endpoint,token_hash,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",(wid,_workspace(user),payload.name,payload.endpoint,hashlib.sha256(token.encode()).hexdigest(),"pending",now,now))
        _record_cloud_event(db, _workspace(user), str(user.user_id), "gpu_worker.registered", wid, {"name": payload.name})
    return {"worker_id":wid,"name":payload.name,"worker_token":token,"status":"pending","note":"Save this token securely; it is shown only once. Worker heartbeat adapter must be installed on the GPU host."}
@router.post("/gpu/workers/{worker_id}/heartbeat")
async def gpu_worker_heartbeat(worker_id: UUID, payload: WorkerHeartbeat, authorization: str | None = Header(default=None)):
    _init()
    if not authorization or not authorization.lower().startswith("bearer "): raise HTTPException(401,"Worker bearer token required")
    token=authorization.split(" ",1)[1].strip()
    with _connect() as db:
        row=db.execute("SELECT token_hash FROM gpu_workers WHERE worker_id=?",(str(worker_id),)).fetchone()
        if row is None or not secrets.compare_digest(row["token_hash"],hashlib.sha256(token.encode()).hexdigest()): raise HTTPException(401,"Invalid worker credentials")
        now=_now()
        db.execute("UPDATE gpu_workers SET status='online',gpu_name=?,gpu_memory_mb=?,driver=?,runtime=?,last_seen=?,updated_at=? WHERE worker_id=?",(payload.gpu_name,payload.gpu_memory_mb,payload.driver,payload.runtime,now,now,str(worker_id)))
    return {"worker_id":str(worker_id),"status":"online","last_seen":now}
@router.get("/models/deployments")
async def list_model_deployments(user: UserRecord = Depends(require_active_user)):
    _init()
    with _connect() as db:
        rows=db.execute("SELECT deployment_id,model_id,runtime,worker_id,status,endpoint,error_text,attempt_count,lease_expires_at,created_at,updated_at FROM model_deployments WHERE workspace_id=? ORDER BY created_at DESC",(_workspace(user),)).fetchall()
    return [dict(x) for x in rows]
@router.post("/models/deployments",status_code=201)
async def create_model_deployment(payload: ModelDeploymentCreate,user: UserRecord = Depends(require_active_user)):
    _init(); did=str(uuid4()); now=_now()
    if payload.worker_id is None:
        raise HTTPException(409,"No GPU worker selected. Register and connect a real worker before scheduling a model.")
    with _connect() as db:
        worker=db.execute("SELECT worker_id,status,last_seen,runtime FROM gpu_workers WHERE worker_id=? AND workspace_id=?",(str(payload.worker_id),_workspace(user))).fetchone()
        if worker is None: raise HTTPException(404,"GPU worker not found in this workspace")
        if worker["status"]!="online" or not worker["last_seen"] or datetime.fromisoformat(worker["last_seen"]) < datetime.now(timezone.utc)-timedelta(seconds=90):
            raise HTTPException(409,"GPU worker is offline; deployment was not started")
        if worker["runtime"] != payload.runtime:
            raise HTTPException(409, f"GPU worker runtime mismatch: worker reports {worker['runtime'] or 'unknown'}, requested {payload.runtime}")
        db.execute("INSERT INTO model_deployments(deployment_id,workspace_id,model_id,runtime,worker_id,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",(did,_workspace(user),payload.model_id,payload.runtime,str(payload.worker_id),"queued",now,now))
        _record_cloud_event(db, _workspace(user), str(user.user_id), "model_deployment.created", did, {"model_id": payload.model_id, "runtime": payload.runtime, "worker_id": str(payload.worker_id)})
    return {"deployment_id":did,"model_id":payload.model_id,"runtime":payload.runtime,"worker_id":str(payload.worker_id),"status":"queued","note":"Deployment is queued in the registry. The worker agent must pull the model and pass its inference check before this deployment is marked running."}
@router.get("/database/status")
async def database_status(user: UserRecord = Depends(require_active_user)):
    _init()
    postgres=bool(_database_url())
    connectivity=_postgres_connectivity()
    task_connectivity=_task_postgres_connectivity()
    task_postgres=bool(os.getenv("TIGER_AI_POSTGRES_URL", "").strip())
    control_postgres=bool(os.getenv("TIGER_CLOUD_POSTGRES_URL", "").strip())
    engine="postgresql" if task_postgres and control_postgres else ("mixed" if task_postgres or control_postgres else "sqlite")
    return {"engine":engine,"runtime_engine":engine,"postgres_target_configured":postgres,"postgres_connectivity":connectivity,"task_postgres_connectivity":task_connectivity,"connectivity":connectivity,"configured":postgres,"production_ready":False,"note":"PostgreSQL runtime is active for both stores; production_ready remains false until migration parity, backups and restore drill are verified." if engine == "postgresql" else ("Only one runtime store is configured for PostgreSQL; both task and cloud control stores must be configured." if engine == "mixed" else "SQLiteTaskStore and cloud control-plane are active; PostgreSQL runtime URLs are not configured.")}
@router.get("/storage/status")
async def storage_status(user: UserRecord = Depends(require_active_user)):
    _init()
    settings = _object_storage_settings()
    configured = _object_storage_configured()
    provider = ("s3_compatible" if settings["endpoint"] else "aws_s3") if configured else "local_workspace"
    volume_confirmed = os.getenv("TIGER_CLOUD_OBJECT_PERSISTENT_VOLUME", "").strip().lower() == "true"
    return {
        "provider": provider,
        "configured": configured,
        "bucket_configured": bool(settings["bucket"]),
        "persistent_volume_configured": volume_confirmed,
        "persistent_volume_verification": "operator_confirmed" if volume_confirmed else "not_confirmed",
        "local_persistent_path_configured": _persistent_storage_path_configured(),
        "object_storage_connectivity": _object_storage_connectivity(),
    }

def _authenticate_worker(db, worker_id: UUID, authorization: str | None):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401,"Worker bearer token required")
    token=authorization.split(" ",1)[1].strip()
    row=db.execute("SELECT token_hash FROM gpu_workers WHERE worker_id=?",(str(worker_id),)).fetchone()
    if row is None or not secrets.compare_digest(row["token_hash"],hashlib.sha256(token.encode()).hexdigest()):
        raise HTTPException(401,"Invalid worker credentials")
    return row
@router.get("/gpu/workers/{worker_id}/jobs/next")
async def claim_worker_job(worker_id: UUID, authorization: str | None = Header(default=None)):
    _init()
    with _connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _authenticate_worker(db,worker_id,authorization)
        now=_now()
        worker=db.execute("SELECT status,last_seen FROM gpu_workers WHERE worker_id=?",(str(worker_id),)).fetchone()
        if worker is None or worker["status"]!="online" or not worker["last_seen"] or datetime.fromisoformat(worker["last_seen"]) < datetime.now(timezone.utc)-timedelta(seconds=90):
            raise HTTPException(409,"Worker heartbeat is stale")
        expired=db.execute(
            "SELECT deployment_id,workspace_id,attempt_count FROM model_deployments WHERE worker_id=? AND status=? AND lease_expires_at<=?",
            (str(worker_id), CloudJobState.DEPLOYING.value, now),
        ).fetchall()
        for stale in expired:
            retry = stale["attempt_count"] < MAX_DEPLOYMENT_ATTEMPTS
            next_state = CloudJobState.QUEUED.value if retry else CloudJobState.FAILED.value
            note = "worker lease expired; queued for bounded retry" if retry else "worker lease expired; retry limit reached"
            db.execute(
                "UPDATE model_deployments SET status=?,lease_expires_at=NULL,error_text=?,updated_at=? WHERE deployment_id=?",
                (next_state, note, now, stale["deployment_id"]),
            )
            _record_cloud_event(db, stale["workspace_id"], str(worker_id), "model_deployment.recovered", stale["deployment_id"], {"status": next_state, "attempt_count": stale["attempt_count"]})
        job=db.execute("SELECT deployment_id,model_id,runtime,attempt_count FROM model_deployments WHERE worker_id=? AND status=? ORDER BY created_at LIMIT 1",(str(worker_id),CloudJobState.QUEUED.value)).fetchone()
        if job is None:return {"job":None}
        attempt = job["attempt_count"] + 1
        lease_expires = (datetime.now(timezone.utc)+timedelta(seconds=DEPLOYMENT_LEASE_SECONDS)).isoformat()
        db.execute("UPDATE model_deployments SET status=?,attempt_count=?,lease_expires_at=?,updated_at=? WHERE deployment_id=? AND status=?",(CloudJobState.DEPLOYING.value,attempt,lease_expires,now,job["deployment_id"],CloudJobState.QUEUED.value))
        deployment = db.execute("SELECT workspace_id FROM model_deployments WHERE deployment_id=?", (job["deployment_id"],)).fetchone()
        _record_cloud_event(db, deployment["workspace_id"], str(worker_id), "model_deployment.claimed", job["deployment_id"], {"worker_id": str(worker_id), "attempt": attempt})
        return {"job":{"deployment_id":job["deployment_id"],"model_id":job["model_id"],"runtime":job["runtime"],"attempt":attempt,"lease_expires_at":lease_expires}}
@router.post("/gpu/workers/{worker_id}/jobs/{deployment_id}/status")
async def update_worker_job(worker_id: UUID,deployment_id: UUID,payload: DeploymentStatusUpdate,authorization: str | None = Header(default=None)):
    _init()
    with _connect() as db:
        _authenticate_worker(db,worker_id,authorization)
        row=db.execute("SELECT deployment_id FROM model_deployments WHERE deployment_id=? AND worker_id=?",(str(deployment_id),str(worker_id))).fetchone()
        if row is None:raise HTTPException(404,"Deployment not found for this worker")
        current = db.execute("SELECT workspace_id,status,attempt_count,lease_expires_at FROM model_deployments WHERE deployment_id=? AND worker_id=?", (str(deployment_id), str(worker_id))).fetchone()
        now = datetime.now(timezone.utc)
        lease_expiry = datetime.fromisoformat(current["lease_expires_at"]) if current["lease_expires_at"] else None
        if (current["status"] != CloudJobState.DEPLOYING.value
                or current["attempt_count"] != payload.attempt
                or lease_expiry is None
                or lease_expiry <= now):
            raise HTTPException(409, "Deployment lease is expired or owned by a newer worker attempt")
        updated = db.execute(
            "UPDATE model_deployments SET status=?,endpoint=?,error_text=?,lease_expires_at=NULL,updated_at=? "
            "WHERE deployment_id=? AND worker_id=? AND status=? AND attempt_count=? AND lease_expires_at>?",
            (payload.status,payload.endpoint,payload.error,now.isoformat(),str(deployment_id),str(worker_id),CloudJobState.DEPLOYING.value,payload.attempt,now.isoformat()),
        )
        if updated.rowcount != 1:
            raise HTTPException(409, "Deployment lease is expired or owned by a newer worker attempt")
        _record_cloud_event(db, current["workspace_id"], str(worker_id), "model_deployment.updated", str(deployment_id), {"status": payload.status})
    return {"deployment_id":str(deployment_id),"status":payload.status,"endpoint":payload.endpoint,"error":payload.error}


@router.get("/overview")
async def cloud_overview(request: Request, user: UserRecord = Depends(require_active_user)):
    """Aggregate live local observations and explicitly labeled provider states."""
    status = await cloud_status(user)
    metrics = host_metrics()
    metrics["gpu"]["registered_workers"] = status["compute"]["registered_workers"]
    metrics["gpu"]["online_workers"] = status["compute"]["online_workers"]
    metrics["gpu"]["utilization_status"] = "not_reported_by_worker_protocol"
    _record_metric_sample(_workspace(user), metrics)
    return {
        "observed_at": metrics["observed_at"],
        "control_plane": status["control_plane"],
        "uptime_seconds": metrics["uptime_seconds"],
        "resources": metrics,
        "services": status["services"],
        "compute": status["compute"],
        "models": status["models"],
        "database": status["database"],
        "storage": status["storage"],
        "alerts": _cloud_alerts(status) + _active_metric_alerts(_workspace(user)),
        "limitations": ["CPU utilization is unavailable on this host adapter.", "GPU utilization is not reported by the worker protocol.", "Provider deployment and billing data are not connected."],
    }


def _cloud_alerts(status: dict) -> list[dict[str, str]]:
    alerts = []
    if status["compute"]["registered_workers"] and not status["compute"]["online_workers"]:
        alerts.append({"severity": "warning", "code": "workers_offline", "message": "Registered compute workers are offline."})
    if status["database"]["postgres_target_configured"] and status["database"]["postgres_connectivity"] != "reachable":
        alerts.append({"severity": "error", "code": "postgres_unreachable", "message": "Configured cloud PostgreSQL target is unreachable."})
    if status["storage"]["status"] == "configured" and status["storage"]["object_storage_connectivity"] != "reachable":
        alerts.append({"severity": "error", "code": "object_storage_unreachable", "message": "Configured object storage is unreachable."})
    return alerts


@router.get("/infrastructure")
async def cloud_infrastructure(user: UserRecord = Depends(require_active_user)):
    _init()
    with _connect() as db:
        rows = db.execute("SELECT worker_id,name,status,gpu_name,gpu_memory_mb,driver,runtime,last_seen FROM gpu_workers WHERE workspace_id=? ORDER BY created_at DESC", (_workspace(user),)).fetchall()
    workers = []
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=90)
    for row in rows:
        worker = dict(row)
        fresh = bool(worker["last_seen"] and datetime.fromisoformat(worker["last_seen"]) >= cutoff)
        worker["status"] = "online" if worker["status"] == "online" and fresh else "offline"
        workers.append(worker)
    return {"host": host_metrics(), "workers": workers, "container_runtime": {"status": "not_probed", "detail": "Container inventory requires an installed, explicitly configured runtime adapter."}}


@router.get("/services")
async def cloud_services(user: UserRecord = Depends(require_active_user)):
    status = await cloud_status(user)
    return {
        "services": [
            {"id": name, "status": value, "operations": [], "operation_support": "read_only_or_unsupported"}
            for name, value in status["services"].items()
        ],
        "unsupported_operations": ["start", "stop", "restart", "remote logs", "remote configuration"],
    }


@router.get("/models/status")
async def cloud_model_status(user: UserRecord = Depends(require_active_user)):
    try:
        provider = OpenAICompatibleProvider.from_env()
    except (ValueError, TypeError):
        provider = None
    if provider is None:
        return {"configured": False, "connectivity": "not_configured", "models": [], "diagnostic": "Model provider configuration is missing or invalid."}
    connectivity = await provider.check_connectivity()
    available = await provider.list_available_models() if connectivity == "reachable" else []
    return {
        "configured": True,
        "provider_id": provider.provider_id,
        "configured_model": provider.model_id,
        "connectivity": connectivity,
        "configured_model_available": provider.model_id in available,
        "models": [{"id": model, "availability": "reported_by_provider"} for model in available],
        "installation_operations": "unsupported",
    }


@router.get("/monitoring")
async def cloud_monitoring(request: Request, user: UserRecord = Depends(require_active_user)):
    overview = await cloud_overview(request, user)
    events = await cloud_audit_events(25, user)
    return {
        "observed_at": overview["observed_at"],
        "metrics": overview["resources"],
        "metrics_history": _recent_metric_samples(_workspace(user)),
        "metrics_sampling": "background_collector_and_request_fallback; at_most_once_per_minute_per_workspace",
        "alerts": overview["alerts"],
        "events": events,
        "event_status": "recent tenant-scoped cloud control events; task event history remains available through task APIs",
    }


@router.get("/usage")
async def cloud_usage(request: Request, user: UserRecord = Depends(require_active_user)):
    metrics = host_metrics()
    raw_quota = os.getenv("TIGER_TASKS_PER_WORKSPACE_MONTH", "").strip()
    try:
        quota = int(raw_quota) if raw_quota else None
        if quota is not None and not 1 <= quota <= 1_000_000:
            raise ValueError
    except ValueError as error:
        raise HTTPException(status_code=503, detail="Task quota configuration is invalid") from error
    period = datetime.now(timezone.utc).strftime("%Y-%m")
    store = getattr(request.app.state, "task_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Account store is not ready")
    tasks_created = store.task_usage(user.workspace_id, period)
    return {
        "scope": "shared_api_host_observation",
        "storage": metrics["disk_bytes"],
        "network": metrics["network"],
        "cpu": metrics["cpu"],
        "memory_bytes": metrics["memory_bytes"],
        "gpu": metrics["gpu"],
        "tenant_quotas": {"period": period, "metric": "task_creations", "limit": quota, "used": tasks_created, "remaining": max(0, quota - tasks_created) if quota is not None else None, "enforcement": "atomic_on_task_creation" if quota is not None else "unlimited_not_configured"},
        "provider_costs": "unavailable",
        "paid_provisioning": "not_supported",
    }


@router.get("/settings")
async def cloud_settings(user: UserRecord = Depends(require_active_user)):
    model = bool(os.getenv("TIGER_AI_MODEL_BASE_URL", "").strip() and os.getenv("TIGER_AI_MODEL_NAME", "").strip())
    return {
        "model_provider_configured": model,
        "postgres_control_store_configured": bool(os.getenv("TIGER_CLOUD_POSTGRES_URL", "").strip()),
        "postgres_task_store_configured": bool(os.getenv("TIGER_AI_POSTGRES_URL", "").strip()),
        "object_storage_configured": _object_storage_configured(),
        "worker_enabled": os.getenv("TIGER_AI_ENABLE_WORKER", "").strip().lower() == "true",
        "configuration_mutation": "unsupported; use the deployment secret store and restart policy",
        "secrets_returned": False,
    }


@router.get("/networking")
async def cloud_networking(user: UserRecord = Depends(require_active_user)):
    allowed = os.getenv("TIGER_AI_RESEARCH_ALLOWED_DOMAINS", "").split(",")
    proxy = os.getenv("TIGER_AI_RESEARCH_PROXY_URL", "").strip()
    return {
        "egress_proxy_configured": bool(proxy),
        "allowed_host_count": len([host for host in allowed if host.strip()]),
        "proxy_url_returned": False,
        "network_counters": host_metrics()["network"],
        "domain_tls_inventory": "not_configured",
        "direct_egress_enforcement": "requires external firewall verification",
    }


@router.get("/security")
async def cloud_security(user: UserRecord = Depends(require_active_user)):
    return {
        "authenticated": True,
        "workspace_isolation": "enforced_by_authenticated_workspace_scoped_routes",
        "role_management": "not_implemented",
        "secret_values_returned": False,
        "audit_sink": "tenant_scoped_cloud_control_database",
        "recent_control_events": await cloud_audit_events(25, user),
        "destructive_cloud_operations": "unsupported",
        "session_token_revocation": "supported_by_account_logout",
    }


@router.get("/alerts")
async def cloud_alert_history(
    status: Literal["active", "resolved", "all"] = "all",
    limit: int = Query(default=50, ge=1, le=100),
    user: UserRecord = Depends(require_active_user),
):
    """Return bounded, tenant-scoped persistent metric alert history."""
    _init()
    query = """SELECT alert_id,severity,code,message,status,first_seen,last_seen,
                      resolved_at,details
               FROM cloud_alerts WHERE workspace_id=?"""
    params = [_workspace(user)]
    if status != "all":
        query += " AND status=?"
        params.append(status)
    query += " ORDER BY last_seen DESC LIMIT ?"
    params.append(limit)

    with _connect() as db:
        rows = db.execute(query, tuple(params)).fetchall()

    return {
        "alerts": [
            {**dict(row), "details": json.loads(row["details"])}
            for row in rows
        ],
        "status": status,
        "count": len(rows),
        "limit": limit,
    }


@router.get("/notifications")
async def cloud_notification_history(
    status: Literal["unread", "all"] = "unread",
    limit: int = Query(default=50, ge=1, le=100),
    user: UserRecord = Depends(require_active_user),
):
    _init()
    query = """SELECT notification_id,alert_id,event_type,severity,code,
                      message,created_at,read_at
               FROM cloud_alert_notifications WHERE workspace_id=?"""
    params = [_workspace(user)]
    if status == "unread":
        query += " AND read_at IS NULL"
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    with _connect() as db:
        rows = db.execute(query, tuple(params)).fetchall()
    return {
        "notifications": [dict(row) for row in rows],
        "status": status,
        "count": len(rows),
        "limit": limit,
    }


@router.post("/notifications/{notification_id}/read")
async def cloud_mark_notification_read(
    notification_id: str,
    user: UserRecord = Depends(require_active_user),
):
    _init()
    workspace_id = _workspace(user)
    with _connect() as db:
        db.execute(
            """UPDATE cloud_alert_notifications
               SET read_at=COALESCE(read_at,?)
               WHERE notification_id=? AND workspace_id=?""",
            (_now(), notification_id, workspace_id),
        )
        row = db.execute(
            """SELECT notification_id,alert_id,event_type,severity,code,
                      message,created_at,read_at
               FROM cloud_alert_notifications
               WHERE notification_id=? AND workspace_id=?""",
            (notification_id, workspace_id),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    return {"notification": dict(row)}


@router.get("/audit/events")
async def cloud_audit_events(limit: int = Query(default=50, ge=1, le=100), user: UserRecord = Depends(require_active_user)):
    _init()
    with _connect() as db:
        rows = db.execute(
            "SELECT event_id,actor_id,event_type,resource_id,details,created_at FROM cloud_audit_events WHERE workspace_id=? ORDER BY event_id DESC LIMIT ?",
            (_workspace(user), limit),
        ).fetchall()
    return [
        {**dict(row), "details": json.loads(row["details"])}
        for row in rows
    ]
