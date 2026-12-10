"""TIGER CLOUD control-plane API.

Workspace-scoped registry for GPU workers and model deployment intents.
GPU workers must explicitly register and heartbeat; configured URLs alone are
never reported as live compute. Model serving remains on a separately managed
OpenAI-compatible runtime until a worker adapter is installed.
"""
from __future__ import annotations
import hashlib, os, secrets, sqlite3
from datetime import datetime, timezone, timedelta
from pathlib import Path
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, text as sql_text
from .auth import UserRecord, require_user
from .openai_compatible import OpenAICompatibleProvider
from .object_storage import ObjectStorageNotConfigured, S3ObjectStorage
from .database import connect_database

router = APIRouter(prefix="/cloud", tags=["cloud"])
def require_active_user(request: Request, user: UserRecord = Depends(require_user)) -> UserRecord:
    store = getattr(request.app.state, "task_store", None)
    if store is None:
        raise HTTPException(503, "Account store is not ready")
    version = store.get_token_version(user.user_id, user.workspace_id)
    if version is None or version != user.token_version:
        raise HTTPException(401, "Session has been revoked or account no longer exists")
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
        db.execute("CREATE INDEX IF NOT EXISTS idx_model_deployments_workspace ON model_deployments(workspace_id,created_at)")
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
class WorkerCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    endpoint: str | None = Field(default=None, max_length=500)
class WorkerHeartbeat(BaseModel):
    gpu_name: str = Field(min_length=2, max_length=120)
    gpu_memory_mb: int = Field(gt=0, le=2_000_000)
    driver: str | None = Field(default=None, max_length=100)
    runtime: str | None = Field(default=None, max_length=100)
class DeploymentStatusUpdate(BaseModel):
    status: str = Field(pattern="^(deploying|running|failed)$")
    endpoint: str | None = Field(default=None, max_length=500)
    error: str | None = Field(default=None, max_length=1000)

class ModelDeploymentCreate(BaseModel):
    model_id: str = Field(min_length=1, max_length=200)
    runtime: str = Field(default="ollama", pattern="^(ollama|vllm|openai_compatible)$")
    worker_id: UUID | None = None
@router.get("/status")
async def cloud_status(request: Request, user: UserRecord = Depends(require_active_user)):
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
        rows=db.execute("SELECT deployment_id,model_id,runtime,worker_id,status,endpoint,error_text,created_at,updated_at FROM model_deployments WHERE workspace_id=? ORDER BY created_at DESC",(_workspace(user),)).fetchall()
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
        job=db.execute("SELECT deployment_id,model_id,runtime FROM model_deployments WHERE worker_id=? AND status='queued' ORDER BY created_at LIMIT 1",(str(worker_id),)).fetchone()
        if job is None:return {"job":None}
        db.execute("UPDATE model_deployments SET status='deploying',updated_at=? WHERE deployment_id=? AND status='queued'",(now,job["deployment_id"]))
        return {"job":dict(job)}
@router.post("/gpu/workers/{worker_id}/jobs/{deployment_id}/status")
async def update_worker_job(worker_id: UUID,deployment_id: UUID,payload: DeploymentStatusUpdate,authorization: str | None = Header(default=None)):
    _init()
    with _connect() as db:
        _authenticate_worker(db,worker_id,authorization)
        row=db.execute("SELECT deployment_id FROM model_deployments WHERE deployment_id=? AND worker_id=?",(str(deployment_id),str(worker_id))).fetchone()
        if row is None:raise HTTPException(404,"Deployment not found for this worker")
        db.execute("UPDATE model_deployments SET status=?,endpoint=?,error_text=?,updated_at=? WHERE deployment_id=?",(payload.status,payload.endpoint,payload.error,_now(),str(deployment_id)))
    return {"deployment_id":str(deployment_id),"status":payload.status,"endpoint":payload.endpoint,"error":payload.error}
