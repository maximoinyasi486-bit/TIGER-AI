#!/usr/bin/env python3
"""One-command TIGER 3D ENGINE V4.1-V10 foundation builder.

Preserves V1-V4. Creates independently testable geometry, PBR validation,
animation/skeleton validation, vehicle kinematics, city layout, mesh batching,
and GLB verification. Does not claim Godot runtime/photorealistic completion.
"""
from __future__ import annotations
import json, os, shutil, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "tools" / "tiger_3d_engine"
ASSETS = ROOT / "assets" / "engine"
STAMP = time.strftime("%Y%m%d_%H%M%S")
BACKUP = ENGINE / ("backup_v4_1_v10_" + STAMP)
ENGINE.mkdir(parents=True, exist_ok=True)
ASSETS.mkdir(parents=True, exist_ok=True)

REQUIRED = ["glb_engine.py", "geometry_v2.py", "engine_v3.py",
            "engine_v3_2.py", "geometry_v4.py", "engine_v4.py"]
missing = [x for x in REQUIRED if not (ENGINE / x).exists()]
if missing:
    raise SystemExit("STOP: missing existing engine files: " + ", ".join(missing))

BACKUP.mkdir()
for name in REQUIRED:
    shutil.copy2(ENGINE / name, BACKUP / name)

