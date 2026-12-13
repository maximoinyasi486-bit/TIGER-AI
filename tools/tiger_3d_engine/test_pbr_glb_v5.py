import struct, tempfile
from pathlib import Path
import numpy as np
from pbr_glb_v5 import export_pbr_glb, validate_pbr_glb


def run():
    mesh = {
        "name":"V5_Test_Triangle",
        "vertices":np.array([[0,0,0],[1,0,0],[0,1,0]], dtype=np.float32),
        "normals":np.array([[0,0,1]]*3, dtype=np.float32),
        "uv":np.array([[0,0],[1,0],[0,1]], dtype=np.float32),
        "indices":np.array([0,1,2], dtype=np.uint32),
        "material":0
    }
    with tempfile.TemporaryDirectory() as td:
        path=Path(td)/"v5_pbr_embedded.glb"
        result=export_pbr_glb(path,[mesh],size=64,seed=19)
        report=validate_pbr_glb(path)
        assert result["texture_count"] == 5
        assert report["valid"] and report["images"] == 5
        assert report["textures"] == 5 and report["glb_bytes"] == path.stat().st_size
        raw=path.read_bytes()
        assert struct.unpack_from("<I",raw,0)[0] == 0x46546C67
    print("V5 REAL GLB EXPORT WITH EMBEDDED PBR MAPS: PASS")
    print("V5 GLTF MATERIAL SLOT INTEGRATION: PASS")
    print("V5 GLB STRUCTURE + EMBEDDED IMAGE VALIDATION: PASS")

if __name__ == "__main__":
    run()
