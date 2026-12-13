import os
import sys
import json
import shutil
import struct
import traceback
from pathlib import Path
from datetime import datetime

import numpy as np
from PIL import Image

ROOT = Path(".")
ENGINE_DIR = ROOT / "tools/tiger_3d_engine"
ASSET_DIR = ROOT / "assets/engine"
BACKUP = ENGINE_DIR / ("backup_pre_v10_" + datetime.now().strftime("%Y%m%d_%H%M%S"))

sys.path.insert(0, str(ENGINE_DIR))

print("\n===== TIGER 3D ENGINE V10 UPGRADE =====")

# 1. Verify and preserve previous engines.
required = [
    ENGINE_DIR / "glb_engine.py",
    ENGINE_DIR / "geometry_v2.py",
    ENGINE_DIR / "engine_v3.py",
    ENGINE_DIR / "engine_v3_2.py",
]

for path in required:
    if not path.exists():
        raise SystemExit("STOP: Missing " + str(path))

BACKUP.mkdir(parents=True, exist_ok=True)

for path in required:
    shutil.copy2(path, BACKUP / path.name)

print("BACKUP: PASS", BACKUP)

# 2. Verify V3.2 before extending it.
from engine_v3_2 import Tiger3DEngineV3

assert Tiger3DEngineV3.VERSION == "TIGER 3D ENGINE V3.2"
print("V3.2 BASE ENGINE: PASS")


# 3. V4: Advanced geometry foundation.
def normals(vertices, indices):
    v = np.asarray(vertices, dtype=np.float32)
    idx = np.asarray(indices, dtype=np.int64).reshape(-1, 3)
    n = np.zeros_like(v)

    for a, b, c in idx:
        face = np.cross(v[b] - v[a], v[c] - v[a])
        n[a] += face
        n[b] += face
        n[c] += face

    lengths = np.linalg.norm(n, axis=1)
    lengths[lengths == 0] = 1
    return n / lengths[:, None]


def sweep_tube(name, points, radius=0.2, sides=12, material=0):
    points = np.asarray(points, dtype=np.float32)

    if points.ndim != 2 or points.shape[1] != 3 or len(points) < 2:
        raise ValueError("Tube needs at least two 3D points")
    if radius <= 0 or sides < 3:
        raise ValueError("Invalid tube dimensions")

    vertices, uv, indices = [], [], []

    for i, point in enumerate(points):
        tangent = points[min(i + 1, len(points)-1)] - points[max(i-1, 0)]
        tangent /= max(float(np.linalg.norm(tangent)), 1e-8)

        ref = np.array([0, 1, 0], dtype=np.float32)
        if abs(float(np.dot(tangent, ref))) > 0.95:
            ref = np.array([1, 0, 0], dtype=np.float32)

        side = np.cross(tangent, ref)
        side /= max(float(np.linalg.norm(side)), 1e-8)
        up = np.cross(tangent, side)
        up /= max(float(np.linalg.norm(up)), 1e-8)

        for j in range(sides):
            angle = 2 * np.pi * j / sides
            offset = radius * (
                np.cos(angle) * side + np.sin(angle) * up
            )
            vertices.append(point + offset)
            uv.append([j / sides, i / (len(points)-1)])

    for i in range(len(points)-1):
        for j in range(sides):
            a = i*sides + j
            b = i*sides + (j+1) % sides
            c = (i+1)*sides + (j+1) % sides
            d = (i+1)*sides + j
            indices.extend([a, b, c, a, c, d])

    v = np.asarray(vertices, dtype=np.float32)
    idx = np.asarray(indices, dtype=np.uint32)

    return {
        "name": name,
        "vertices": v,
        "normals": normals(v, idx),
        "uv": np.asarray(uv, dtype=np.float32),
        "indices": idx,
        "material": material
    }


# 4. V5: PBR texture validation foundation.
def validate_texture(data, mime, max_dimension=4096):
    if mime not in ("image/png", "image/jpeg"):
        raise ValueError("Only PNG/JPEG textures are supported")

    from io import BytesIO
    with Image.open(BytesIO(data)) as img:
        img.verify()

    with Image.open(BytesIO(data)) as img:
        width, height = img.size
        if width < 1 or height < 1:
            raise ValueError("Invalid image dimensions")
        if width > max_dimension or height > max_dimension:
            raise ValueError("Texture exceeds configured dimension limit")
        return {
            "width": width,
            "height": height,
            "format": img.format,
            "channels": len(img.getbands())
        }