MODULE = r'''
"""TIGER 3D ENGINE V4.1-V10 incremental production foundations."""
from __future__ import annotations
import io, json, math, struct
from pathlib import Path
import numpy as np


def _mesh(vertices, faces, uvs):
    v = np.asarray(vertices, dtype=np.float32)
    f = np.asarray(faces, dtype=np.uint32).reshape(-1, 3)
    uv = np.asarray(uvs, dtype=np.float32)
    if v.ndim != 2 or v.shape[1] != 3 or not len(v):
        raise ValueError("vertices must be a non-empty Nx3 array")
    if uv.shape != (len(v), 2):
        raise ValueError("UV count must match vertex count")
    if not len(f) or int(f.max()) >= len(v):
        raise ValueError("faces are empty or out of range")
    n = np.zeros_like(v)
    for tri in f:
        a, b, c = v[tri]
        cross = np.cross(b-a, c-a)
        if np.linalg.norm(cross) < 1e-10:
            raise ValueError("degenerate triangle")
        n[tri] += cross
    lengths = np.linalg.norm(n, axis=1)
    if np.any(lengths < 1e-10):
        raise ValueError("isolated or cancelling vertex normals")
    n /= lengths[:, None]
    return {"vertices":v, "faces":f, "normals":n, "uvs":uv,
            "vertex_count":len(v), "triangle_count":len(f)}


# V4.1: capped cylinder with split cap vertices and a solid curved panel.
def cylinder_capped(radius=.5, depth=1., segments=32):
    if radius <= 0 or depth <= 0 or segments < 3:
        raise ValueError("invalid cylinder parameters")
    v=[]; uv=[]; f=[]
    for z in (-depth/2, depth/2):
        for i in range(segments):
            a=2*math.pi*i/segments
            v.append([radius*math.cos(a), radius*math.sin(a), z])
            uv.append([i/segments, 0 if z < 0 else 1])
    for i in range(segments):
        j=(i+1)%segments
        f.extend([[i,j,segments+i],[j,segments+j,segments+i]])
    for top in (False, True):
        z=depth/2 if top else -depth/2
        center=len(v); v.append([0,0,z]); uv.append([.5,.5])
        ring=[]
        for i in range(segments):
            a=2*math.pi*i/segments
            ring.append(len(v)); v.append([radius*math.cos(a),radius*math.sin(a),z])
            uv.append([.5+.5*math.cos(a),.5+.5*math.sin(a)])
        for i in range(segments):
            j=(i+1)%segments
            f.append([center,ring[j],ring[i]] if top else [center,ring[i],ring[j]])
    return _mesh(v,f,uv)


def curved_panel_solid(width=2., height=1., thickness=.08, sx=16, sy=8, curvature=.25):
    if min(width,height,thickness)<=0 or sx<1 or sy<1:
        raise ValueError("invalid panel dimensions")
    v=[]; uv=[]; f=[]; count=(sx+1)*(sy+1)
    for side in (0,1):
        for j in range(sy+1):
            y=(j/sy-.5)*height
            for i in range(sx+1):
                x=(i/sx-.5)*width
                z=curvature*(x/width)**2 + (thickness/2 if side==0 else -thickness/2)
                v.append([x,y,z]); uv.append([i/sx,j/sy])
    for side in range(2):
        off=side*count
        for j in range(sy):
            for i in range(sx):
                a=off+j*(sx+1)+i; b=a+1; c=a+sx+1; d=c+1
                f.extend([[a,c,b],[b,c,d]] if side==0 else [[a,b,c],[b,d,c]])
    edge=list(range(sx+1))
    edge += [j*(sx+1)+sx for j in range(1,sy+1)]
    edge += [sy*(sx+1)+i for i in range(sx-1,-1,-1)]
    edge += [j*(sx+1) for j in range(sy-1,0,-1)]
    for k,a in enumerate(edge):
        b=edge[(k+1)%len(edge)]
        f.extend([[a,b,b+count],[a,b+count,a+count]])
    return _mesh(v,f,uv)


# V5: validate PBR image payloads; map generation is deliberately separate.
def validate_texture(data, mime, max_dimension=4096):
    if mime not in ("image/png","image/jpeg"):
        raise ValueError("only PNG/JPEG textures are supported")
    from PIL import Image
    with Image.open(io.BytesIO(data)) as im:
        im.verify()
    with Image.open(io.BytesIO(data)) as im:
        w,h=im.size
        if not (1<=w<=max_dimension and 1<=h<=max_dimension):
            raise ValueError("texture dimensions outside allowed range")
        return {"width":w,"height":h,"format":im.format,"mode":im.mode}


# V6: hierarchy/keyframe validation (not a skinning exporter).
def validate_skeleton(joints, parents):
    if not joints or len(joints)!=len(parents):
        raise ValueError("joint/parent arrays mismatch")
    for i,p in enumerate(parents):
        if not isinstance(p,int) or p < -1 or p >= len(joints) or p==i:
            raise ValueError("invalid parent index")
        seen=set(); cur=i
        while cur!=-1:
            if cur in seen: raise ValueError("skeleton cycle")
            seen.add(cur); cur=parents[cur]
    return True


def validate_animation(times, values):
    t=np.asarray(times,dtype=np.float32); v=np.asarray(values,dtype=np.float32)
    if t.ndim!=1 or len(t)<2 or len(t)!=len(v):
        raise ValueError("animation keyframe dimensions mismatch")
    if not np.isfinite(t).all() or not np.isfinite(v).all():
        raise ValueError("animation contains non-finite values")
    if np.any(t<0) or np.any(np.diff(t)<=0):
        raise ValueError("keyframe times must be non-negative and strictly increasing")
    return True


# V7: deterministic bicycle-model kinematics, not a rigid-body physics solver.
def vehicle_step(speed, heading, steering, throttle, brake, dt,
                 wheelbase=2.8, max_accel=4.0, max_brake=9.0):
    if dt<=0 or wheelbase<=0 or speed<0:
        raise ValueError("invalid vehicle state or timestep")
    steering=max(-1.,min(1.,float(steering)))
    throttle=max(0.,min(1.,float(throttle)))
    brake=max(0.,min(1.,float(brake)))
    new_speed=max(0.,speed+(throttle*max_accel-brake*max_brake)*dt)
    yaw_rate=(new_speed/wheelbase)*math.tan(steering*.55)
    new_heading=heading+yaw_rate*dt
    return {"speed":new_speed,"heading":new_heading,"yaw_rate":yaw_rate}


# V8: reproducible city block/road grid coordinates.
def city_layout(rows=4, columns=4, spacing=20.0, lot_ratio=.65):
    if rows<1 or columns<1 or spacing<=0 or not (0<lot_ratio<1):
        raise ValueError("invalid city layout parameters")
    blocks=[]
    for z in range(rows):
        for x in range(columns):
            blocks.append({"row":z,"column":x,
                "x":(x-(columns-1)/2)*spacing,
                "z":(z-(rows-1)/2)*spacing,
                "width":spacing*lot_ratio,"depth":spacing*lot_ratio})
    return blocks


# V9: material-aware mesh batching. LOD is an honest target plan only.
def batch_meshes(meshes):
    groups={}
    for m in meshes:
        if "vertices" not in m or "indices" not in m:
            raise ValueError("mesh requires vertices and indices")
        groups.setdefault(int(m.get("material",0)),[]).append(m)
    output=[]
    for material,group in sorted(groups.items()):
        vertices=[]; indices=[]; uvs=[]; offset=0
        has_uv=all("uv" in m for m in group)
        for m in group:
            v=np.asarray(m["vertices"],dtype=np.float32).reshape(-1,3)
            idx=np.asarray(m["indices"],dtype=np.uint32).reshape(-1)
            if len(idx)%3 or (len(idx) and int(idx.max())>=len(v)):
                raise ValueError("invalid mesh indices")
            vertices.extend(v.tolist()); indices.extend((idx+offset).tolist())
            if has_uv:
                uv=np.asarray(m["uv"],dtype=np.float32)
                if uv.shape!=(len(v),2): raise ValueError("invalid UV array")
                uvs.extend(uv.tolist())
            offset+=len(v)
        v=np.asarray(vertices,dtype=np.float32); idx=np.asarray(indices,dtype=np.uint32)
        result={"name":"TIGER_Batch_Material_"+str(material),
                "vertices":v,"indices":idx,"material":material}
        if has_uv: result["uv"]=np.asarray(uvs,dtype=np.float32)
        output.append(result)
    return output


def lod_plan(triangle_count, ratios=(1.0,.5,.2)):
    if triangle_count<1 or not ratios or ratios[0]!=1.0:
        raise ValueError("invalid LOD inputs")
    targets=[max(1,int(triangle_count*r)) for r in ratios]
    if any(a<b for a,b in zip(targets,targets[1:])):
        raise ValueError("LOD targets must be non-increasing")
    return {"triangle_targets":targets,"status":"TARGETS_ONLY_NOT_SIMPLIFIED"}


# V10: GLB container integrity verification + semantic JSON checks.
def verify_glb(path):
    data=Path(path).read_bytes()
    if len(data)<20: raise ValueError("GLB too short")
    magic,version,total=struct.unpack_from("<III",data,0)
    if magic!=0x46546C67 or version!=2 or total!=len(data):
        raise ValueError("invalid GLB header/length")
    json_len,json_type=struct.unpack_from("<II",data,12)
    if json_type!=0x4E4F534A or 20+json_len>len(data):
        raise ValueError("invalid GLB JSON chunk")
    doc=json.loads(data[20:20+json_len].decode("utf-8").rstrip(" \t\r\n\0"))
    if "asset" not in doc or doc["asset"].get("version")!="2.0":
        raise ValueError("missing glTF 2.0 asset declaration")
    offset=20+json_len
    if offset+8<=len(data):
        bin_len,bin_type=struct.unpack_from("<II",data,offset)
        if bin_type!=0x004E4942 or offset+8+bin_len!=len(data):
            raise ValueError("invalid GLB BIN chunk")
    elif len(data)!=offset:
        raise ValueError("unexpected trailing GLB bytes")
    return {"bytes":len(data),"version":version,
            "meshes":len(doc.get("meshes",[])),
            "materials":len(doc.get("materials",[])),
            "animations":len(doc.get("animations",[])),
            "has_skins":bool(doc.get("skins"))}


def export_v10(path, meshes, materials, textures=None, animations=None):
    from engine_v3_2 import Tiger3DEngineV3
    size=Tiger3DEngineV3().export(path,meshes,materials,
                                  textures=textures or [],
                                  animations=animations or [])
    info=verify_glb(path)
    if info["bytes"]!=size: raise ValueError("export size mismatch")
    return info
'''
TESTS = r'''
import io, os, sys, tempfile
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
from engine_v4_1_v10 import *

def run():
    c=cylinder_capped(0.5,1.0,24)
    assert c["triangle_count"]==96
    p=curved_panel_solid()
    assert p["triangle_count"]>256
    for m in (c,p):
        assert np.isfinite(m["normals"]).all()
        assert np.allclose(np.linalg.norm(m["normals"],axis=1),1,atol=1e-4)
    print("V4.1 SOLID GEOMETRY: PASS")

    from PIL import Image
    b=io.BytesIO(); Image.new("RGB",(32,32),(120,90,60)).save(b,"PNG")
    assert validate_texture(b.getvalue(),"image/png")["width"]==32
    print("V5 PBR TEXTURE VALIDATION: PASS")

    assert validate_skeleton(["root","wheel"],[-1,0])
    assert validate_animation([0,1],[[0,0,0],[1,0,0]])
    for bad in ((["a","b"],[1,0]),):
        try: validate_skeleton(*bad)
        except ValueError: pass
        else: raise AssertionError("cycle accepted")
    print("V6 SKELETON/ANIMATION VALIDATION: PASS")

    state=vehicle_step(10,0,.3,.5,0,.1)
    assert state["speed"]>10 and state["heading"]>0
    print("V7 VEHICLE KINEMATICS: PASS")

    assert len(city_layout(3,5))==15
    print("V8 PROCEDURAL CITY GRID: PASS")

    a={"vertices":np.array([[0,0,0],[1,0,0],[0,1,0]],np.float32),
       "indices":np.array([0,1,2],np.uint32),"material":0,
       "uv":np.zeros((3,2),np.float32)}
    batched=batch_meshes([a,a])
    assert len(batched)==1 and len(batched[0]["vertices"])==6
    assert lod_plan(100)["triangle_targets"]==[100,50,20]
    print("V9 MESH BATCHING/LOD TARGETS: PASS")

    # Exercise V10 container verifier with a minimal valid GLB.
    import struct
    doc=b'{"asset":{"version":"2.0"},"scene":0,"scenes":[{"nodes":[]}]}'
    doc+=b" " *((4-len(doc)%4)%4)
    glb=struct.pack("<III",0x46546C67,2,20+len(doc))
    glb+=struct.pack("<II",len(doc),0x4E4F534A)+doc
    with tempfile.TemporaryDirectory() as td:
        path=Path(td)/"minimal.glb"; path.write_bytes(glb)
        assert verify_glb(path)["version"]==2
    print("V10 GLB INTEGRITY VERIFIER: PASS")
    print("ALL IMPLEMENTED MILESTONE TESTS PASSED")

if __name__=="__main__": run()
'''
(ENGINE / "engine_v4_1_v10.py").write_text(MODULE.strip()+"\n")
(ENGINE / "test_engine_v4_1_v10.py").write_text(TESTS.strip()+"\n")

