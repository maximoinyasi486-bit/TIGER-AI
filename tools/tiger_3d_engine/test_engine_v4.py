import json
import struct
from pathlib import Path
import sys

sys.path.insert(0, "tools/tiger_3d_engine")

from engine_v4 import Tiger3DEngineV4, create_v4_test_scene

out = Path("assets/engine/TIGER_Engine_V4_Geometry_Test.glb")
engine = Tiger3DEngineV4()

size = engine.export_v4(
    out,
    create_v4_test_scene(),
    [{"name": "TIGER_V4_Default_Material"}]
)

data = out.read_bytes()
magic, version, total = struct.unpack_from("<III", data, 0)

assert magic == 0x46546C67
assert version == 2
assert total == len(data)

json_len, json_type = struct.unpack_from("<II", data, 12)
assert json_type == 0x4E4F534A

doc = json.loads(data[20:20 + json_len])
assert doc["asset"]["version"] == "2.0"
assert doc["asset"]["generator"] == "TIGER 3D ENGINE V4"
assert len(doc["meshes"]) == 3
assert len(doc["nodes"]) == 3

expected = {"POSITION", "NORMAL", "TEXCOORD_0"}

for mesh in doc["meshes"]:
    primitive = mesh["primitives"][0]
    assert expected.issubset(primitive["attributes"])
    assert primitive["mode"] == 4
    assert primitive["material"] == 0

    attrs = primitive["attributes"]
    position = doc["accessors"][attrs["POSITION"]]
    normal = doc["accessors"][attrs["NORMAL"]]
    uv = doc["accessors"][attrs["TEXCOORD_0"]]
    indices = doc["accessors"][primitive["indices"]]

    assert position["type"] == "VEC3"
    assert normal["type"] == "VEC3"
    assert uv["type"] == "VEC2"
    assert indices["type"] == "SCALAR"
    assert position["count"] == normal["count"] == uv["count"]
    assert indices["count"] % 3 == 0

assert len(data) > 1000

print("ENGINE: TIGER 3D ENGINE V4")
print("GLB VERSION:", version)
print("GLB SIZE:", size)
print("MESH COUNT:", len(doc["meshes"]), "PASS")
print("POSITION ATTRIBUTES: PASS")
print("NORMAL ATTRIBUTES: PASS")
print("UV ATTRIBUTES: PASS")
print("TRIANGLE INDICES: PASS")
print("GLB STRUCTURE: PASS")
print("OUTPUT:", out)
print("V4 GLB EXPORT: ALL TESTS PASSED")
