import sys
import json
import struct
from pathlib import Path
from io import BytesIO

from PIL import Image

sys.path.insert(0, "tools/tiger_3d_engine")
from engine_v3_2 import Tiger3DEngineV3

out = Path("assets/engine/TIGER_Engine_V3_2_PBR_Test.glb")

# Generate five independent embedded PNG maps.
textures = []
colors = [
    (170, 100, 40),
    (128, 128, 255),
    (180, 180, 180),
    (80, 80, 80),
    (255, 180, 40)
]

names = ["Albedo", "Normal", "MetallicRoughness", "AO", "Emissive"]

for name, color in zip(names, colors):
    img = Image.new("RGB", (64, 64), color)
    stream = BytesIO()
    img.save(stream, format="PNG")
    textures.append({
        "name": name,
        "mimeType": "image/png",
        "data": stream.getvalue()
    })

mesh = {
    "name": "TIGER_PBR_Test_Mesh",
    "vertices": [
        [-1, 0, 0],
        [1, 0, 0],
        [0, 2, 0]
    ],
    "normals": [
        [0, 0, 1],
        [0, 0, 1],
        [0, 0, 1]
    ],
    "uv": [[0, 0], [1, 0], [0.5, 1]],
    "indices": [0, 1, 2],
    "material": 0
}

material = {
    "name": "TIGER_Advanced_PBR",
    "pbrMetallicRoughness": {
        "baseColorTexture": {"index": 0},
        "metallicRoughnessTexture": {"index": 2},
        "metallicFactor": 1.0,
        "roughnessFactor": 1.0
    },
    "normalTexture": {"index": 1},
    "occlusionTexture": {"index": 3},
    "emissiveTexture": {"index": 4},
    "emissiveFactor": [1, 1, 1]
}

engine = Tiger3DEngineV3()
size = engine.export(
    out,
    [mesh],
    [material],
    textures=textures
)

data = out.read_bytes()
magic, version, total = struct.unpack_from("<III", data)

assert magic == 0x46546C67
assert version == 2
assert total == len(data)

json_len, json_type = struct.unpack_from("<II", data, 12)
assert json_type == 0x4E4F534A

doc_start = 20
doc = json.loads(data[doc_start:doc_start + json_len])

bin_header = doc_start + json_len
bin_len, bin_type = struct.unpack_from("<II", data, bin_header)

assert bin_type == 0x004E4942
assert bin_header + 8 + bin_len == len(data)

assert len(doc["images"]) == 5
assert len(doc["textures"]) == 5

m = doc["materials"][0]
slots = [
    m["pbrMetallicRoughness"]["baseColorTexture"]["index"],
    m["pbrMetallicRoughness"]["metallicRoughnessTexture"]["index"],
    m["normalTexture"]["index"],
    m["occlusionTexture"]["index"],
    m["emissiveTexture"]["index"]
]

assert slots == [0, 2, 1, 3, 4]

for image in doc["images"]:
    view = doc["bufferViews"][image["bufferView"]]
    start = bin_header + 8 + view.get("byteOffset", 0)
    raw = data[start:start + view["byteLength"]]
    assert raw.startswith(b"\x89PNG\r\n\x1a\n")

print("ENGINE:", engine.VERSION)
print("GLB VERSION:", version)
print("GLB SIZE:", size)
print("EMBEDDED PNG MAPS: 5 PASS")
print("ALBEDO: PASS")
print("NORMAL: PASS")
print("METALLIC-ROUGHNESS: PASS")
print("AMBIENT OCCLUSION: PASS")
print("EMISSIVE: PASS")
print("PBR REFERENCES: PASS")
print("GLB STRUCTURE: PASS")
print("OUTPUT:", out)