# Preserve prior test entrypoints; run the new consolidated suite.
env=os.environ.copy()
env["PYTHONPATH"]=str(ENGINE)+os.pathsep+env.get("PYTHONPATH","")
cmd=[sys.executable,str(ENGINE/"test_engine_v4_1_v10.py")]
result=subprocess.run(cmd,cwd=ROOT,env=env,text=True,
                      stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
print(result.stdout)
report={
 "engine":"TIGER 3D ENGINE","target":"V10",
 "created_at":time.strftime("%Y-%m-%dT%H:%M:%S"),
 "backup":str(BACKUP.relative_to(ROOT)),
 "new_module":"tools/tiger_3d_engine/engine_v4_1_v10.py",
 "test_file":"tools/tiger_3d_engine/test_engine_v4_1_v10.py",
 "test_exit_code":result.returncode,
 "test_status":"PASS" if result.returncode==0 else "FAIL",
 "milestones":{
  "V4.1":"solid geometry and capped cylinder",
  "V5":"PBR texture validation (not texture synthesis)",
  "V6":"skeleton/keyframe validation (not skinning export)",
  "V7":"bicycle kinematics (not rigid-body physics)",
  "V8":"procedural city block grid",
  "V9":"material batching and LOD targets (not mesh simplification)",
  "V10":"GLB integrity verification and V3.2 exporter integration"
 },
 "not_claimed":["photorealistic texture generation","GLB skinning export",
 "full physics/collision solver","actual LOD simplification",
 "Godot visual/runtime verification","Android performance verification"]
}
(ENGINE/"V10_BUILD_REPORT.json").write_text(json.dumps(report,indent=2)+"\n")
print("BUILD REPORT:",ENGINE/"V10_BUILD_REPORT.json")
print("BACKUP:",BACKUP)
print("PRODUCTION V10: NOT VERIFIED UNTIL GODOT/ANDROID VALIDATION")
sys.exit(result.returncode)
