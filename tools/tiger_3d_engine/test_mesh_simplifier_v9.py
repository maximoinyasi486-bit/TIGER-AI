"""V9 real static mesh simplification tests."""
import sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from mesh_simplifier_v9 import simplify_mesh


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


if __name__=="__main__":
    run()
