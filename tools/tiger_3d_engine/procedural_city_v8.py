"""TIGER 3D Engine V8: deterministic procedural city geometry.

Generates connected road corridors, rectangular building lots, and real
box-prism building meshes. Coordinates use X/Z ground plane and +Y height.
"""
from __future__ import annotations
import math
import random
import numpy as np


def _quad_prism(x0, z0, x1, z1, y0, y1):
    if not (x1 > x0 and z1 > z0 and y1 > y0):
        raise ValueError("prism dimensions must be positive")
    vertices = np.asarray([
        [x0,y0,z0], [x1,y0,z0], [x1,y0,z1], [x0,y0,z1],
        [x0,y1,z0], [x1,y1,z0], [x1,y1,z1], [x0,y1,z1]
    ], dtype=np.float32)
    faces = np.asarray([
        [0,2,1],[0,3,2], [4,5,6],[4,6,7],
        [0,1,5],[0,5,4], [1,2,6],[1,6,5],
        [2,3,7],[2,7,6], [3,0,4],[3,4,7]
    ], dtype=np.uint32)
    return {"vertices":vertices,"indices":faces.reshape(-1),
            "triangle_count":12}


def generate_procedural_city(rows=3, columns=3, block_size=24.0,
                             road_width=6.0, lot_margin=2.0,
                             lots_per_side=2, seed=17,
                             min_building_height=5.0,
                             max_building_height=42.0):
    """Return road surfaces, lots, and individual building prism meshes."""
    if rows < 1 or columns < 1 or block_size <= 0 or road_width <= 0:
        raise ValueError("rows, columns, block size and road width must be positive")
    if road_width >= block_size or lot_margin < 0 or lots_per_side < 1:
        raise ValueError("invalid road/lot dimensions")
    if min_building_height <= 0 or max_building_height < min_building_height:
        raise ValueError("invalid building height range")
    pitch = block_size + road_width
    width = columns * block_size + (columns + 1) * road_width
    depth = rows * block_size + (rows + 1) * road_width
    x_min, z_min = -width/2.0, -depth/2.0

    roads = []
    # Full-width road strips create connected intersections without gaps.
    for r in range(rows + 1):
        z0 = z_min + r * pitch
        roads.append({"kind":"road","axis":"x","x0":x_min,"x1":x_min+width,
                      "z0":z0,"z1":z0+road_width})
    for c in range(columns + 1):
        x0 = x_min + c * pitch
        roads.append({"kind":"road","axis":"z","x0":x0,"x1":x0+road_width,
                      "z0":z_min,"z1":z_min+depth})

    rng = random.Random(seed)
    lots, buildings = [], []
    usable = block_size - 2.0 * lot_margin
    if usable <= 0:
        raise ValueError("lot margins leave no buildable block area")
    cell = usable / lots_per_side
    for row in range(rows):
        for col in range(columns):
            bx0 = x_min + road_width + col * pitch
            bz0 = z_min + road_width + row * pitch
            for lr in range(lots_per_side):
                for lc in range(lots_per_side):
                    x0 = bx0 + lot_margin + lc * cell
                    z0 = bz0 + lot_margin + lr * cell
                    x1, z1 = x0 + cell, z0 + cell
                    height = rng.uniform(min_building_height,max_building_height)
                    lot_id = f"lot_{row}_{col}_{lr}_{lc}"
                    lots.append({"id":lot_id,"row":row,"column":col,
                                 "x0":x0,"x1":x1,"z0":z0,"z1":z1})
                    mesh = _quad_prism(x0,z0,x1,z1,0.0,height)
                    mesh.update({"name":"building_"+lot_id,"lot_id":lot_id,
                                 "height":height,"material":1})
                    buildings.append(mesh)
    return {
        "schema":"tiger-city-v8",
        "seed":int(seed),
        "dimensions":{"rows":rows,"columns":columns,
                      "block_size":float(block_size),"road_width":float(road_width),
                      "width":width,"depth":depth},
        "roads":roads,"lots":lots,"buildings":buildings,
        "counts":{"roads":len(roads),"lots":len(lots),
                  "buildings":len(buildings),"building_triangles":12*len(buildings)}
    }


