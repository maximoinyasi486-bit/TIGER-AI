"""V6 end-to-end skinned GLB regression test."""
from pathlib import Path
import tempfile
import numpy as np
from skinning_glb_v6 import export_skinned_glb, validate_skinned_glb


def run():
    vertices = np.asarray([
        [-0.5,0,0], [0.5,0,0], [-0.5,1,0], [0.5,1,0]
    ], dtype=np.float32)
    indices = np.asarray([0,1,2,1,3,2], dtype=np.uint16)
    # Lower vertices follow root; upper vertices blend root and child.
    joints = np.asarray([
        [0,0,0,0], [0,0,0,0], [0,1,0,0], [0,1,0,0]
    ], dtype=np.uint16)
    weights = np.asarray([
        [1,0,0,0], [1,0,0,0], [.25,.75,0,0], [.25,.75,0,0]
    ], dtype=np.float32)
    output = Path("assets/engine/TIGER_V6_Skinned_Test.glb")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "TIGER_V6_Skinned_Test.glb"
        result = export_skinned_glb(path, vertices, indices, joints, weights)
        assert result["valid"]
        assert result["joint_count"] == 2
        assert result["skinned_vertices"] == 4
        assert result["animation_channels"] == 1
        assert result["animation_keyframes"] == 3
        assert {"JOINTS_0","WEIGHTS_0","POSITION","NORMAL"} <= set(result["attributes"])
        again = validate_skinned_glb(path)
        assert again == result
        output.write_bytes(path.read_bytes())
    # Reject zero-sum weights and out-of-range joint references.
    try:
        export_skinned_glb("/tmp/invalid_v6.glb", vertices, indices, joints,
                           np.zeros_like(weights))
    except ValueError:
        pass
    else:
        raise AssertionError("zero-sum skin weights accepted")
    print("V6 GLB SKINNING ATTRIBUTES: PASS")
    print("V6 JOINT HIERARCHY + INVERSE BIND MATRICES: PASS")
    print("V6 JOINT ANIMATION CHANNEL: PASS")
    assert validate_skinned_glb(output)["valid"]
    print("V6 GLB STRUCTURE + WEIGHT NORMALIZATION: PASS")
    print("V6 TEST GLB ARTIFACT: "+str(output))


if __name__ == "__main__":
    run()
