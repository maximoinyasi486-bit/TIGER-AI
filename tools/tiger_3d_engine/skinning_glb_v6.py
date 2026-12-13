"""TIGER 3D Engine V6: minimal glTF 2.0 skinning and joint animation exporter.

Uses NumPy only. Produces a real GLB with JOINTS_0, WEIGHTS_0, inverse bind
matrices, a joint hierarchy, and animation channels targeting joint nodes.
"""
from __future__ import annotations
import json
import struct
from pathlib import Path
import numpy as np

GLB_MAGIC = 0x46546C67
JSON_CHUNK = 0x4E4F534A
BIN_CHUNK = 0x004E4942


class _Binary:
    def __init__(self):
        self.data = bytearray()
        self.views = []
        self.accessors = []

    def add(self, array, component_type, accessor_type, target=None,
            normalized=False, bounds=False, matrix_column_major=False):
        a = np.asarray(array)
        if matrix_column_major:
            a = np.asarray([np.asarray(m, dtype="<f4").reshape(16, order="F")
                            for m in a], dtype="<f4")
        else:
            dtype = {5121:"u1", 5123:"<u2", 5125:"<u4", 5126:"<f4"}[component_type]
            a = np.ascontiguousarray(a, dtype=dtype)
        if a.ndim == 1:
            a = a.reshape(-1, 1)
        raw = a.tobytes(order="C")
        while len(self.data) % 4:
            self.data.append(0)
        offset = len(self.data)
        self.data.extend(raw)
        view = {"buffer":0, "byteOffset":offset, "byteLength":len(raw)}
        if target is not None:
            view["target"] = target
        view_index = len(self.views)
        self.views.append(view)
        count = int(a.shape[0])
        expected_width = {"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4,"MAT4":16}[accessor_type]
        if a.reshape(count, -1).shape[1] != expected_width:
            raise ValueError("accessor data width does not match glTF type")
        acc = {"bufferView":view_index, "componentType":component_type,
               "count":count, "type":accessor_type}
        if normalized:
            acc["normalized"] = True
        if bounds:
            flat = a.reshape(count, -1)
            acc["min"] = np.min(flat, axis=0).astype(float).tolist()
            acc["max"] = np.max(flat, axis=0).astype(float).tolist()
        accessor_index = len(self.accessors)
        self.accessors.append(acc)
        return accessor_index


def _validate_skin_inputs(vertices, joints, weights, parents):
    v = np.asarray(vertices, dtype=np.float32)
    j = np.asarray(joints)
    w = np.asarray(weights, dtype=np.float32)
    if v.ndim != 2 or v.shape[1] != 3 or len(v) < 3 or not np.isfinite(v).all():
        raise ValueError("vertices must be finite Nx3")
    if j.shape != (len(v), 4) or w.shape != (len(v), 4):
        raise ValueError("JOINTS_0 and WEIGHTS_0 must be Nx4")
    if len(parents) < 1:
        raise ValueError("at least one joint is required")
    if not np.issubdtype(j.dtype, np.integer) or np.any(j < 0) or np.any(j >= len(parents)):
        raise ValueError("joint indices out of range")
    if not np.isfinite(w).all() or np.any(w < 0):
        raise ValueError("weights must be finite and non-negative")
    sums = w.sum(axis=1)
    if np.any(sums <= 1e-8):
        raise ValueError("each vertex needs a positive skin weight")
    w = w / sums[:, None]
    if len(v) < 3:
        raise ValueError("mesh requires at least three vertices")
    return v, j.astype(np.uint16), w


def export_skinned_glb(path, vertices, indices, joints, weights,
                       joint_names=("root", "steering_joint"),
                       parents=(-1, 0), animation_duration=1.0):
    """Export one skinned mesh, hierarchy, inverse bind matrices and rotation clip."""
    v, j, w = _validate_skin_inputs(vertices, joints, weights, parents)
    if len(joint_names) != len(parents) or len(set(joint_names)) != len(joint_names):
        raise ValueError("joint names/parents mismatch")
    if len(parents) > 65535:
        raise ValueError("too many joints for uint16 JOINTS_0")
    for i, p in enumerate(parents):
        if not isinstance(p, (int, np.integer)) or p < -1 or p >= len(parents) or p == i:
            raise ValueError("invalid joint parent")
        seen, cur = set(), i
        while cur != -1:
            if cur in seen:
                raise ValueError("joint hierarchy cycle")
            seen.add(cur)
            cur = int(parents[cur])
    idx = np.asarray(indices)
    if idx.ndim != 1 or len(idx) < 3 or len(idx) % 3 or np.any(idx < 0) or np.any(idx >= len(v)):
        raise ValueError("indices must be triangle list within vertex range")
    idx = idx.astype(np.uint16 if len(v) <= 65535 else np.uint32)
    if animation_duration <= 0:
        raise ValueError("animation duration must be positive")

    # A simple bent-arm style test skeleton: root at origin, child one unit above.
    joint_count = len(parents)
    local = []
    for i, p in enumerate(parents):
        mat = np.eye(4, dtype=np.float32)
        if p != -1:
            mat[1, 3] = 1.0
        local.append(mat)
    world = []
    for i, p in enumerate(parents):
        world.append(local[i] if p == -1 else world[int(p)] @ local[i])
    inverse_bind = [np.linalg.inv(m).astype(np.float32) for m in world]

    normals = np.zeros_like(v)
    for tri in idx.reshape(-1, 3):
        a, b, c = v[tri]
        n = np.cross(b-a, c-a)
        if np.linalg.norm(n) < 1e-10:
            raise ValueError("degenerate triangle")
        normals[tri] += n
    lengths = np.linalg.norm(normals, axis=1)
    normals[lengths < 1e-10] = [0, 0, 1]
    lengths = np.linalg.norm(normals, axis=1)
    normals /= lengths[:, None]

    binary = _Binary()
    pos_acc = binary.add(v, 5126, "VEC3", 34962, bounds=True)
    norm_acc = binary.add(normals, 5126, "VEC3", 34962)
    joint_acc = binary.add(j, 5123, "VEC4", 34962)
    weight_acc = binary.add(w, 5126, "VEC4", 34962)
    index_acc = binary.add(idx, 5123 if idx.dtype == np.uint16 else 5125,
                           "SCALAR", 34963)
    ibm_acc = binary.add(inverse_bind, 5126, "MAT4",
                         matrix_column_major=True)

    times = np.asarray([0.0, animation_duration * 0.5, animation_duration],
                       dtype=np.float32)
    # Small rotation about local Z, quaternion order x,y,z,w.
    angles = np.asarray([0.0, 0.35, 0.0], dtype=np.float32)
    rotations = np.stack([
        np.zeros(2, dtype=np.float32).tolist() +
        [float(np.sin(a/2)), float(np.cos(a/2))]
        for a in angles
    ]).astype(np.float32)
    time_acc = binary.add(times, 5126, "SCALAR", bounds=True)
    rotation_acc = binary.add(rotations, 5126, "VEC4")

    # Mesh node 0; joint nodes start at 1 and follow input order.
    nodes = [{"name":"TIGER_SkinnedMesh", "mesh":0, "skin":0}]
    for i, name in enumerate(joint_names):
        node = {"name":str(name)}
        children = [k+1 for k,p in enumerate(parents) if p == i]
        if children:
            node["children"] = children
        if parents[i] != -1:
            node["translation"] = [0.0, 1.0, 0.0]
        nodes.append(node)
    roots = [0] + [i+1 for i,p in enumerate(parents) if p == -1]
    animated_joint = 1 if joint_count > 1 else 0
    channel = {"sampler":0, "target":{"node":animated_joint+1, "path":"rotation"}}
    doc = {
        "asset":{"version":"2.0","generator":"TIGER_3D_ENGINE_V6"},
        "scene":0, "scenes":[{"nodes":roots}], "nodes":nodes,
        "meshes":[{"name":"TIGER_V6_SkinnedMesh","primitives":[{
            "attributes":{"POSITION":pos_acc,"NORMAL":norm_acc,
                          "JOINTS_0":joint_acc,"WEIGHTS_0":weight_acc},
            "indices":index_acc,"material":0,"mode":4}]}],
        "materials":[{"name":"TIGER_V6_Default",
                      "pbrMetallicRoughness":{"baseColorFactor":[0.65,0.68,0.72,1.0],
                                              "metallicFactor":0.15,"roughnessFactor":0.65}}],
        "skins":[{"name":"TIGER_V6_Skeleton","inverseBindMatrices":ibm_acc,
                  "skeleton":1,"joints":[i+1 for i in range(joint_count)]}],
        "animations":[{"name":"TIGER_V6_JointMotion",
                       "samplers":[{"input":time_acc,"output":rotation_acc,
                                    "interpolation":"LINEAR"}],
                       "channels":[channel]}],
        "buffers":[{"byteLength":len(binary.data)}],
        "bufferViews":binary.views, "accessors":binary.accessors
    }
    json_bytes = json.dumps(doc, separators=(",",":"), allow_nan=False).encode("utf-8")
    json_bytes += b" " * ((4-len(json_bytes)%4)%4)
    bin_bytes = bytes(binary.data) + b"\0" * ((4-len(binary.data)%4)%4)
    total = 12 + 8 + len(json_bytes) + 8 + len(bin_bytes)
    glb = (struct.pack("<III", GLB_MAGIC, 2, total) +
           struct.pack("<II", len(json_bytes), JSON_CHUNK) + json_bytes +
           struct.pack("<II", len(bin_bytes), BIN_CHUNK) + bin_bytes)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(glb)
    return validate_skinned_glb(path)


def validate_skinned_glb(path):
    data = Path(path).read_bytes()
    if len(data) < 28:
        raise ValueError("GLB too short")
    magic, version, total = struct.unpack_from("<III", data, 0)
    if (magic, version, total) != (GLB_MAGIC, 2, len(data)):
        raise ValueError("invalid GLB header")
    jlen, jtype = struct.unpack_from("<II", data, 12)
    if jtype != JSON_CHUNK or 20+jlen+8 > len(data):
        raise ValueError("invalid JSON chunk")
    doc = json.loads(data[20:20+jlen].decode("utf-8").rstrip(" "))
    boff = 20+jlen
    blen, btype = struct.unpack_from("<II", data, boff)
    if btype != BIN_CHUNK or boff+8+blen != len(data):
        raise ValueError("invalid BIN chunk")
    if doc.get("buffers", [{}])[0].get("byteLength") > blen:
        raise ValueError("buffer exceeds BIN chunk")
    # Validate every accessor's declared element width and binary bounds.
    component_bytes = {5121:1,5123:2,5125:4,5126:4}
    element_width = {"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4,"MAT4":16}
    for accessor in doc.get("accessors", []):
        width = component_bytes[accessor["componentType"]] * element_width[accessor["type"]]
        view = doc["bufferViews"][accessor["bufferView"]]
        needed = accessor["count"] * width
        if accessor.get("byteOffset",0) + needed > view["byteLength"]:
            raise ValueError("accessor exceeds its bufferView")
    primitive = doc["meshes"][0]["primitives"][0]
    attrs = primitive["attributes"]
    for key in ("POSITION","NORMAL","JOINTS_0","WEIGHTS_0"):
        if key not in attrs:
            raise ValueError("missing skin vertex attribute: "+key)
    skin = doc["skins"][0]
    if len(skin["joints"]) < 1 or skin["inverseBindMatrices"] >= len(doc["accessors"]):
        raise ValueError("invalid skin definition")
    joint_nodes = set(skin["joints"])
    for channel in doc["animations"][0]["channels"]:
        if channel["target"]["node"] not in joint_nodes:
            raise ValueError("animation target is not a joint node")
    def accessor_array(index):
        a = doc["accessors"][index]
        view = doc["bufferViews"][a["bufferView"]]
        comp = {5121:np.dtype("u1"),5123:np.dtype("<u2"),
                5125:np.dtype("<u4"),5126:np.dtype("<f4")}[a["componentType"]]
        width = {"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4,"MAT4":16}[a["type"]]
        start = view.get("byteOffset",0) + a.get("byteOffset",0)
        raw = data[boff+8+start:boff+8+start+view["byteLength"]]
        return np.frombuffer(raw, dtype=comp).reshape(a["count"],width)
    ja = accessor_array(attrs["JOINTS_0"])
    wa = accessor_array(attrs["WEIGHTS_0"])
    if np.any(ja >= len(skin["joints"])) or not np.allclose(wa.sum(axis=1),1.0,atol=1e-5):
        raise ValueError("invalid joint indices or unnormalized weights")
    ibm = doc["accessors"][skin["inverseBindMatrices"]]
    if ibm["type"] != "MAT4" or ibm["count"] != len(skin["joints"]):
        raise ValueError("inverse bind matrix count/type mismatch")
    animation = doc["animations"][0]
    sampler = animation["samplers"][0]
    key_times = accessor_array(sampler["input"]).reshape(-1)
    quaternions = accessor_array(sampler["output"])
    if (quaternions.shape[1] != 4 or len(key_times) != len(quaternions) or
            np.any(np.diff(key_times) <= 0) or
            not np.allclose(np.linalg.norm(quaternions, axis=1), 1.0, atol=1e-5)):
        raise ValueError("invalid animation time or quaternion data")
    return {"valid":True,"glb_bytes":len(data),"joint_count":len(skin["joints"]),
            "skinned_vertices":int(ja.shape[0]),"animation_channels":len(animation["channels"]),
            "animation_keyframes":len(key_times),"attributes":sorted(attrs)}
