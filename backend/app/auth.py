"""Password authentication and signed short-lived bearer tokens."""
from __future__ import annotations
import base64, hashlib, hmac, json, os, secrets, time
from uuid import UUID
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
_bearer = HTTPBearer(auto_error=False)
class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=12, max_length=256)
class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=256)
class UserRecord(BaseModel):
    user_id: UUID
    workspace_id: UUID
    email: str
    token_version: int = 0
def _secret() -> bytes:
    value = os.getenv("TIGER_AI_AUTH_SECRET", "")
    if len(value.encode()) < 32:
        raise HTTPException(status_code=503, detail="Set TIGER_AI_AUTH_SECRET to a random value of at least 32 bytes")
    return value.encode()
def _enc(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()
def _dec(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16); rounds = 310000
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
    return "{}:{}:{}".format(rounds, _enc(salt), _enc(digest))
def verify_password(password: str, encoded: str) -> bool:
    try:
        rounds, salt, digest = encoded.split(":", 2)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), _dec(salt), int(rounds))
        return hmac.compare_digest(actual, _dec(digest))
    except (ValueError, TypeError): return False
def issue_token(user: UserRecord) -> str:
    header = _enc(b'{"alg":"HS256","typ":"JWT"}')
    payload = _enc(json.dumps({"sub":str(user.user_id),"workspace":str(user.workspace_id),"ver":user.token_version,"exp":int(time.time())+43200},separators=(",",":")).encode())
    body = (header+"."+payload).encode()
    return header+"."+payload+"."+_enc(hmac.new(_secret(),body,hashlib.sha256).digest())
def decode_token(token: str) -> tuple[UUID,UUID,int]:
    try:
        header,payload,signature=token.split("."); body=(header+"."+payload).encode()
        expected=hmac.new(_secret(),body,hashlib.sha256).digest()
        if not hmac.compare_digest(expected,_dec(signature)): raise ValueError()
        claims=json.loads(_dec(payload))
        if claims.get("exp",0)<=int(time.time()): raise ValueError()
        return UUID(claims["sub"]),UUID(claims["workspace"]),int(claims["ver"])
    except HTTPException: raise
    except (ValueError,KeyError,TypeError): raise HTTPException(status_code=401,detail="Invalid or expired bearer token")
async def require_user(credentials: HTTPAuthorizationCredentials|None=Depends(_bearer))->UserRecord:
    if credentials is None or credentials.scheme.lower()!="bearer":
        raise HTTPException(status_code=401,detail="Bearer authentication required",headers={"WWW-Authenticate":"Bearer"})
    uid,wid,version=decode_token(credentials.credentials)
    return UserRecord(user_id=uid,workspace_id=wid,email="",token_version=version)