def _flat_mesh(vertices, faces, name, material):
    """Expand triangles for reliable flat normals and valid GLB vertex attributes."""
    source = np.asarray(vertices, dtype=np.float32)
    triangles = np.asarray(faces, dtype=np.uint32).reshape(-1,3)
    expanded, normals, uvs, indices = [], [], [], []
    center = source.mean(axis=0)
    for tri in triangles:
        points = source[tri].copy()
        normal = np.cross(points[1]-points[0], points[2]-points[0])
        length = float(np.linalg.norm(normal))
        if length < 1e-10:
            raise ValueError("degenerate city triangle")
        normal /= length
        # Building faces point away from the prism center. Roads are oriented +Y.
        if material == 1 and float(np.dot(normal, points.mean(axis=0)-center)) < 0:
            points[[1,2]] = points[[2,1]]
            normal = -normal
        if material == 0 and normal[1] < 0:
            points[[1,2]] = points[[2,1]]
            normal = -normal
        base = len(expanded)
        expanded.extend(points.tolist())
        normals.extend([normal.tolist()]*3)
        uvs.extend([[0,0],[1,0],[1,1]])
        indices.extend([base,base+1,base+2])
    return {"name":name,"vertices":np.asarray(expanded,dtype=np.float32),
            "normals":np.asarray(normals,dtype=np.float32),
            "uv":np.asarray(uvs,dtype=np.float32),
            "indices":np.asarray(indices,dtype=np.uint32),
            "material":material}


def export_city_glb(city, path):
    """Export the generated road/building geometry as an ordinary GLB scene."""
    validate_city(city)
    meshes = []
    for i, road in enumerate(city["roads"]):
        x0,x1,z0,z1 = road["x0"],road["x1"],road["z0"],road["z1"]
        vertices = [[x0,0.02,z0],[x1,0.02,z0],
                    [x1,0.02,z1],[x0,0.02,z1]]
        faces = [[0,2,1],[0,3,2]]
        meshes.append(_flat_mesh(vertices,faces,"TIGER_Road_%03d"%i,0))
    for building in city["buildings"]:
        meshes.append(_flat_mesh(building["vertices"],building["indices"],
                                 building["name"],1))
    materials = [
        {"name":"TIGER_Asphalt","pbrMetallicRoughness":{
            "baseColorFactor":[0.12,0.13,0.14,1.0],
            "metallicFactor":0.0,"roughnessFactor":0.92}},
        {"name":"TIGER_Building_Concrete","pbrMetallicRoughness":{
            "baseColorFactor":[0.58,0.60,0.62,1.0],
            "metallicFactor":0.05,"roughnessFactor":0.78}}
    ]
    from engine_v3_2 import Tiger3DEngineV3
    from engine_v4_1_v10 import verify_glb
    Tiger3DEngineV3().export(path,meshes,materials)
    info = verify_glb(path)
    if info["meshes"] != len(meshes) or info["materials"] != 2:
        raise ValueError("city GLB export count mismatch")
    return info


def validate_city(city):
    if city.get("schema") != "tiger-city-v8":
        raise ValueError("unsupported city schema")
    roads, lots, buildings = city["roads"], city["lots"], city["buildings"]
    if len(lots) != len(buildings) or not roads:
        raise ValueError("city geometry collections are incomplete")
    ids = set()
    for lot, building in zip(lots, buildings):
        if lot["id"] in ids or building.get("lot_id") != lot["id"]:
            raise ValueError("lot/building identity mismatch")
        ids.add(lot["id"])
        if not (lot["x1"] > lot["x0"] and lot["z1"] > lot["z0"]):
            raise ValueError("invalid lot footprint")
        v = np.asarray(building["vertices"])
        idx = np.asarray(building["indices"])
        if v.shape != (8,3) or idx.shape != (36,) or np.any(idx >= len(v)):
            raise ValueError("invalid building prism mesh")
        if not np.isfinite(v).all() or not math.isclose(
                float(v[:,1].max()), float(building["height"]), rel_tol=1e-5):
            raise ValueError("invalid building mesh height/vertices")
    for road in roads:
        if road["kind"] != "road" or road["x1"] <= road["x0"] or road["z1"] <= road["z0"]:
            raise ValueError("invalid road corridor")
    expected = city["counts"]
    if (expected["roads"],expected["lots"],expected["buildings"]) != (
            len(roads),len(lots),len(buildings)):
        raise ValueError("city count metadata mismatch")
    return {"valid":True,"roads":len(roads),"lots":len(lots),
            "buildings":len(buildings),"triangles":sum(
                int(b["triangle_count"]) for b in buildings)}
