"""Off-host encrypted PostgreSQL backup storage for S3-compatible providers."""
from __future__ import annotations
import base64, hashlib, os
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

def _client():
    endpoint=os.getenv("TIGER_CLOUD_BACKUP_S3_ENDPOINT") or None
    if endpoint:
        parsed=urlsplit(endpoint)
        if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
            raise ValueError("backup S3 endpoint must use HTTPS and contain no embedded credentials or fragment")
    try: import boto3
    except ImportError as exc: raise RuntimeError("install tiger-cloud[s3] to upload off-site backups") from exc
    return boto3.client("s3", endpoint_url=endpoint,
                        region_name=os.getenv("TIGER_CLOUD_BACKUP_S3_REGION") or None)

def _prefix() -> str:
    configured=os.getenv("TIGER_CLOUD_BACKUP_S3_PREFIX","tiger-cloud/postgres")
    if not configured or configured.startswith("/") or "\\" in configured:
        raise ValueError("invalid off-site backup prefix")
    raw=configured.rstrip("/")
    path=PurePosixPath(raw)
    if not raw or path.is_absolute() or any(p in ("",".","..") for p in path.parts):
        raise ValueError("invalid off-site backup prefix")
    return str(path)

def _sha256_file(path: Path) -> tuple[str, str]:
    digest=hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    raw=digest.digest()
    return digest.hexdigest(), base64.b64encode(raw).decode("ascii")

def _verify_remote_object(client, bucket: str, key: str, expected_size: int, expected_digest: str) -> None:
    response=client.get_object(Bucket=bucket,Key=key)
    digest=hashlib.sha256()
    size=0
    body=response["Body"]
    try:
        for chunk in iter(lambda: body.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
    finally:
        body.close()
    if size != expected_size or digest.hexdigest() != expected_digest:
        raise RuntimeError("off-site backup remote read-back SHA-256 verification failed")

def upload_backup_to_s3(path: Path, *, bucket: str, client=None) -> str:
    if not path.is_file() or path.stat().st_size<1: raise ValueError("backup file must exist and be non-empty")
    if not bucket or len(bucket)>255: raise ValueError("a valid off-site bucket is required")
    encryption=os.getenv("TIGER_CLOUD_BACKUP_SSE","AES256").lower()
    if encryption not in {"aes256","aws:kms","aws_kms"}: raise ValueError("backup encryption must be AES256 or aws:kms")
    kms=os.getenv("TIGER_CLOUD_BACKUP_KMS_KEY_ID")
    if encryption!="aes256" and not kms: raise ValueError("KMS key ID is required for SSE-KMS backups")
    digest,checksum_b64=_sha256_file(path)
    key=f"{_prefix()}/{path.name}"
    extra={"ServerSideEncryption":"AES256" if encryption=="aes256" else "aws:kms",
           "Metadata":{"sha256":digest,"size_bytes":str(path.stat().st_size)}}
    if encryption!="aes256": extra["SSEKMSKeyId"]=kms
    client=client or _client()
    client.upload_file(str(path),bucket,key,ExtraArgs=extra)
    head=client.head_object(Bucket=bucket,Key=key); metadata=head.get("Metadata",{})
    if int(head.get("ContentLength",-1))!=path.stat().st_size: raise RuntimeError("off-site backup size verification failed")
    if metadata.get("sha256")!=digest or metadata.get("size_bytes")!=str(path.stat().st_size): raise RuntimeError("off-site backup checksum metadata verification failed")
    if head.get("ServerSideEncryption") not in {"AES256","aws:kms"}: raise RuntimeError("off-site backup is not server-side encrypted")
    response=client.get_object(Bucket=bucket,Key=key)
    remote_hash=hashlib.sha256(); remote_size=0; stream=response["Body"]
    try:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            remote_hash.update(chunk); remote_size+=len(chunk)
    finally:
        stream.close()
    if remote_size!=path.stat().st_size or remote_hash.hexdigest()!=digest:
        raise RuntimeError("off-site backup remote byte-for-byte SHA-256 verification failed")
    return key

def prune_s3_backups(*, bucket: str, retention_days: int, client=None, now=None) -> int:
    if retention_days<1: raise ValueError("retention must be at least one day")
    client=client or _client(); cutoff=(now or datetime.now(timezone.utc))-timedelta(days=retention_days)
    token=None; deleted=0
    while True:
        kwargs={"Bucket":bucket,"Prefix":_prefix()}
        if token: kwargs["ContinuationToken"]=token
        page=client.list_objects_v2(**kwargs)
        expired=[{"Key":x["Key"]} for x in page.get("Contents",[]) if x.get("LastModified") and x["LastModified"]<cutoff and x["Key"].endswith(".dump")]
        if expired: client.delete_objects(Bucket=bucket,Delete={"Objects":expired,"Quiet":True}); deleted+=len(expired)
        if not page.get("IsTruncated"): break
        token=page.get("NextContinuationToken")
        if not token: raise RuntimeError("off-site backup listing omitted its continuation token")
    return deleted

def download_backup_from_s3(*, bucket: str, key: str, destination: Path, client=None) -> Path:
    if not bucket or len(bucket)>255:
        raise ValueError("a valid off-site bucket is required")
    prefix=_prefix()+"/"
    if not isinstance(key,str) or not key.startswith(prefix) or not key.endswith(".dump") or ".." in PurePosixPath(key).parts:
        raise ValueError("backup object key is outside the configured backup prefix")
    client=client or _client()
    head=client.head_object(Bucket=bucket,Key=key,ChecksumMode="ENABLED")
    if head.get("ServerSideEncryption") not in {"AES256","aws:kms"}:
        raise RuntimeError("off-site backup is not server-side encrypted")
    expected_size=int(head.get("ContentLength",-1))
    expected_metadata=head.get("Metadata",{}).get("sha256")
    if expected_size<1 or not expected_metadata:
        raise RuntimeError("off-site backup is missing verified size or checksum metadata")
    destination.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    client.download_file(bucket,key,str(destination))
    os.chmod(destination,0o600)
    if destination.stat().st_size!=expected_size:
        destination.unlink(missing_ok=True)
        raise RuntimeError("downloaded backup size does not match remote object")
    digest,checksum_b64=_sha256_file(destination)
    if digest!=expected_metadata:
        destination.unlink(missing_ok=True)
        raise RuntimeError("downloaded backup SHA-256 does not match remote object")
    return destination
