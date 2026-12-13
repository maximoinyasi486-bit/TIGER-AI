"""V8 procedural city geometry regression tests."""
import sys
from pathlib import Path
import numpy as np
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parent))
from procedural_city_v8 import generate_procedural_city, validate_city, export_city_glb


def run():
    city = generate_procedural_city(rows=3,columns=4,block_size=24,
                                    road_width=6,lot_margin=2,
                                    lots_per_side=2,seed=29)
    result = validate_city(city)
    assert result == {"valid":True,"roads":9,"lots":48,
                      "buildings":48,"triangles":576}
    print("V8 CONNECTED ROAD GRID + INTERSECTIONS: PASS")
    print("V8 BUILDABLE LOT GENERATION: PASS")
    print("V8 INDIVIDUAL 3D BUILDING MESHES: PASS")

    again = generate_procedural_city(rows=3,columns=4,seed=29)
    assert [b["height"] for b in city["buildings"]] == [
        b["height"] for b in again["buildings"]]
    assert all(np.isfinite(b["vertices"]).all() for b in city["buildings"])
    print("V8 DETERMINISTIC SEED + GEOMETRY FINITENESS: PASS")

    # Lot footprints must stay inside the block interior and outside roads.
    for lot in city["lots"]:
        assert lot["x1"] > lot["x0"] and lot["z1"] > lot["z0"]
        for road in city["roads"]:
            overlap_x = min(lot["x1"],road["x1"]) - max(lot["x0"],road["x0"])
            overlap_z = min(lot["z1"],road["z1"]) - max(lot["z0"],road["z0"])
            assert not (overlap_x > 1e-6 and overlap_z > 1e-6)
    print("V8 LOT/ROAD NON-OVERLAP: PASS")

    try:
        generate_procedural_city(2,2,block_size=10,road_width=10)
    except ValueError:
        pass
    else:
        raise AssertionError("invalid road/block ratio accepted")
    print("V8 PARAMETER VALIDATION: PASS")

    with tempfile.TemporaryDirectory() as td:
        glb = Path(td) / "TIGER_V8_City_Test.glb"
        exported = export_city_glb(city, glb)
        evidence=Path("assets/engine/TIGER_V8_City_Test.glb")
        evidence.parent.mkdir(parents=True,exist_ok=True)
        evidence.write_bytes(glb.read_bytes())
        assert exported["meshes"] == 57
        assert exported["materials"] == 2
        assert glb.read_bytes()[:4] == b"glTF"
    print("V8 REAL GLB CITY SCENE EXPORT: PASS")


if __name__ == "__main__":
    run()
