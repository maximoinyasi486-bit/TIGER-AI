from pathlib import Path
import shutil

p = Path("backend/app/main.py")
s = p.read_text()

if "CONNECTORS_API_V1" in s:
    raise SystemExit("STOP: Connectors API tayari imeongezwa; hakuna mabadiliko yaliyofanywa.")

required = [
    "from pydantic import BaseModel,Field",
    "from .browser import register_browser_tool",
    "def get_store(request):",
]
for item in required:
    if item not in s:
        raise SystemExit(f"STOP: Anchor haijapatikana: {item}")

backup = p.with_suffix(".py.connectors.bak")
shutil.copy2(p, backup)

s = s.replace(
    "from pydantic import BaseModel,Field",
    "from pydantic import BaseModel,Field,SecretStr\nimport httpx",
    1,
)
s = s.replace(
    "from .browser import register_browser_tool",
    "from .browser import register_browser_tool\n"
    "from .connectors import ConnectorStore,ConnectorEncryptionNotConfigured,ConnectorNotFoundError",
    1,
)

routes = '''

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
'''

s += routes
p.write_text(s)
print("Connectors API routes added.")
print(f"Backup: {backup}")
