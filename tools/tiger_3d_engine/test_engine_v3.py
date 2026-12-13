import json
import struct
from pathlib import Path
from io import BytesIO

import numpy as np
from PIL import Image

from engine_v3 import Tiger3DEngineV3

out = Path("assets/engine/TIGER_Engine_V3_Integration_Test.glb")

image = Image.new("RGB", (64, 64))
pixels = image.load()

for y in range(64):
    for x in range(64):
        pixels[x, y] = (
            180 if (x // 8 + y // 8) % 2 else 40,
            110, 35
        )

png = BytesIO()
image.save(png, format="PNG")

mesh = {
    "name": "TIGER_Test_Mesh",
    "vertices": [[-1, 0, 0], [1, 0, 0], [0, 2, 0]],
    "normals": [[0, 0, 1], [0, 0, 1], [0, 0, 1]],
    "uv": [[0, 0], [1, 0], [0.5, 1]],
    "indices": [0, 1, 2],
    "material": 0
}

materials = [{
    "name": "TIGER_PBR_Test",
    "pbrMetallicRoughness": {
        "baseColorFactor": [1, 1, 1, 1],
        "metallicFactor": 0.1,
        "roughnessFactor": 0.7,
        "baseColorTexture": {"index": 0}
    }
}]

animations = [{
    "name": "TIGER_Wheel_Rotation_Test",
    "tracks": [{
        "node": 0,
        "path": "rotation",
        "times": [0.0, 1.0],
        "values": [
            [0, 0, 0, 1],
            [0, 0, 0.7071068, 0.7071068]
        ]
    }]
}]

engine = Tiger3DEngineV3()
size = engine.export(
    out, [mesh], materials,
    textures=[{
        "name": "TIGER_Checker_Texture",
        "mimeType": "image/png",
        "data": png.getvalue()
    }],
    animations=animations
)

data = out.read_bytes()
magic, version, total = struct.unpack_from("<III", data, 0)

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
assert doc["buffers"][0]["byteLength"] <= bin_len

primitive = doc["meshes"][0]["primitives"][0]
assert "TEXCOORD_0" in primitive["attributes"]
assert doc["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]["index"] == 0
assert doc["images"][0]["mimeType"] == "image/png"
assert len(doc["animations"]) == 1

time_accessor = doc["accessors"][
    doc["animations"][0]["samplers"][0]["input"]
]
assert isinstance(time_accessor["min"], (int, float))
assert isinstance(time_accessor["max"], (int, float))

view = doc["bufferViews"][doc["images"][0]["bufferView"]]
start = bin_header + 8 + view.get("byteOffset", 0)
png_data = data[start:start + view["byteLength"]]
assert png_data.startswith(b"\x89PNG\r\n\x1a\n")

print("ENGINE: TIGER 3D ENGINE V3.1")
print("GLB VERSION:", version)
print("GLB SIZE:", size)
print("UV: PASS")
print("EMBEDDED PNG: PASS")
print("PBR TEXTURE LINK: PASS")
print("ANIMATION: PASS")
print("SCALAR BOUNDS: PASS")
print("GLB STRUCTURE: PASS")
print("OUTPUT:", out)
