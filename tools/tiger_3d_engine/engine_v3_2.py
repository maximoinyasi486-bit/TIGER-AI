import json
import struct
from pathlib import Path
import numpy as np


class Tiger3DEngineV3:
    VERSION = "TIGER 3D ENGINE V3.2"

    def __init__(self):
        self.binary = bytearray()
        self.views = []
        self.accessors = []

    def add_data(self, data, target=None):
        while len(self.binary) % 4:
            self.binary.append(0)

        offset = len(self.binary)
        raw = bytes(data)
        self.binary.extend(raw)

        view = {
            "buffer": 0,
            "byteOffset": offset,
            "byteLength": len(raw)
        }
        if target is not None:
            view["target"] = target

        self.views.append(view)
        return len(self.views) - 1

    def add_accessor(self, array, component, kind, target=None,
                     bounds=False):
        array = np.ascontiguousarray(array)
        view = self.add_data(array.tobytes(), target)

        accessor = {
            "bufferView": view,
            "componentType": component,
            "count": len(array),
            "type": kind
        }

        if bounds and len(array):
            if kind == "SCALAR":
                accessor["min"] = float(array.min())
                accessor["max"] = float(array.max())
            else:
                accessor["min"] = array.min(axis=0).tolist()
                accessor["max"] = array.max(axis=0).tolist()

        self.accessors.append(accessor)
        return len(self.accessors) - 1

    def export(self, path, meshes, materials,
               textures=None, animations=None):
        self.binary = bytearray()
        self.views = []
        self.accessors = []

        textures = textures or []
        animations = animations or []

        gltf_meshes = []
        nodes = []
        images = []
        gltf_textures = []

        # Embed PNG/JPEG textures inside GLB.
        for item in textures:
            mime = item.get("mimeType", "image/png")
            if mime not in ("image/png", "image/jpeg"):
                raise ValueError("Unsupported texture format")

            image_bytes = item["data"]
            view = self.add_data(image_bytes)

            images.append({
                "name": item.get("name", "TIGER_Texture"),
                "bufferView": view,
                "mimeType": mime
            })

            gltf_textures.append({
                "source": len(images) - 1
            })

        # Build mesh primitives.
        for mesh in meshes:
            v = np.asarray(mesh["vertices"], dtype="<f4")
            n = np.asarray(mesh["normals"], dtype="<f4")
            idx = np.asarray(mesh["indices"], dtype="<u4")

            if v.ndim != 2 or v.shape[1] != 3:
                raise ValueError("POSITION must be Nx3")
            if n.shape != v.shape:
                raise ValueError("NORMAL must match POSITION")
            if not np.isfinite(v).all() or not np.isfinite(n).all():
                raise ValueError("Non-finite vertex data")
            if idx.ndim != 1 or not len(idx) or len(idx) % 3:
                raise ValueError("Indices must be triangles")
            if int(idx.max()) >= len(v):
                raise ValueError("Index outside vertex range")

            attrs = {
                "POSITION": self.add_accessor(
                    v, 5126, "VEC3", 34962, True
                ),
                "NORMAL": self.add_accessor(
                    n, 5126, "VEC3", 34962
                )
            }

            if "uv" in mesh:
                uv = np.asarray(mesh["uv"], dtype="<f4")
                if uv.shape != (len(v), 2):
                    raise ValueError("UV must be Nx2")
                if not np.isfinite(uv).all():
                    raise ValueError("Invalid UV values")
                attrs["TEXCOORD_0"] = self.add_accessor(
                    uv, 5126, "VEC2", 34962
                )

            index_accessor = self.add_accessor(
                idx, 5125, "SCALAR", 34963
            )

            mat = int(mesh.get("material", 0))
            if mat < 0 or mat >= len(materials):
                raise ValueError("Invalid material index")

            gltf_meshes.append({
                "name": mesh.get("name", "TIGER_Mesh"),
                "primitives": [{
                    "attributes": attrs,
                    "indices": index_accessor,
                    "material": mat,
                    "mode": 4
                }]
            })

            node = {
                "name": mesh.get("name", "TIGER_Node"),
                "mesh": len(gltf_meshes) - 1
            }

            for key in ("translation", "rotation", "scale"):
                if key in mesh:
                    node[key] = mesh[key]

            nodes.append(node)

        # Build animation tracks.
        gltf_animations = []

        for animation in animations:
            samplers = []
            channels = []

            for track in animation["tracks"]:
                node_index = int(track["node"])
                target_path = track["path"]

                if not 0 <= node_index < len(nodes):
                    raise ValueError("Animation node out of range")
                if target_path not in ("translation", "rotation", "scale"):
                    raise ValueError("Unsupported animation path")

                times = np.asarray(
                    track["times"], dtype="<f4"
                ).reshape(-1, 1)

                values = np.asarray(track["values"], dtype="<f4")

                expected = 4 if target_path == "rotation" else 3
                if values.shape != (len(times), expected):
                    raise ValueError("Invalid animation value shape")
                if len(times) < 2 or np.any(np.diff(times[:, 0]) <= 0):
                    raise ValueError("Animation times must increase")
                if not np.isfinite(values).all():
                    raise ValueError("Invalid animation values")
                if np.any(times < 0):
                    raise ValueError("Animation times cannot be negative")

                interpolation = track.get("interpolation", "LINEAR")
                if interpolation not in ("LINEAR", "STEP"):
                    raise ValueError("Only LINEAR and STEP are supported")

                if target_path == "rotation":
                    lengths = np.linalg.norm(values, axis=1)
                    if np.any(lengths < 1e-8):
                        raise ValueError("Invalid zero-length quaternion")
                    values = values / lengths[:, None]

                input_accessor = self.add_accessor(
                    times, 5126, "SCALAR", bounds=True
                )
                output_accessor = self.add_accessor(
                    values, 5126,
                    "VEC4" if expected == 4 else "VEC3"
                )

                sampler_index = len(samplers)
                samplers.append({
                    "input": input_accessor,
                    "output": output_accessor,
                    "interpolation": interpolation
                })

                channels.append({
                    "sampler": sampler_index,
                    "target": {
                        "node": node_index,
                        "path": target_path
                    }
                })

            gltf_animations.append({
                "name": animation.get("name", "TIGER_Animation"),
                "samplers": samplers,
                "channels": channels
            })

        # Validate glTF material texture references.
        gltf_materials = materials
        if not isinstance(gltf_materials, list):
            raise ValueError("Materials must be a list")

        texture_slots = (
            ("pbrMetallicRoughness", "baseColorTexture"),
            ("pbrMetallicRoughness", "metallicRoughnessTexture"),
            (None, "normalTexture"),
            (None, "occlusionTexture"),
            (None, "emissiveTexture")
        )

        for material in gltf_materials:
            if not isinstance(material, dict):
                raise ValueError("Each material must be an object")

            for parent_key, slot_key in texture_slots:
                parent = material if parent_key is None else material.get(parent_key, {})
                if not isinstance(parent, dict):
                    raise ValueError("Invalid material PBR section")

                info = parent.get(slot_key)
                if info is None:
                    continue
                if not isinstance(info, dict):
                    raise ValueError("Invalid texture reference")
                texture_index = info.get("index")
                if not isinstance(texture_index, int):
                    raise ValueError("Texture reference needs an integer index")
                if not 0 <= texture_index < len(gltf_textures):
                    raise ValueError("Material texture index out of range")
                if info.get("texCoord", 0) != 0:
                    raise ValueError("Only TEXCOORD_0 is supported")

        document = {
            "asset": {
                "version": "2.0",
                "generator": self.VERSION
            },
            "scene": 0,
            "scenes": [{"nodes": list(range(len(nodes)))}],
            "nodes": nodes,
            "meshes": gltf_meshes,
            "materials": gltf_materials,
            "buffers": [{"byteLength": len(self.binary)}],
            "bufferViews": self.views,
            "accessors": self.accessors
        }

        if images:
            document["images"] = images
            document["textures"] = gltf_textures
            document["samplers"] = [{
                "magFilter": 9729,
                "minFilter": 9987,
                "wrapS": 10497,
                "wrapT": 10497
            }]
            for texture in document["textures"]:
                texture["sampler"] = 0

        if gltf_animations:
            document["animations"] = gltf_animations

        js = json.dumps(
            document, separators=(",", ":")
        ).encode("utf-8")
        js += b" " * ((4 - len(js) % 4) % 4)

        while len(self.binary) % 4:
            self.binary.append(0)

        binary = bytes(self.binary)
        total = 12 + 8 + len(js) + 8 + len(binary)

        glb = (
            struct.pack("<III", 0x46546C67, 2, total)
            + struct.pack("<II", len(js), 0x4E4F534A)
            + js
            + struct.pack("<II", len(binary), 0x004E4942)
            + binary
        )

        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(glb)
        return len(glb)


if __name__ == "__main__":
    print("ENGINE:", Tiger3DEngineV3.VERSION)
    print("UV SUPPORT: READY")
    print("EMBEDDED TEXTURES: READY")
    print("PBR MATERIAL SUPPORT: READY")
    print("ANIMATION TRACK SUPPORT: READY")
    print("GLB 2.0 EXPORTER: READY")

