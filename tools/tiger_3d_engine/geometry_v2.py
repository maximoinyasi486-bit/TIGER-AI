import json
import struct
from pathlib import Path
import numpy as np


def calculate_normals(vertices, indices):
    normals = np.zeros_like(vertices, dtype=np.float64)
    triangles = indices.reshape(-1, 3)

    for a, b, c in triangles:
        normal = np.cross(vertices[b] - vertices[a],
                          vertices[c] - vertices[a])
        normals[a] += normal
        normals[b] += normal
        normals[c] += normal

    lengths = np.linalg.norm(normals, axis=1)
    lengths[lengths == 0] = 1
    return (normals / lengths[:, None]).astype(np.float32)


def box(name, size, center=(0, 0, 0), material=0):
    x, y, z = np.array(size, dtype=float) / 2
    cx, cy, cz = center

    faces = [
        [( -1,-1, 1),( 1,-1, 1),( 1, 1, 1),(-1, 1, 1)],
        [( 1,-1,-1),(-1,-1,-1),(-1, 1,-1),( 1, 1,-1)],
        [( 1,-1, 1),( 1,-1,-1),( 1, 1,-1),( 1, 1, 1)],
        [(-1,-1,-1),(-1,-1, 1),(-1, 1, 1),(-1, 1,-1)],
        [(-1, 1, 1),( 1, 1, 1),( 1, 1,-1),(-1, 1,-1)],
        [(-1,-1,-1),( 1,-1,-1),( 1,-1, 1),(-1,-1, 1)]
    ]

    vertices, indices = [], []
    for face in faces:
        start = len(vertices)
        for px, py, pz in face:
            vertices.append((cx + px*x, cy + py*y, cz + pz*z))
        indices.extend([start, start+1, start+2,
                        start, start+2, start+3])

    v = np.array(vertices, dtype=np.float32)
    i = np.array(indices, dtype=np.uint32)
    return {"name": name, "vertices": v, "indices": i,
            "normals": calculate_normals(v, i), "material": material}


def lathe(name, profile, segments=32, material=0):
    vertices, indices = [], []
    profile = list(profile)

    for radius, y in profile:
        for j in range(segments):
            angle = 2 * np.pi * j / segments
            vertices.append((radius*np.cos(angle), y,
                             radius*np.sin(angle)))

    for ring in range(len(profile)-1):
        for j in range(segments):
            a = ring*segments + j
            b = ring*segments + (j+1) % segments
            c = (ring+1)*segments + (j+1) % segments
            d = (ring+1)*segments + j
            indices.extend([a, b, c, a, c, d])

    v = np.array(vertices, dtype=np.float32)
    i = np.array(indices, dtype=np.uint32)
    return {"name": name, "vertices": v, "indices": i,
            "normals": calculate_normals(v, i), "material": material}


def export_scene(path, meshes, materials):
    binary = bytearray()
    views, accessors = [], []
    gltf_meshes, nodes = [], []

    def add_data(array, target=None):
        while len(binary) % 4:
            binary.append(0)
        offset = len(binary)
        raw = np.ascontiguousarray(array).tobytes()
        binary.extend(raw)

        view = {"buffer": 0, "byteOffset": offset,
                "byteLength": len(raw)}
        if target:
            view["target"] = target
        views.append(view)
        return len(views)-1

    for mesh in meshes:
        v = np.asarray(mesh["vertices"], dtype="<f4")
        n = np.asarray(mesh["normals"], dtype="<f4")
        idx = np.asarray(mesh["indices"], dtype="<u4")

        if v.ndim != 2 or v.shape[1] != 3 or n.shape != v.shape:
            raise ValueError("Invalid vertex or normal array")
        if idx.size == 0 or idx.size % 3 or int(idx.max()) >= len(v):
            raise ValueError("Invalid triangle indices")

        pv = add_data(v, 34962)
        nv = add_data(n, 34962)
        iv = add_data(idx, 34963)

        p = len(accessors)
        accessors.append({
            "bufferView": pv, "componentType": 5126,
            "count": len(v), "type": "VEC3",
            "min": v.min(axis=0).tolist(),
            "max": v.max(axis=0).tolist()
        })
        normal_index = len(accessors)
        accessors.append({
            "bufferView": nv, "componentType": 5126,
            "count": len(n), "type": "VEC3"
        })
        index_index = len(accessors)
        accessors.append({
            "bufferView": iv, "componentType": 5125,
            "count": len(idx), "type": "SCALAR"
        })

        material_index = int(mesh["material"])
        if not 0 <= material_index < len(materials):
            raise ValueError("Material index out of range")

        gltf_meshes.append({
            "name": mesh["name"],
            "primitives": [{
                "attributes": {"POSITION": p, "NORMAL": normal_index},
                "indices": index_index,
                "material": material_index,
                "mode": 4
            }]
        })
        nodes.append({"mesh": len(nodes), "name": mesh["name"]})

    document = {
        "asset": {"version": "2.0", "generator": "TIGER 3D ENGINE V2"},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": gltf_meshes,
        "materials": materials,
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": views,
        "accessors": accessors
    }

    js = json.dumps(document, separators=(",", ":")).encode()
    js += b" " * ((4-len(js) % 4) % 4)
    while len(binary) % 4:
        binary.append(0)

    total = 12 + 8 + len(js) + 8 + len(binary)
    glb = (
        struct.pack("<III", 0x46546C67, 2, total) +
        struct.pack("<II", len(js), 0x4E4F534A) + js +
        struct.pack("<II", len(binary), 0x004E4942) + binary
    )

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(glb)
    return len(glb)


if __name__ == "__main__":
    materials = [
        {
            "name": "Chassis Steel",
            "pbrMetallicRoughness": {
                "baseColorFactor": [0.12, 0.14, 0.17, 1],
                "metallicFactor": 0.8,
                "roughnessFactor": 0.38
            }
        },
        {
            "name": "Rubber",
            "pbrMetallicRoughness": {
                "baseColorFactor": [0.025, 0.025, 0.025, 1],
                "metallicFactor": 0,
                "roughnessFactor": 0.9
            }
        },
        {
            "name": "Alloy",
            "pbrMetallicRoughness": {
                "baseColorFactor": [0.55, 0.58, 0.62, 1],
                "metallicFactor": 0.9,
                "roughnessFactor": 0.25
            }
        }
    ]

    meshes = [
        box("Chassis_Test", (4.5, 0.35, 1.5),
            center=(0, 1, 0), material=0),
        lathe("Wheel_Test", [
            (0.42, -0.18), (0.48, -0.12),
            (0.50, 0.12), (0.42, 0.18)
        ], segments=48, material=1),
        lathe("Alloy_Rim_Test", [
            (0.25, -0.19), (0.28, -0.16),
            (0.28, 0.16), (0.25, 0.19)
        ], segments=48, material=2)
    ]

    output = "assets/engine/TIGER_Engine_V2_Test.glb"
    size = export_scene(output, meshes, materials)

    print("ENGINE: TIGER 3D ENGINE V2")
    print("MESHES:", len(meshes))
    print("MATERIALS:", len(materials))
    print("TRIANGLES:", sum(len(m["indices"])//3 for m in meshes))
    print("GLB SIZE:", size)
    print("OUTPUT:", output)
    print("STATUS: EXPORTED")
