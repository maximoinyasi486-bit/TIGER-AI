"""Authenticated TIGER AI API with workspace-scoped tasks and checkpoints."""
import asyncio,json,os,traceback
from datetime import datetime,timedelta,timezone
from pathlib import Path
from uuid import UUID
from fastapi import Depends,FastAPI,HTTPException,Query,Request
from pydantic import BaseModel,Field,SecretStr,ConfigDict
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
import httpx
from .cloud import router as cloud_router, cloud_metrics_collector
from fastapi.responses import FileResponse,StreamingResponse
from .auth import LoginRequest,RegisterRequest,UserRecord,hash_password,issue_token,require_user,verify_password
from .auth_rate_limit import AuthRateLimiter
from .email_service import EmailDeliveryError,EmailDeliveryUnavailable,send_verification_email
import hashlib,secrets
from .tasking import CheckpointCreate,TaskCheckpoint,TaskCreate,TaskRecord,TaskStatus,ExecutionBudget,transition_task
from .approvals import ApprovalDecision,ApprovalRequest
from .task_store import ApprovalNotFoundError,CheckpointNotFoundError,PlanNotFoundError,PostgresTaskStore,SQLiteTaskStore,TaskNotFoundError,TaskQuotaExceeded,UserAlreadyExistsError
from .planning import InvalidPlanError,ModelBackedPlanner,PlanningEngine,TaskPlan
from .providers import ModelRequest,ModelRouter,NoModelProviderError
from .openai_compatible import OpenAICompatibleProvider,ProviderRequestError
from .tool_gateway import ToolGateway
from .workspace_files import register_workspace_file_tools
from .document_files import register_workspace_document_tool
from .workspace_artifacts import WorkspaceArtifactStore,MAX_ARTIFACT_BYTES,register_workspace_artifact_tools
from .object_storage import ObjectStorageSettings,S3ObjectStorage
from .worker import TaskWorker
from .supervisor import create_plan_task_executor
from .memory import MemoryCreate,ProjectMemory
from .research import research_fetcher_from_env,register_research_tool
from .browser import register_browser_tool
from .connectors import ConnectorStore,ConnectorEncryptionNotConfigured,ConnectorNotFoundError
from .scheduled_tasks import ScheduleInput,ScheduleStore
app=FastAPI(title="TIGER AI API",description="Manus + Codex autonomous agent platform",version="0.6.0")
app.include_router(cloud_router)
def create_task_store():
 postgres_url=os.getenv("TIGER_AI_POSTGRES_URL","").strip()
 if postgres_url:
  return PostgresTaskStore(postgres_url)
 return SQLiteTaskStore(os.getenv("TIGER_AI_DATABASE_PATH","data/tiger_ai.sqlite3"))
@app.on_event("startup")
async def initialize_task_store():
 app.state.auth_rate_limiter=AuthRateLimiter()
 if getattr(app.state,"task_store",None) is None:
  app.state.task_store=create_task_store()
 app.state.schedule_store=ScheduleStore(os.getenv("TIGER_AI_POSTGRES_URL","").strip() or os.getenv("TIGER_AI_DATABASE_PATH","data/tiger_ai.sqlite3"))
 if getattr(app.state,"tool_gateway",None) is None:
  gateway=ToolGateway()
  workspace_files=register_workspace_file_tools(gateway,os.getenv("TIGER_AI_WORKSPACE_ROOT"))
  storage_settings=ObjectStorageSettings.from_env()
  object_storage=S3ObjectStorage(storage_settings) if storage_settings is not None else None
  artifact_store=WorkspaceArtifactStore(workspace_files,object_storage)
  register_workspace_document_tool(gateway,workspace_files,artifact_store)
  register_workspace_artifact_tools(gateway,artifact_store)
  app.state.workspace_files=workspace_files
  app.state.artifact_store=artifact_store
  research_fetcher=research_fetcher_from_env()
  if research_fetcher is not None:
   try:model_provider=OpenAICompatibleProvider.from_env()
   except ValueError:model_provider=None
   synthesis_router=ModelRouter([model_provider]) if model_provider is not None else None
   register_research_tool(gateway,research_fetcher,synthesis_router=synthesis_router,artifact_store=artifact_store)
   app.state.browser_sessions=register_browser_tool(gateway,research_fetcher)
  app.state.research_fetcher=research_fetcher
  app.state.tool_gateway=gateway
 if os.getenv("TIGER_AI_ENABLE_WORKER","").strip().lower()=="true" and getattr(app.state,"worker_task",None) is None:
  poll_seconds=float(os.getenv("TIGER_AI_WORKER_POLL_SECONDS","0.5"))
  if not 0.05<=poll_seconds<=30:
   raise RuntimeError("TIGER_AI_WORKER_POLL_SECONDS must be between 0.05 and 30")
  stop_event=asyncio.Event()
  executor=create_plan_task_executor(app.state.task_store,app.state.tool_gateway,os.getenv("TIGER_AI_WORKSPACE_ROOT"))
  worker=TaskWorker(app.state.task_store,executor)
  app.state.worker=worker
  app.state.worker_stop=stop_event
  app.state.worker_task=asyncio.create_task(worker.serve(stop_event,idle_sleep_seconds=poll_seconds))
 cloud_task=getattr(app.state,"cloud_metrics_task",None)
 if cloud_task is None or cloud_task.done():
  app.state.cloud_metrics_stop=asyncio.Event()
  app.state.cloud_metrics_task=asyncio.create_task(
   cloud_metrics_collector(app.state.cloud_metrics_stop, app.state.task_store)
  )
 if getattr(app.state,"schedule_worker_task",None) is None:
  app.state.schedule_worker_stop=asyncio.Event()
  app.state.schedule_worker_task=asyncio.create_task(schedule_worker(app.state.schedule_worker_stop))