# 5. V6: Skeleton and animation data validation.
def validate_skeleton(joints, parents):
    if len(joints) == 0 or len(joints) != len(parents):
        raise ValueError("Invalid skeleton")

    for i, parent in enumerate(parents):
        if parent < -1 or parent >= len(joints) or parent == i:
            raise ValueError("Invalid joint parent")

    for start in range(len(parents)):
        seen = set()
        current = start
        while current != -1:
            if current in seen:
                raise ValueError("Skeleton hierarchy cycle")
            seen.add(current)
            current = parents[current]

    return True


def validate_animation(times, values):
    t = np.asarray(times, dtype=np.float32)
    v = np.asarray(values, dtype=np.float32)

    if t.ndim != 1 or len(t) < 2:
        raise ValueError("Animation needs at least two keyframes")
    if not np.isfinite(t).all() or not np.isfinite(v).all():
        raise ValueError("Non-finite animation data")
    if np.any(t < 0) or np.any(np.diff(t) <= 0):
        raise ValueError("Animation times must increase")
    if len(t) != len(v):
        raise ValueError("Animation keyframe count mismatch")
    return True


# 6. V7: Basic vehicle kinematics foundation.
def vehicle_step(speed, steering, throttle, brake, dt):
    if dt <= 0:
        raise ValueError("dt must be positive")

    acceleration = max(0.0, min(1.0, throttle)) * 4.0
    deceleration = max(0.0, min(1.0, brake)) * 9.0
    new_speed = max(0.0, speed + (acceleration-deceleration)*dt)

    return {
        "speed": new_speed,
        "steering": max(-1.0, min(1.0, steering))
    }


# 7. V8: Procedural city layout foundation.
def city_layout(rows=4, columns=4, spacing=20.0):
    if rows < 1 or columns < 1 or spacing <= 0:
        raise ValueError("Invalid city dimensions")

    blocks = []
    for z in range(rows):
        for x in range(columns):
            blocks.append({
                "x": (x-(columns-1)/2)*spacing,
                "z": (z-(rows-1)/2)*spacing,
                "width": spacing*0.65,
                "depth": spacing*0.65
            })
    return blocks


# 8. V9: Mesh batching and LOD planning foundation.
def batch_meshes(meshes):
    groups = {}

    for mesh in meshes:
        material = int(mesh.get("material", 0))
        groups.setdefault(material, []).append(mesh)

    result = []
    for material, group in groups.items():
        vertices, indices, uvs = [], [], []
        offset = 0
        has_uv = all("uv" in m for m in group)

        for mesh in group:
            v = np.asarray(mesh["vertices"], dtype=np.float32)
            idx = np.asarray(mesh["indices"], dtype=np.uint32)
            vertices.extend(v.tolist())
            indices.extend((idx + offset).tolist())
            if has_uv:
                uvs.extend(np.asarray(mesh["uv"]).tolist())
            offset += len(v)

        v = np.asarray(vertices, dtype=np.float32)
        idx = np.asarray(indices, dtype=np.uint32)
        item = {
            "name": "TIGER_Batch_Material_" + str(material),
            "vertices": v,
            "normals": normals(v, idx),
            "indices": idx,
            "material": material
        }
        if has_uv:
            item["uv"] = np.asarray(uvs, dtype=np.float32)
        result.append(item)

    return result


def lod_plan(triangle_count):
    if triangle_count < 1:
        raise ValueError("Mesh must contain triangles")
    return {
        "LOD0": triangle_count,
        "LOD1_TARGET": max(1, int(triangle_count * 0.5)),
        "LOD2_TARGET": max(1, int(triangle_count * 0.2)),
        "status": "TARGETS_ONLY_NOT_SIMPLIFIED"
    }


# 9. V10: Export pipeline foundation.
def export_asset(path, meshes, materials, textures=None):
    textures = textures or []

    for item in textures:
        validate_texture(item["data"], item.get("mimeType", "image/png"))

    engine = Tiger3DEngineV3()
    size = engine.export(
        path,
        meshes,
        materials,
        textures=textures
    )

    data = Path(path).read_bytes()
    magic, version, total = struct.unpack_from("<III", data)

    if magic != 0x46546C67 or version != 2 or total != len(data):
        raise ValueError("Exported GLB failed structural validation")

    return size


