import json
import struct
from pathlib import Path
import numpy as np

def make_cube():
    faces = [
        ((0,0,1),  [(-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)]),
        ((0,0,-1), [(1,-1,-1),(-1,-1,-1),(-1,1,-1),(1,1,-1)]),
        ((1,0,0),  [(1,-1,1),(1,-1,-1),(1,1,-1),(1,1,1)]),
        ((-1,0,0), [(-1,-1,-1),(-1,-1,1),(-1,1,1),(-1,1,-1)]),
        ((0,1,0),  [(-1,1,1),(1,1,1),(1,1,-1),(-1,1,-1)]),
        ((0,-1,0), [(-1,-1,-1),(1,-1,-1),(1,-1,1),(-1,-1,1)])
    ]
    vertices, normals, indices = [], [], []
    for normal, corners in faces:
        start = len(vertices)
        vertices.extend(corners)
        normals.extend([normal] * 4)
        indices.extend([
            start, start+1, start+2,
            start, start+2, start+3
        ])
    return (np.array(vertices, dtype=np.float32),
            np.array(normals, dtype=np.float32),
            np.array(indices, dtype=np.uint16))

def export_glb(path, vertices, normals, indices):
    vertices = np.asarray(vertices, dtype="<f4")
    normals = np.asarray(normals, dtype="<f4")
    indices = np.asarray(indices, dtype="<u2")

    if vertices.ndim != 2 or vertices.shape[1] != 3:
        raise ValueError("Vertices must have shape (N,3)")
    if normals.shape != vertices.shape:
        raise ValueError("Normals must match vertices")
    if indices.ndim != 1 or len(indices) % 3:
        raise ValueError("Indices must be triangles")
    if len(indices) == 0 or int(indices.max()) >= len(vertices):
        raise ValueError("Invalid mesh indices")

    chunks = []
    views = []

    def add_buffer(data, target):
        while sum(map(len, chunks)) % 4:
            chunks.append(b"\x00")
        offset = sum(map(len, chunks))
        raw = data.tobytes()
        chunks.append(raw)
        views.append({
            "buffer": 0,
            "byteOffset": offset,
            "byteLength": len(raw),
            "target": target
        })
        return len(views)-1

    pos_view = add_buffer(vertices, 34962)
    norm_view = add_buffer(normals, 34962)
    idx_view = add_buffer(indices, 34963)
    binary = b"".join(chunks)

    document = {
        "asset": {"version": "2.0", "generator": "TIGER 3D ENGINE V1"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "TIGER_Engine_Test"}],
        "meshes": [{
            "name": "TIGER_Test_Mesh",
            "primitives": [{
                "attributes": {"POSITION": 0, "NORMAL": 1},
                "indices": 2,
                "material": 0,
                "mode": 4
            }]
        }],
        "materials": [{
            "name": "TIGER_PBR_Material",
            "pbrMetallicRoughness": {
                "baseColorFactor": [0.12, 0.32, 0.65, 1.0],
                "metallicFactor": 0.65,
                "roughnessFactor": 0.32
            }
        }],
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": views,
        "accessors": [
            {
                "bufferView": pos_view, "componentType": 5126,
                "count": len(vertices), "type": "VEC3",
                "min": vertices.min(axis=0).tolist(),
                "max": vertices.max(axis=0).tolist()
            },
            {
                "bufferView": norm_view, "componentType": 5126,
                "count": len(normals), "type": "VEC3"
            },
            {
                "bufferView": idx_view, "componentType": 5123,
                "count": len(indices), "type": "SCALAR"
            }
        ]
    }

    js = json.dumps(document, separators=(",", ":")).encode()
    js += b" " * ((4 - len(js) % 4) % 4)
    binary += b"\x00" * ((4 - len(binary) % 4) % 4)
    total = 12 + 8 + len(js) + 8 + len(binary)

    output = (
        struct.pack("<III", 0x46546C67, 2, total) +
        struct.pack("<II", len(js), 0x4E4F534A) + js +
        struct.pack("<II", len(binary), 0x004E4942) + binary
    )
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(output)
    return len(output)

if __name__ == "__main__":
    v, n, i = make_cube()
    target = "assets/engine/TIGER_Engine_Test.glb"
    size = export_glb(target, v, n, i)
    print("ENGINE:", "TIGER 3D ENGINE V1")
    print("VERTICES:", len(v))
    print("TRIANGLES:", len(i)//3)
    print("GLB SIZE:", size, "bytes")
    print("OUTPUT:", target)
    print("STATUS: EXPORTED")
