from datetime import datetime,timedelta,timezone
from pathlib import Path
import pytest
from tiger_cloud.backup_storage import prune_s3_backups,upload_backup_to_s3
class FakeS3:
 def __init__(self): self.objects={}
 def upload_file(self,filename,bucket,key,ExtraArgs):
  body=Path(filename).read_bytes(); self.objects[key]={"Body":body,"Metadata":ExtraArgs["Metadata"],"ServerSideEncryption":ExtraArgs["ServerSideEncryption"],"ContentLength":len(body),"LastModified":datetime.now(timezone.utc)}
  if "SSEKMSKeyId" in ExtraArgs:self.objects[key]["SSEKMSKeyId"]=ExtraArgs["SSEKMSKeyId"]
 def head_object(self,Bucket,Key,ChecksumMode=None):return {k:v for k,v in self.objects[Key].items() if k!="Body"}
 def list_objects_v2(self,**kw):return {"Contents":[{"Key":k,"LastModified":v["LastModified"]} for k,v in self.objects.items() if k.startswith(kw["Prefix"])],"IsTruncated":False}
 def delete_objects(self,Bucket,Delete):
  for x in Delete["Objects"]:self.objects.pop(x["Key"],None)
def test_upload_checksum_size_and_sse(tmp_path,monkeypatch):
 p=tmp_path/"db.dump";p.write_bytes(b"postgres-backup");s=FakeS3();monkeypatch.setenv("TIGER_CLOUD_BACKUP_SSE","AES256")
 key=upload_backup_to_s3(p,bucket="backup-bucket",client=s)
 assert key=="tiger-cloud/postgres/db.dump" and s.objects[key]["ServerSideEncryption"]=="AES256"
 assert s.objects[key]["Metadata"]["size_bytes"]==str(p.stat().st_size)
def test_sse_kms_requires_key(tmp_path,monkeypatch):
 p=tmp_path/"db.dump";p.write_bytes(b"backup");s=FakeS3();monkeypatch.setenv("TIGER_CLOUD_BACKUP_SSE","aws:kms");monkeypatch.delenv("TIGER_CLOUD_BACKUP_KMS_KEY_ID",raising=False)
 with pytest.raises(ValueError,match="KMS key"):upload_backup_to_s3(p,bucket="bucket",client=s)
 monkeypatch.setenv("TIGER_CLOUD_BACKUP_KMS_KEY_ID","alias/backup");upload_backup_to_s3(p,bucket="bucket",client=s)
def test_remote_retention_only_prunes_expired_dump_objects(monkeypatch):
 s=FakeS3();now=datetime.now(timezone.utc);s.objects={"tiger-cloud/postgres/old.dump":{"LastModified":now-timedelta(days=20)},"tiger-cloud/postgres/new.dump":{"LastModified":now-timedelta(days=2)},"elsewhere/old.dump":{"LastModified":now-timedelta(days=50)}}
 monkeypatch.setenv("TIGER_CLOUD_BACKUP_S3_PREFIX","tiger-cloud/postgres")
 assert prune_s3_backups(bucket="bucket",retention_days=14,client=s,now=now)==1
 assert "tiger-cloud/postgres/new.dump" in s.objects and "elsewhere/old.dump" in s.objects
@pytest.mark.parametrize("prefix",["../escape","/absolute",""])
def test_rejects_unsafe_prefix(monkeypatch,prefix):
 from tiger_cloud.backup_storage import _prefix
 monkeypatch.setenv("TIGER_CLOUD_BACKUP_S3_PREFIX",prefix)
 with pytest.raises(ValueError,match="prefix"):_prefix()