@app.on_event("shutdown")
async def stop_background_worker():
 cloud_stop=getattr(app.state,"cloud_metrics_stop",None)
 cloud_task=getattr(app.state,"cloud_metrics_task",None)
 if cloud_stop is not None: cloud_stop.set()
 if cloud_task is not None: await cloud_task
 for attribute in ("cloud_metrics_stop", "cloud_metrics_task"):
  if hasattr(app.state, attribute): delattr(app.state, attribute)
 schedule_stop=getattr(app.state,"schedule_worker_stop",None)
 schedule_task=getattr(app.state,"schedule_worker_task",None)
 if schedule_stop is not None:schedule_stop.set()
 if schedule_task is not None:await schedule_task
 stop_event=getattr(app.state,"worker_stop",None)
 worker_task=getattr(app.state,"worker_task",None)
 if stop_event is not None:
  stop_event.set()
 if worker_task is not None:
  await worker_task
def get_store(request):
 store=getattr(request.app.state,"task_store",None)
 if store is None:
  store=create_task_store();request.app.state.task_store=store
 return store
def get_planning_engine(request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 try:provider=OpenAICompatibleProvider.from_env()
 except ValueError as e:raise HTTPException(status_code=503,detail="Model provider configuration is invalid") from e
 gateway=getattr(app.state,"tool_gateway",None)
 available_tools=tuple(
  {"name":spec.name,"description":spec.description,"risk":spec.risk.value,"requires_approval":spec.requires_approval}
  for spec in gateway.describe()
 ) if gateway is not None else ()
 memory=store.list_memory(user.user_id,user.workspace_id,limit=20)
 memory_context=tuple({"key":item.key,"value":item.value,"category":item.category} for item in memory)
 return PlanningEngine(ModelBackedPlanner(ModelRouter([provider] if provider else []),available_tools=available_tools,project_memory=memory_context))
def verify_active_user(user,store):
 version=store.get_token_version(user.user_id,user.workspace_id)
 if version is None:raise HTTPException(status_code=401,detail="Account no longer exists")
 if version!=user.token_version:raise HTTPException(status_code=401,detail="Session has been revoked")
@app.get("/",include_in_schema=False)
async def dashboard():
 return FileResponse(Path(__file__).with_name("static")/"dashboard.html",media_type="text/html")
@app.get("/health")
async def health():return {"status":"ok","service":"tiger-ai-api","version":"0.6.0"}
@app.get("/system/providers/status",tags=["system"])
async def provider_status(request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 try:
  provider=OpenAICompatibleProvider.from_env()
  configuration_error=False
 except (ValueError,TypeError):
  provider=None;configuration_error=True
 gateway=getattr(request.app.state,"tool_gateway",None)
 tool_names={spec.name for spec in gateway.describe()} if gateway is not None else set()
 return {
  "model_provider":{
   "configured":provider is not None,
   "provider_id":provider.provider_id if provider is not None else None,
   "model_id":provider.model_id if provider is not None else None,
   "connectivity":await provider.check_connectivity() if provider is not None else "not_checked",
   "available_models":await provider.list_available_models() if provider is not None else [],
   "configured_model_listed":(provider.model_id in await provider.list_available_models()) if provider is not None else False,
   "configuration_error":configuration_error,
  },
  "capabilities":{
   "structured_planning":"configured_model_required",
   "research_fetch":"research.fetch_page" in tool_names,
   "research_search":"research.search_web" in tool_names,
   "research_synthesis":"research.synthesize_dossier" in tool_names,
   "browser_navigation":"browser.open_page" in tool_names,
  },
  "worker":{
   "enabled":os.getenv("TIGER_AI_ENABLE_WORKER","").strip().lower()=="true",
   "running":getattr(request.app.state,"worker_task",None) is not None and not getattr(request.app.state,"worker_task").done(),
  },
  "secrets_exposed":False,
 }
class EmailVerificationConfirm(BaseModel):
 token: str = Field(min_length=40,max_length=128)

class EmailChangeRequest(BaseModel):
 email: str = Field(min_length=5,max_length=254)
 password: str = Field(min_length=1,max_length=256)

class GeneralSettings(BaseModel):
 model_config=ConfigDict(extra="forbid")
 theme: str = Field(default="dark",pattern="^(dark|light|system)$")
 language: str = Field(default="en",pattern="^(en|sw)$")
 timezone: str = Field(default="UTC",min_length=1,max_length=64)
 enter_to_send: bool = True

@app.get("/settings/general",tags=["settings"])
async def get_general_settings(request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 result=store.get_settings(user.user_id,user.workspace_id)
 return {"preferences":{"theme":"dark","language":"en","timezone":"UTC","enter_to_send":True,**result["preferences"]},"updated_at":result["updated_at"],"session":{"email":user.email or None,"authenticated":True,"secrets_exposed":False}}

@app.put("/settings/general",tags=["settings"])
async def save_general_settings(payload:GeneralSettings,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 try: ZoneInfo(payload.timezone)
 except (ZoneInfoNotFoundError,ValueError): raise HTTPException(status_code=422,detail="Unknown IANA timezone")
 saved=store.save_settings(user.user_id,user.workspace_id,payload.model_dump(),datetime.now(timezone.utc).isoformat())
 return {**saved,"session":{"email":user.email or None,"authenticated":True,"secrets_exposed":False}}

@app.get("/project/blueprint")
async def project_blueprint():
 with Path(__file__).with_name("project_blueprint.json").open(encoding="utf-8") as f:return json.load(f)
@app.post("/auth/register",status_code=201,tags=["auth"])
async def register(payload:RegisterRequest,request:Request):
 ip=request.client.host if request.client else "unknown"
 retry=request.app.state.auth_rate_limiter.register(ip)
 if retry:raise HTTPException(status_code=429,detail="Too many registration attempts. Try again later.",headers={"Retry-After":str(retry)})
 store=get_store(request);now=datetime.now(timezone.utc).isoformat()
 try:uid,wid=store.create_user(payload.email,hash_password(payload.password),now)
 except UserAlreadyExistsError as e:raise HTTPException(status_code=409,detail="Account already exists") from e
 user=UserRecord(user_id=uid,workspace_id=wid,email=payload.email.strip().lower())
 return {"access_token":issue_token(user),"token_type":"bearer","user":user.model_dump(mode="json")}
@app.post("/auth/login",tags=["auth"])
async def login(payload:LoginRequest,request:Request):
 ip=request.client.host if request.client else "unknown"
 row=get_store(request).get_user_by_email(payload.email)
 if row is None or not verify_password(payload.password,row["password_hash"]):
  retry=request.app.state.auth_rate_limiter.login_failure(ip,payload.email)
  if retry:raise HTTPException(status_code=429,detail="Too many login attempts. Try again later.",headers={"Retry-After":str(retry)})
  raise HTTPException(status_code=401,detail="Invalid email or password")
 request.app.state.auth_rate_limiter.login_success(ip,payload.email)
 user=UserRecord(user_id=UUID(row["user_id"]),workspace_id=UUID(row["workspace_id"]),email=row["email"],token_version=row["token_version"])
 return {"access_token":issue_token(user),"token_type":"bearer","user":user.model_dump(mode="json")}
@app.post("/auth/email/verification-request",tags=["auth"])
async def request_email_verification(request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 identity=store.get_account_identity(user.user_id,user.workspace_id) or {}
 email=identity.get("email","")
 if identity.get("email_verified"):
  return {"status":"already_verified","message":"If verification is needed, instructions will be sent to the account email.","delivery":"not_needed"}
 now=datetime.now(timezone.utc);raw=secrets.token_urlsafe(32);token_hash=hashlib.sha256(raw.encode("ascii")).hexdigest()
 lifetime=int(os.getenv("TIGER_AI_EMAIL_VERIFICATION_TTL_SECONDS","1800"))
 if not 300<=lifetime<=7200:lifetime=1800
 result=store.issue_email_verification(user.user_id,user.workspace_id,email,token_hash,now.isoformat(),(now+timedelta(seconds=lifetime)).isoformat())
 if result in {"missing","mismatch","verified"}:
  return {"status":"accepted","message":"If verification is needed, instructions will be sent to the account email.","delivery":"not_available"}
 if result=="rate_limited":
  return {"status":"accepted","message":"If verification is needed, instructions will be sent to the account email.","delivery":"rate_limited"}
 base=os.getenv("TIGER_AI_PUBLIC_BASE_URL",str(request.base_url)).rstrip("/")
 link=base+"/#/verify-email?token="+raw
 try:
  await asyncio.to_thread(send_verification_email,email,link)
  delivery="sent"
 except EmailDeliveryUnavailable:
  delivery="unavailable"
 except EmailDeliveryError:
  delivery="failed"
 return {"status":"accepted","message":"If verification is needed, instructions will be sent to the account email.","delivery":delivery}

@app.post("/auth/email/confirm",tags=["auth"])
async def confirm_email_verification(payload:EmailVerificationConfirm,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 token_hash=hashlib.sha256(payload.token.encode("utf-8")).hexdigest()
 result=store.consume_email_verification(user.user_id,user.workspace_id,token_hash,datetime.now(timezone.utc).isoformat())
 if result!="verified":raise HTTPException(status_code=400,detail="Verification link is invalid, expired, already used, or unavailable")
 return {"status":"verified","email_verified":True}

@app.post("/auth/email/change",tags=["auth"])
async def change_account_email(payload:EmailChangeRequest,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 identity=store.get_account_identity(user.user_id,user.workspace_id) or {}
 row=store.get_user_by_email(identity.get("email",""))
 if row is None or not verify_password(payload.password,row["password_hash"]):raise HTTPException(status_code=401,detail="Current password is invalid")
 email=payload.email.strip().lower()
 if "@" not in email or email.startswith("@") or email.endswith("@"):
  raise HTTPException(status_code=422,detail="Enter a valid email address")
 try:
  if not store.set_account_email(user.user_id,user.workspace_id,email):raise HTTPException(status_code=401,detail="Account no longer exists")
 except UserAlreadyExistsError as error:raise HTTPException(status_code=409,detail="Email address is already in use") from error
 except Exception as error:
  if getattr(error,"sqlstate",None)=="23505" or isinstance(error,__import__("sqlite3").IntegrityError):raise HTTPException(status_code=409,detail="Email address is already in use") from error
  raise
 return {"status":"updated","email_verified":False,"message":"Request a new verification message to verify this address."}

@app.post("/auth/logout",status_code=204,tags=["auth"])
async def logout(request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 if store.revoke_user_tokens(user.user_id,user.workspace_id) is None:raise HTTPException(status_code=401,detail="Account no longer exists")
 return None
@app.get("/auth/me",tags=["auth"])
async def me(request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 identity=store.get_account_identity(user.user_id,user.workspace_id) or {}
 account=user.model_dump(mode="json")
 account.update(email=identity.get("email"),email_verified=identity.get("email_verified",False),developer_access=identity.get("email","").strip().casefold()=="maximoinyasi486@gmail.com" and identity.get("email_verified",False))
 return account
@app.post("/tasks/{task_id}/plan",response_model=TaskPlan,tags=["planning"])
async def create_task_plan(task_id:UUID,request:Request,engine:PlanningEngine=Depends(get_planning_engine),user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 try:
  task=store.get(task_id,user.user_id,user.workspace_id)
  if task.status!=TaskStatus.QUEUED:raise HTTPException(status_code=409,detail="Only queued tasks can be planned")
  plan=await engine.plan(task)
  return store.save_plan(plan,user.user_id,user.workspace_id,datetime.now(timezone.utc))
 except TaskNotFoundError as e:raise HTTPException(status_code=404,detail="Task not found") from e
 except NoModelProviderError as e:
  store.record_failure("planning",e,task_id=task_id,owner_id=user.user_id,workspace_id=user.workspace_id,traceback_text=traceback.format_exc())
  raise HTTPException(status_code=503,detail=str(e)) from e
 except ProviderRequestError as e:
  store.record_failure("planning",e,task_id=task_id,owner_id=user.user_id,workspace_id=user.workspace_id,traceback_text=traceback.format_exc())
  raise HTTPException(status_code=502,detail=str(e)) from e
 except InvalidPlanError as e:
  store.record_failure("planning",e,task_id=task_id,owner_id=user.user_id,workspace_id=user.workspace_id,traceback_text=traceback.format_exc())
  raise HTTPException(status_code=422,detail=str(e)) from e
 except ValueError as e:raise HTTPException(status_code=409,detail=str(e)) from e
@app.get("/tasks/{task_id}/plan",response_model=TaskPlan,tags=["planning"])
async def get_task_plan(task_id:UUID,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 try:return store.get_plan(task_id,user.user_id,user.workspace_id)
 except TaskNotFoundError as e:raise HTTPException(status_code=404,detail="Task not found") from e
 except PlanNotFoundError as e:raise HTTPException(status_code=404,detail="Task plan not found") from e

def get_artifact_store(request:Request):
 store=getattr(request.app.state,"artifact_store",None)
 if store is None:
  files=getattr(request.app.state,"workspace_files",None)
  if files is None:
   from .workspace_files import WorkspaceFileService
   files=WorkspaceFileService(os.getenv("TIGER_AI_WORKSPACE_ROOT"))
   request.app.state.workspace_files=files
  storage_settings=ObjectStorageSettings.from_env()
  object_storage=S3ObjectStorage(storage_settings) if storage_settings is not None else None
  store=WorkspaceArtifactStore(files,object_storage);request.app.state.artifact_store=store
 return store
@app.post("/artifacts",status_code=201,tags=["artifacts"])
async def upload_artifact(request:Request,filename:str=Query(min_length=1,max_length=180),user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 length=request.headers.get("content-length")
 if length:
  try:
   if int(length)>MAX_ARTIFACT_BYTES:raise HTTPException(status_code=413,detail="Artifact exceeds the 10 MiB upload limit")
  except ValueError as error:
   if isinstance(error,HTTPException):raise
   raise HTTPException(status_code=400,detail="Invalid Content-Length header") from error
 chunks=[];total=0
 async for chunk in request.stream():
  total+=len(chunk)
  if total>MAX_ARTIFACT_BYTES:raise HTTPException(status_code=413,detail="Artifact exceeds the 10 MiB upload limit")
  chunks.append(chunk)
 try:
  return get_artifact_store(request).save({"workspace_id":str(user.workspace_id)},filename,b"".join(chunks))
 except (ValueError,PermissionError) as error:raise HTTPException(status_code=400 if isinstance(error,ValueError) else 403,detail=str(error)) from error
@app.get("/artifacts",tags=["artifacts"])
async def list_artifacts(request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 return get_artifact_store(request).list_artifacts({"workspace_id":str(user.workspace_id)})
@app.get("/artifacts/{artifact_id}/download",tags=["artifacts"])
async def download_artifact(artifact_id:UUID,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 try:
  path,metadata=get_artifact_store(request).get_download({"workspace_id":str(user.workspace_id)},artifact_id)
  return FileResponse(path,media_type=metadata["content_type"],filename=metadata["filename"],content_disposition_type="attachment")
 except FileNotFoundError as error:raise HTTPException(status_code=404,detail="Artifact not found") from error
 except PermissionError as error:raise HTTPException(status_code=403,detail="Artifact access denied") from error

@app.post("/memory",response_model=ProjectMemory,status_code=201,tags=["memory"])
async def save_project_memory(payload:MemoryCreate,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 now=datetime.now(timezone.utc)
 memory=ProjectMemory(key=payload.key,value=payload.value,category=payload.category,created_at=now,updated_at=now,expires_at=now+timedelta(days=payload.retention_days))
 return store.save_memory(memory,user.user_id,user.workspace_id)
@app.get("/memory",response_model=list[ProjectMemory],tags=["memory"])
async def list_project_memory(request:Request,limit:int=Query(default=100,ge=1,le=200),user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 return store.list_memory(user.user_id,user.workspace_id,limit)
@app.delete("/memory/{memory_id}",status_code=204,tags=["memory"])
async def delete_project_memory(memory_id:UUID,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 if not store.delete_memory(memory_id,user.user_id,user.workspace_id):raise HTTPException(status_code=404,detail="Memory item not found")
 return None
@app.delete("/memory",tags=["memory"])
async def clear_project_memory(request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 return {"deleted":store.clear_memory(user.user_id,user.workspace_id)}

@app.get("/failures",tags=["diagnostics"])
async def list_failures(
 request:Request,
 limit:int=Query(default=50,ge=1,le=200),
 user:UserRecord=Depends(require_user),
):
 store=get_store(request);verify_active_user(user,store)
 return store.list_failures(user.user_id,user.workspace_id,limit)

@app.patch("/failures/{failure_id}/status",tags=["diagnostics"])
async def update_failure_status(
 failure_id:UUID,
 payload:dict,
 request:Request,
 user:UserRecord=Depends(require_user),
):
 store=get_store(request);verify_active_user(user,store)
 status=payload.get("status")
 if not isinstance(status,str):
  raise HTTPException(status_code=422,detail="A status string is required")
 try:
  updated=store.update_failure_status(failure_id,user.user_id,user.workspace_id,status)
 except ValueError as error:
  raise HTTPException(status_code=422,detail=str(error)) from error
 if not updated:
  raise HTTPException(status_code=404,detail="Failure not found")
 return {"failure_id":str(failure_id),"status":status}

@app.get("/approvals",response_model=list[ApprovalRequest],tags=["approvals"])
async def list_approvals(request:Request,limit:int=Query(default=50,ge=1,le=200),pending_only:bool=True,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 return store.list_approvals(user.user_id,user.workspace_id,limit,pending_only)
@app.post("/approvals/{approval_id}/decision",response_model=ApprovalRequest,tags=["approvals"])
async def decide_approval(approval_id:UUID,payload:ApprovalDecision,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 try:return store.resolve_approval(approval_id,user.user_id,user.workspace_id,payload.approved)
 except ApprovalNotFoundError as e:raise HTTPException(status_code=404,detail="Approval request not found") from e
 except (TaskNotFoundError,CheckpointNotFoundError,ValueError) as e:raise HTTPException(status_code=409,detail=str(e)) from e

class ConversationCreate(BaseModel):
 title: str = Field(default="New chat",min_length=1,max_length=200)

class ConversationRename(BaseModel):
 title: str = Field(min_length=1,max_length=200)

class ConversationMessageCreate(BaseModel):
 content: str = Field(min_length=1,max_length=20000)

@app.post("/conversations",status_code=201,tags=["conversations"])
async def create_conversation(payload:ConversationCreate,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 return store.create_conversation(user.user_id,user.workspace_id,payload.title)

@app.get("/conversations",tags=["conversations"])
async def list_conversations(request:Request,limit:int=Query(default=50,ge=1,le=100),user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 return store.list_conversations(user.user_id,user.workspace_id,limit)

@app.get("/conversations/{conversation_id}",tags=["conversations"])
async def get_conversation(conversation_id:UUID,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 item=store.get_conversation(conversation_id,user.user_id,user.workspace_id)
 if item is None:raise HTTPException(status_code=404,detail="Conversation not found")
 item["messages"]=store.list_conversation_messages(conversation_id,user.user_id,user.workspace_id)
 return item

@app.patch("/conversations/{conversation_id}",tags=["conversations"])
async def rename_conversation(conversation_id:UUID,payload:ConversationRename,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 item=store.rename_conversation(conversation_id,user.user_id,user.workspace_id,payload.title)
 if item is None:raise HTTPException(status_code=404,detail="Conversation not found")
 return item

@app.delete("/conversations/{conversation_id}",status_code=204,tags=["conversations"])
async def delete_conversation(conversation_id:UUID,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 if not store.delete_conversation(conversation_id,user.user_id,user.workspace_id):
  raise HTTPException(status_code=404,detail="Conversation not found")
 return None

@app.post("/conversations/{conversation_id}/messages",status_code=201,tags=["conversations"])
async def send_conversation_message(conversation_id:UUID,payload:ConversationMessageCreate,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 if store.get_conversation(conversation_id,user.user_id,user.workspace_id) is None:
  raise HTTPException(status_code=404,detail="Conversation not found")
 user_message=store.add_conversation_message(conversation_id,user.user_id,user.workspace_id,"user",payload.content)
 history=store.list_conversation_messages(conversation_id,user.user_id,user.workspace_id,limit=40)
 try:
  provider=OpenAICompatibleProvider.from_env()
 except (ValueError,TypeError):
  raise HTTPException(status_code=503,detail="Model provider configuration is invalid; your message was saved")
 if provider is None:
  raise HTTPException(status_code=503,detail="No model provider is configured; your message was saved")
 try:
  response=await ModelRouter([provider]).generate(ModelRequest(
   system_instruction=(
    "You are TIGER AI, a helpful, multilingual and honest assistant. "
    "Understand and respond naturally in the language used by the user. "
    "If the user writes in Kiswahili, answer in fluent, natural Kiswahili. "
    "If the user writes in English, answer in English. "
    "Support other languages too, and follow an explicitly requested response language. "
    "Understand common spelling mistakes, missing accents, informal wording and typos; "
    "infer the intended meaning when reasonably clear instead of claiming not to understand. "
    "Ask a brief clarification question only when the meaning is genuinely ambiguous. "
    "For factual questions, give a direct, useful answer and distinguish scientific evidence, "
    "religious beliefs and uncertainty where relevant. Never invent facts or claim to have "
    "performed actions you have not performed."
   ),
   prompt=payload.content,
   messages=tuple({"role":m["role"],"content":m["content"]} for m in history),
   max_output_tokens=2048,
  ))
 except NoModelProviderError:
  raise HTTPException(status_code=503,detail="No available model provider; your message was saved")
 except ProviderRequestError:
  raise HTTPException(status_code=502,detail="Model inference failed; your message was saved")
 assistant=store.add_conversation_message(conversation_id,user.user_id,user.workspace_id,"assistant",response.text,response.provider_id,response.model_id)
 return {"user_message":user_message,"assistant_message":assistant}

@app.post("/tasks",response_model=TaskRecord,status_code=201,tags=["tasks"])
async def create_task(payload:TaskCreate,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 raw_quota=os.getenv("TIGER_TASKS_PER_WORKSPACE_MONTH","").strip()
 try: quota=int(raw_quota) if raw_quota else None
 except ValueError as error: raise HTTPException(status_code=503,detail="Task quota configuration is invalid") from error
 if quota is not None and not 1<=quota<=1_000_000: raise HTTPException(status_code=503,detail="Task quota configuration is invalid")
 try:return store.create(TaskRecord(goal=payload.goal,budget=payload.budget),user.user_id,user.workspace_id,monthly_task_quota=quota)
 except TaskQuotaExceeded as error:raise HTTPException(status_code=429,detail=str(error)) from error
@app.get("/tasks",response_model=list[TaskRecord],tags=["tasks"])
async def list_tasks(request:Request,limit:int=Query(default=50,ge=1,le=200),user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store);return store.list(user.user_id,user.workspace_id,limit)
@app.get("/tasks/{task_id}",response_model=TaskRecord,tags=["tasks"])
async def get_task(task_id:UUID,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 try:return store.get(task_id,user.user_id,user.workspace_id)
 except TaskNotFoundError as e:raise HTTPException(status_code=404,detail="Task not found") from e
@app.get("/tasks/{task_id}/events",tags=["tasks"])
async def get_task_events(task_id:UUID,request:Request,after_event_id:int=Query(default=0,ge=0),limit:int=Query(default=50,ge=1,le=200),user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 try:return store.events(task_id,user.user_id,user.workspace_id,after_event_id,limit)
 except TaskNotFoundError as e:raise HTTPException(status_code=404,detail="Task not found") from e
@app.get("/tasks/{task_id}/events/stream",tags=["tasks"])
async def stream_task_events(
 task_id:UUID,request:Request,after_event_id:int=Query(default=0,ge=0),
 user:UserRecord=Depends(require_user),
):
 store=get_store(request);verify_active_user(user,store)
 try:store.get(task_id,user.user_id,user.workspace_id)
 except TaskNotFoundError as e:raise HTTPException(status_code=404,detail="Task not found") from e
 async def event_stream():
  cursor=after_event_id
  loop=asyncio.get_running_loop()
  started=loop.time();last_keepalive=started
  while loop.time()-started<300:
   if await request.is_disconnected():break
   try:
    try:verify_active_user(user,store)
    except HTTPException:break
    page=store.events(task_id,user.user_id,user.workspace_id,cursor,100)
    for event in page["events"]:
     cursor=event["event_id"]
     yield f"id: {cursor}\nevent: task_event\ndata: {json.dumps(event,separators=(',',':'),ensure_ascii=False)}\n\n"
    task=store.get(task_id,user.user_id,user.workspace_id)
   except TaskNotFoundError:
    break
   if task.status in {TaskStatus.SUCCEEDED,TaskStatus.FAILED,TaskStatus.CANCELLED}:
    state=json.dumps({"task_id":str(task_id),"status":task.status.value},separators=(",",":"))
    yield f"event: task_state\ndata: {state}\n\n"
    break
   now=loop.time()
   if now-last_keepalive>=15:
    yield ": keep-alive\n\n"
    last_keepalive=now
   await asyncio.sleep(1)
 return StreamingResponse(
  event_stream(),media_type="text/event-stream",
  headers={"Cache-Control":"no-cache, no-transform","X-Accel-Buffering":"no","Connection":"keep-alive"},
 )
@app.post("/tasks/{task_id}/checkpoints",response_model=TaskCheckpoint,status_code=201,tags=["tasks"])
async def create_checkpoint(task_id:UUID,payload:CheckpointCreate,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 if len(json.dumps(payload.state,ensure_ascii=False).encode("utf-8"))>65536:raise HTTPException(status_code=413,detail="Checkpoint state exceeds 64 KiB")
 try:
  task=store.get(task_id,user.user_id,user.workspace_id)
  if task.status in {TaskStatus.SUCCEEDED,TaskStatus.FAILED,TaskStatus.CANCELLED}:raise HTTPException(status_code=409,detail="Cannot checkpoint a terminal task")
  return store.create_checkpoint(task_id,user.user_id,user.workspace_id,payload.state,datetime.now(timezone.utc))
 except TaskNotFoundError as e:raise HTTPException(status_code=404,detail="Task not found") from e
@app.get("/tasks/{task_id}/checkpoints",response_model=list[TaskCheckpoint],tags=["tasks"])
async def list_checkpoints(task_id:UUID,request:Request,limit:int=Query(default=20,ge=1,le=100),user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 try:return store.list_checkpoints(task_id,user.user_id,user.workspace_id,limit)
 except TaskNotFoundError as e:raise HTTPException(status_code=404,detail="Task not found") from e
@app.post("/tasks/{task_id}/resume",response_model=TaskRecord,tags=["tasks"])
async def resume_task(task_id:UUID,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 try:
  task=store.get(task_id,user.user_id,user.workspace_id)
  if task.status!=TaskStatus.FAILED:raise HTTPException(status_code=409,detail="Only failed tasks can be resumed from a checkpoint")
  checkpoint=store.latest_checkpoint(task_id,user.user_id,user.workspace_id)
  resumed=transition_task(task,TaskStatus.QUEUED).model_copy(update={"resume_checkpoint_id":checkpoint.checkpoint_id})
  return store.update(resumed,"task.resumed",user.user_id,user.workspace_id)
 except TaskNotFoundError as e:raise HTTPException(status_code=404,detail="Task not found") from e
 except CheckpointNotFoundError as e:raise HTTPException(status_code=409,detail="No checkpoint is available to resume") from e
 except ValueError as e:raise HTTPException(status_code=409,detail=str(e)) from e
@app.post("/tasks/{task_id}/cancel",response_model=TaskRecord,tags=["tasks"])
async def cancel_task(task_id:UUID,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 try:
  task=store.get(task_id,user.user_id,user.workspace_id)
  return store.update(transition_task(task,TaskStatus.CANCELLED),"task.cancelled",user.user_id,user.workspace_id)
 except TaskNotFoundError as e:raise HTTPException(status_code=404,detail="Task not found") from e
 except ValueError as e:raise HTTPException(status_code=409,detail=str(e)) from e


# CONNECTORS_API_V1
class ConnectorCreate(BaseModel):
    provider: str = Field(min_length=2,max_length=40,pattern=r"^[a-z][a-z0-9_-]{1,39}$")
    display_name: str = Field(min_length=1,max_length=120)
    credential: SecretStr
    scopes: list[str] = Field(default_factory=list,max_length=100)


def get_connector_store(request: Request):
    store = getattr(request.app.state,"connector_store",None)
    if store is None:
        postgres_url = os.getenv("TIGER_AI_POSTGRES_URL","").strip()
        database_url = postgres_url or os.getenv("TIGER_AI_DATABASE_PATH","data/tiger_ai.sqlite3")
        store = ConnectorStore(database_url)
        request.app.state.connector_store = store
    return store


@app.post("/connectors",status_code=201,tags=["connectors"])
async def create_connector(
    payload: ConnectorCreate,
    request: Request,
    user: UserRecord = Depends(require_user),
):
    task_store = get_store(request)
    verify_active_user(user,task_store)
    try:
        return get_connector_store(request).create(
            user.user_id,user.workspace_id,payload.provider,
            payload.display_name,payload.credential.get_secret_value(),
            payload.scopes,
        )
    except ConnectorEncryptionNotConfigured as error:
        raise HTTPException(status_code=503,detail="Connector encryption is not configured") from error
    except ValueError as error:
        raise HTTPException(status_code=422,detail=str(error)) from error


@app.get("/connectors",tags=["connectors"])
async def list_connectors(
    request: Request,
    limit: int = Query(default=50,ge=1,le=100),
    user: UserRecord = Depends(require_user),
):
    verify_active_user(user,get_store(request))
    return get_connector_store(request).list(user.user_id,user.workspace_id,limit)


@app.get("/connectors/audit",tags=["connectors"])
async def list_connector_audit(
    request: Request,
    limit: int = Query(default=50,ge=1,le=100),
    user: UserRecord = Depends(require_user),
):
    verify_active_user(user,get_store(request))
    return get_connector_store(request).audit_logs(user.user_id,user.workspace_id,limit)


@app.post("/connectors/{connector_id}/check",tags=["connectors"])
async def check_connector(
    connector_id: UUID,
    request: Request,
    user: UserRecord = Depends(require_user),
):
    verify_active_user(user,get_store(request))
    store = get_connector_store(request)
    try:
        connector = store.get(connector_id,user.user_id,user.workspace_id)
        if connector is None:
            raise HTTPException(status_code=404,detail="Connector not found")
        if connector["provider"] != "github":
            raise HTTPException(status_code=501,detail="Live connection checks are currently implemented only for GitHub")
        secret = store.get_secret(connector_id,user.user_id,user.workspace_id)
        try:
            async with httpx.AsyncClient(timeout=10.0,follow_redirects=False) as client:
                response = await client.get(
                    "https://api.github.com/user",
                    headers={
                        "Authorization": f"Bearer {secret}",
                        "Accept": "application/vnd.github+json",
                        "X-GitHub-Api-Version": "2022-11-28",
                    },
                )
        except httpx.HTTPError as error:
            store.record_check(connector_id,user.user_id,user.workspace_id,False)
            raise HTTPException(status_code=502,detail="GitHub connection check failed due to a network error") from error
        success = response.status_code == 200
        updated = store.record_check(connector_id,user.user_id,user.workspace_id,success)
        return {
            "connected": success,
            "http_status": response.status_code,
            "connector": updated,
            "message": "GitHub credentials verified" if success else "GitHub did not accept the credentials",
        }
    except ConnectorEncryptionNotConfigured as error:
        raise HTTPException(status_code=503,detail="Connector encryption is not configured") from error
    except ConnectorNotFoundError as error:
        raise HTTPException(status_code=404,detail="Connector not found") from error


@app.delete("/connectors/{connector_id}",tags=["connectors"])
async def disconnect_connector(
    connector_id: UUID,
    request: Request,
    user: UserRecord = Depends(require_user),
):
    verify_active_user(user,get_store(request))
    try:
        return get_connector_store(request).disconnect(
            connector_id,user.user_id,user.workspace_id
        )
    except ConnectorNotFoundError as error:
        raise HTTPException(status_code=404,detail="Connector not found") from error


def schedule_store_for(request):
 store=getattr(request.app.state,"schedule_store",None)
 if store is None:
  url=os.getenv("TIGER_AI_POSTGRES_URL","").strip() or os.getenv("TIGER_AI_DATABASE_PATH","data/tiger_ai.sqlite3")
  store=ScheduleStore(url);request.app.state.schedule_store=store
 return store

@app.get("/scheduled-tasks",tags=["scheduled tasks"])
async def list_scheduled_tasks(request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 return schedule_store_for(request).list(user.user_id,user.workspace_id)

@app.post("/scheduled-tasks",status_code=201,tags=["scheduled tasks"])
async def create_scheduled_task(payload:ScheduleInput,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 return schedule_store_for(request).create(user.user_id,user.workspace_id,payload,datetime.now(timezone.utc))

@app.put("/scheduled-tasks/{schedule_id}",tags=["scheduled tasks"])
async def update_scheduled_task(schedule_id:UUID,payload:ScheduleInput,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 result=schedule_store_for(request).update(schedule_id,user.user_id,user.workspace_id,payload,datetime.now(timezone.utc))
 if result is None:raise HTTPException(status_code=404,detail="Scheduled task not found")
 return result

@app.post("/scheduled-tasks/{schedule_id}/{action}",tags=["scheduled tasks"])
async def control_scheduled_task(schedule_id:UUID,action:str,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 if action not in {"pause","resume"}:raise HTTPException(status_code=404,detail="Action not found")
 status="paused" if action=="pause" else "active";expected="active" if action=="pause" else "paused"
 scheduler=schedule_store_for(request)
 if scheduler.get(schedule_id,user.user_id,user.workspace_id) is None:raise HTTPException(status_code=404,detail="Scheduled task not found")
 if not scheduler.set_status(schedule_id,user.user_id,user.workspace_id,status,datetime.now(timezone.utc),expected=expected):raise HTTPException(status_code=409,detail="Scheduled task cannot enter that state")
 return {"status":status}

@app.delete("/scheduled-tasks/{schedule_id}",status_code=204,tags=["scheduled tasks"])
async def delete_scheduled_task(schedule_id:UUID,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 if not schedule_store_for(request).delete(schedule_id,user.user_id,user.workspace_id):raise HTTPException(status_code=404,detail="Scheduled task not found")

@app.get("/scheduled-tasks/{schedule_id}/history",tags=["scheduled tasks"])
async def scheduled_task_history(schedule_id:UUID,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store);scheduler=schedule_store_for(request)
 if scheduler.get(schedule_id,user.user_id,user.workspace_id) is None:raise HTTPException(status_code=404,detail="Scheduled task not found")
 return scheduler.history(schedule_id,user.user_id,user.workspace_id)

async def schedule_worker(stop_event):
 """Recover bounded planning handoffs and send persisted plans to the task worker queue."""
 from datetime import timedelta
 while not stop_event.is_set():
  try:
   scheduler=getattr(app.state,"schedule_store",None); now=datetime.now(timezone.utc)
   if scheduler is not None:
    for pending in scheduler.pending_executions():
     try:
      current=app.state.task_store.get(UUID(pending["task_id"]),UUID(pending["owner_user_id"]),UUID(pending["workspace_id"]))
      if current.status in {TaskStatus.SUCCEEDED,TaskStatus.FAILED,TaskStatus.CANCELLED}:
       scheduler.finish_execution(pending["execution_id"],current.status.value,current.task_id,f"Task reached terminal status: {current.status.value}.",datetime.now(timezone.utc))
     except TaskNotFoundError:pass
   item=scheduler.claim_stale_execution(now,now-timedelta(minutes=10)) if scheduler else None
   if item is None and scheduler is not None:item=scheduler.claim_due(now)
   if item:
    sid=item["execution_id"];owner=UUID(item["owner_user_id"]);workspace=UUID(item["workspace_id"]);store=app.state.task_store
    if store.get_token_version(owner,workspace) is None:
     scheduler.finish_execution(sid,"failed",item.get("task_id"),"Owner account unavailable; execution not created.",datetime.now(timezone.utc))
    else:
     try:
      task_id=UUID(sid)
      try:task=store.get(task_id,owner,workspace)
      except TaskNotFoundError:
       task=store.create(TaskRecord(task_id=task_id,goal=item.get("goal") or "Scheduled task",budget=ExecutionBudget.model_validate(item.get("budget") or ExecutionBudget().model_dump())),owner,workspace)
      if task.status != TaskStatus.QUEUED:
       scheduler.finish_execution(sid,"failed",task.task_id,"Existing task is no longer queued; automatic replay stopped to avoid duplicate side effects.",datetime.now(timezone.utc))
      else:
       user=UserRecord(user_id=owner,workspace_id=workspace,email="");engine=get_planning_engine(type("Request",(),{"app":app})(),user)
       last_error=None
       attempts=max(1,int(item.get("attempts",0))+1)
       for attempt in range(attempts,4):
        scheduler.record_attempt(sid,datetime.now(timezone.utc))
        try:
         plan=await engine.plan(task);store.save_plan(plan,owner,workspace,datetime.now(timezone.utc));last_error=None;break
        except Exception as error:last_error=error
       if last_error is None:scheduler.finish_execution(sid,"queued",task.task_id,"Validated plan persisted and handed to the configured task worker.",datetime.now(timezone.utc))
       else:scheduler.finish_execution(sid,"failed",task.task_id,f"Planning failed after bounded retries ({type(last_error).__name__}); task was not reported as executed.",datetime.now(timezone.utc))
     except Exception as error:
      scheduler.finish_execution(sid,"failed",item.get("task_id"),f"Execution preparation failed ({type(error).__name__}); no execution success was recorded.",datetime.now(timezone.utc))
   else:
    try:await asyncio.wait_for(stop_event.wait(),timeout=1)
    except asyncio.TimeoutError:pass
  except asyncio.CancelledError:raise
  except Exception:await asyncio.sleep(1)
