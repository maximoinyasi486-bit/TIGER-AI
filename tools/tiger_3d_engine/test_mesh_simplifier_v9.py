"""V9 real static mesh simplification tests."""
import sys
from pathlib import Path
import numpy as np
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parent))
from mesh_simplifier_v9 import simplify_mesh
from engine_v3_2 import Tiger3DEngineV3
from engine_v4_1_v10 import verify_glb


def make_grid(n=20):
    vertices=[]
    for z in range(n+1):
        for x in range(n+1):
            vertices.append([x/n,0.0,z/n])
    faces=[]
    for z in range(n):
        for x in range(n):
            a=z*(n+1)+x
            faces.extend([[a,a+1,a+n+1],[a+1,a+n+2,a+n+1]])
    return {"name":"grid","vertices":np.asarray(vertices,dtype=np.float32),
            "indices":np.asarray(faces,dtype=np.uint32).reshape(-1),
            "uv":np.asarray([[x/n,z/n] for z in range(n+1) for x in range(n+1)],
                            dtype=np.float32),"material":3}


def run():
    source=make_grid()
    reduced=simplify_mesh(source,0.45)
    assert reduced["triangles"] < reduced["source_triangles"]
    assert reduced["triangles"] > 0
    assert reduced["indices"].max() < len(reduced["vertices"])
    assert reduced["uv"].shape==(len(reduced["vertices"]),2)
    assert reduced["material"]==3
    assert np.isfinite(reduced["vertices"]).all()
    assert reduced["normals"].shape == reduced["vertices"].shape
    assert np.allclose(np.linalg.norm(reduced["normals"],axis=1),1.0,atol=1e-4)
    assert reduced["achieved_ratio"] < 1.0
    print("V9 ACTUAL STATIC MESH TRIANGLE REDUCTION: PASS")
    print("V9 VERTEX/INDEX/UV REMAP: PASS")
    print("V9 MEASURED LOD RATIO: %.3f"%reduced["achieved_ratio"])

    for bad in (0,1,-0.1):
        try:
            simplify_mesh(source,bad)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid target ratio accepted")
    print("V9 SIMPLIFIER INPUT VALIDATION: PASS")

    with tempfile.TemporaryDirectory() as td:
        glb=Path(td)/"TIGER_V9_LOD_Test.glb"
        export_mesh=dict(reduced)
        export_mesh["material"]=0
        Tiger3DEngineV3().export(glb,[export_mesh],[{
            "name":"V9_LOD_Test","pbrMetallicRoughness":{
                "baseColorFactor":[0.5,0.5,0.5,1.0]}}])
        info=verify_glb(glb)
        assert info["meshes"]==1
    print("V9 SIMPLIFIED MESH GLB EXPORT: PASS")


if __name__=="__main__":
    run()