# 10. Run real smoke tests for each milestone.
results = {}

def test(name, fn):
    try:
        fn()
        results[name] = "PASS"
        print(name + ": PASS")
    except Exception as exc:
        results[name] = "FAIL: " + str(exc)
        print(name + ": FAIL:", exc)
        raise


def test_v4():
    mesh = sweep_tube(
        "V4_Test_Tube",
        [[0, 0, 0], [0, 1, 0], [1, 2, 0]],
        radius=0.2,
        sides=12
    )
    assert len(mesh["vertices"]) == 36
    assert len(mesh["indices"]) == 144
    assert "uv" in mesh


def test_v5():
    from io import BytesIO
    from PIL import Image
    stream = BytesIO()
    Image.new("RGB", (64, 64), (120, 80, 40)).save(stream, "PNG")
    info = validate_texture(stream.getvalue(), "image/png")
    assert info["width"] == 64


def test_v6():
    assert validate_skeleton(
        ["root", "wheel"],
        [-1, 0]
    )
    assert validate_animation([0, 1], [[0, 0, 0], [1, 0, 0]])


def test_v7():
    state = vehicle_step(10, 0.2, 0.5, 0, 0.1)
    assert state["speed"] > 10


def test_v8():
    assert len(city_layout(4, 4)) == 16


def test_v9():
    from geometry_v2 import box
    a = box("A", (1, 1, 1), material=0)
    b = box("B", (1, 1, 1), center=(2, 0, 0), material=0)
    merged = batch_meshes([a, b])
    assert len(merged) == 1
    assert len(merged[0]["vertices"]) == 48
    assert lod_plan(100)["LOD1_TARGET"] == 50


def test_v10():
    from geometry_v2 import box
    mesh = box("V10_Test_Box", (1, 1, 1), material=0)
    material = [{
        "name": "TIGER_Test_Material",
        "pbrMetallicRoughness": {
            "baseColorFactor": [0.7, 0.2, 0.1, 1],
            "metallicFactor": 0.2,
            "roughnessFactor": 0.7
        }
    }]
    path = ASSET_DIR / "TIGER_Engine_V10_Pipeline_Test.glb"
    size = export_asset(path, [mesh], material)
    assert size > 100
    assert path.exists()


test("V4_ADVANCED_GEOMETRY_FOUNDATION", test_v4)
test("V5_PBR_TEXTURE_VALIDATION", test_v5)
test("V6_SKELETON_ANIMATION_VALIDATION", test_v6)
test("V7_VEHICLE_KINEMATICS_FOUNDATION", test_v7)
test("V8_PROCEDURAL_CITY_LAYOUT", test_v8)
test("V9_BATCHING_LOD_PLANNING", test_v9)
test("V10_GLB_PIPELINE_EXPORT", test_v10)

# 11. Write an honest milestone report.
report = {
    "engine": "TIGER 3D ENGINE",
    "target": "V10",
    "created_at": datetime.now().isoformat(),
    "backup": str(BACKUP),
    "milestones": results,
    "limitations": [
        "V5 validates textures; it does not generate photorealistic texture maps.",
        "V6 validates skeleton hierarchy and animation data; GLB skinning export is not implemented.",
        "V7 provides basic kinematics; it is not a full physics or collision solver.",
        "V8 generates city block layouts; it is not a complete city generator.",
        "V9 batches meshes and calculates LOD targets; it does not simplify geometry into LOD meshes.",
        "Godot runtime rendering and Android performance are not verified."
    ]
}

report_path = ENGINE_DIR / "V10_UPGRADE_REPORT.json"
report_path.write_text(json.dumps(report, indent=2))

print("\n===== UPGRADE REPORT =====")
for name, status in results.items():
    print(name, status)

print("REPORT:", report_path)
print("BACKUP:", BACKUP)
print("V10 TEST GLB:", ASSET_DIR / "TIGER_Engine_V10_Pipeline_Test.glb")
print("\nFOUNDATION UPGRADE COMPLETE")
print("Production V10 status: NOT YET VERIFIED")
