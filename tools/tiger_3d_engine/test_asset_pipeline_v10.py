"""V10 integrated static asset/PBR/LOD pipeline test."""
import sys
import tempfile
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from asset_pipeline_v10 import build_asset_bundle


def make_mesh(n=16):
    vertices=[]
    for z in range(n+1):
        for x in range(n+1):
            vertices.append([x/n,0.04*np.sin(x/3)*np.cos(z/3),z/n])
    faces=[]
    for z in range(n):
        for x in range(n):
            a=z*(n+1)+x
            faces.extend([[a,a+1,a+n+1],[a+1,a+n+2,a+n+1]])
    uv=[[x/n,z/n] for z in range(n+1) for x in range(n+1)]
    return {"name":"TIGER_V10_TestAsset",
            "vertices":np.asarray(vertices,dtype=np.float32),
            "indices":np.asarray(faces,dtype=np.uint32).reshape(-1),
            "uv":np.asarray(uv,dtype=np.float32),"material":0}


def run():
    with tempfile.TemporaryDirectory() as td:
        report=build_asset_bundle(make_mesh(),td,preset="painted_metal",
                                  texture_size=64,seed=31,
                                  lod_ratios=(1.0,0.5,0.25))
        assert report["status"]=="GENERATED_AND_VALIDATED"
        assert len(report["lod_levels"])==3
        assert report["lod_levels"][0]["triangles"]==512
        assert report["lod_levels"][1]["triangles"]<512
        assert report["lod_levels"][2]["triangles"]<512
        assert report["runtime_lod_switching"]=="NOT_IMPLEMENTED"
        for level in report["lod_levels"]:
            assert (Path(td)/level["path"]).is_file()
            assert level["pbr_validation"]["valid"]
        assert (Path(td)/"TIGER_V10_ASSET_MANIFEST.json").is_file()
    print("V10 SOURCE MESH + PBR GLB PIPELINE: PASS")
    print("V10 MULTI-LEVEL STATIC LOD GENERATION: PASS")
    print("V10 PER-LEVEL GLB + PBR VALIDATION: PASS")
    print("V10 ASSET MANIFEST + HONEST CAPABILITY FLAGS: PASS")


if __name__=="__main__":
    run()
