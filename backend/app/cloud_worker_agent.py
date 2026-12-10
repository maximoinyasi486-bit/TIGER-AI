"""TIGER CLOUD GPU worker agent for an already-running Ollama server.

Run this on a remote GPU host. It registers a heartbeat, claims queued Ollama
model jobs, pulls weights locally, and reports deployment status. It never
executes arbitrary shell commands from the control plane.
"""
from __future__ import annotations
import json, os, subprocess, time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

API=os.getenv("TIGER_CLOUD_API_URL","").rstrip("/")
WORKER_ID=os.getenv("TIGER_CLOUD_WORKER_ID","")
TOKEN=os.getenv("TIGER_CLOUD_WORKER_TOKEN","")
OLLAMA=os.getenv("OLLAMA_HOST","http://127.0.0.1:11434").rstrip("/")
POLL=max(2,min(60,int(os.getenv("TIGER_CLOUD_POLL_SECONDS","5"))))
def request(url,method="GET",payload=None,timeout=20):
    data=None if payload is None else json.dumps(payload).encode()
    headers={"Authorization":"Bearer "+TOKEN,"Accept":"application/json"}
    if data is not None: headers["Content-Type"]="application/json"
    req=Request(url,data=data,headers=headers,method=method)
    with urlopen(req,timeout=timeout) as response:
        body=response.read()
        return json.loads(body) if body else {}
def gpu_info():
    name=os.getenv("TIGER_CLOUD_GPU_NAME","")
    memory=os.getenv("TIGER_CLOUD_GPU_MEMORY_MB","")
    if not name:
        try:
            result=subprocess.run(["nvidia-smi","--query-gpu=name,memory.total","--format=csv,noheader,nounits"],capture_output=True,text=True,timeout=5,check=True)
            name,memory=result.stdout.strip().splitlines()[0].split(",",1)
            memory=str(int(float(memory.strip())))
            name=name.strip()
        except Exception as error:
            raise RuntimeError(
                "A real NVIDIA GPU was not detected. Set TIGER_CLOUD_GPU_NAME and "
                "TIGER_CLOUD_GPU_MEMORY_MB only when this host actually has a GPU."
            ) from error
    if not name or not memory:
        raise RuntimeError(
            "GPU details are incomplete. Set TIGER_CLOUD_GPU_NAME and "
            "TIGER_CLOUD_GPU_MEMORY_MB using the host's real GPU specifications."
        )
    try:
        memory_mb = int(float(memory))
    except (TypeError, ValueError) as error:
        raise RuntimeError("TIGER_CLOUD_GPU_MEMORY_MB must be a positive integer.") from error
    if memory_mb <= 0:
        raise RuntimeError("GPU memory must be greater than zero.")
    return {"gpu_name":name,"gpu_memory_mb":memory_mb,"driver":os.getenv("NVIDIA_DRIVER_VERSION"),"runtime":"ollama"}
def heartbeat():
    return request(f"{API}/cloud/gpu/workers/{WORKER_ID}/heartbeat","POST",gpu_info())
def ollama_pull(model):
    body=json.dumps({"name":model,"stream":True}).encode()
    req=Request(OLLAMA+"/api/pull",data=body,headers={"Content-Type":"application/json"},method="POST")
    with urlopen(req,timeout=3600) as response:
        for raw in response:
            if raw.strip():
                event=json.loads(raw)
                if event.get("error"): raise RuntimeError(event["error"])
def update(job,status,endpoint=None,error=None):
    return request(f"{API}/cloud/gpu/workers/{WORKER_ID}/jobs/{job['deployment_id']}/status","POST",{"status":status,"endpoint":endpoint,"error":error})
def main():
    if not all((API,WORKER_ID,TOKEN)): raise SystemExit("Set TIGER_CLOUD_API_URL, TIGER_CLOUD_WORKER_ID and TIGER_CLOUD_WORKER_TOKEN.")
    print("TIGER CLOUD worker agent started; API credentials are not printed.")
    while True:
        try:
            heartbeat()
            result=request(f"{API}/cloud/gpu/workers/{WORKER_ID}/jobs/next")
            job=result.get("job")
            if job:
                try:
                    if job["runtime"]!="ollama": raise RuntimeError("This worker agent currently supports Ollama runtime only.")
                    ollama_pull(job["model_id"])
                    update(job,"running",OLLAMA)
                    print("Model is downloaded and Ollama runtime is reachable for deployment "+job["deployment_id"])
                except Exception as error:
                    update(job,"failed",error=str(error)[:900])
                    print("Deployment failed: "+str(error)[:300])
        except (HTTPError,URLError,TimeoutError,ValueError,KeyError) as error:
            print("Control-plane connection error: "+str(error)[:300])
        time.sleep(POLL)
if __name__=="__main__": main()
