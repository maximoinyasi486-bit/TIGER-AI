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
