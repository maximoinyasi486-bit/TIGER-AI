"""V5 end-to-end PBR material -> embedded GLB integration."""
from __future__ import annotations
import json
import struct
from pathlib import Path
import numpy as np
from pbr_texture_v5 import generate_pbr_maps, metallic_roughness_image
from engine_v3_2 import Tiger3DEngineV3


def build_gltf_material(maps, name="TIGER_PBR", emissive_strength=0.0):
    required = ("albedo", "normal", "roughness", "metallic", "ao", "emissive")
    if any(k not in maps for k in required):
        raise ValueError("six PBR maps are required")
    packed = metallic_roughness_image(maps)
    import io
    def png(image):
        buf = io.BytesIO()
        image.save(buf, format="PNG", optimize=True)
        return buf.getvalue()
    # glTF metallicRoughness uses G=roughness, B=metallic.
    payloads = [
        {"name": name+"_ALBEDO", "mimeType":"image/png", "data":png(maps["albedo"])},
        {"name": name+"_NORMAL", "mimeType":"image/png", "data":png(maps["normal"])},
        {"name": name+"_METALLIC_ROUGHNESS", "mimeType":"image/png", "data":png(packed)},
        {"name": name+"_AO", "mimeType":"image/png", "data":png(maps["ao"])},
        {"name": name+"_EMISSIVE", "mimeType":"image/png", "data":png(maps["emissive"])},
    ]
    material = {
        "name": name,
        "pbrMetallicRoughness": {
            "baseColorTexture":{"index":0},
            "metallicRoughnessTexture":{"index":2},
            "metallicFactor":1.0,
            "roughnessFactor":1.0
        },
        "normalTexture":{"index":1, "scale":1.0},
        "occlusionTexture":{"index":3, "strength":1.0},
        "emissiveTexture":{"index":4},
        "emissiveFactor":[float(emissive_strength)]*3
    }
    return material, payloads


def export_pbr_glb(path, meshes, material_preset="painted_metal",
                   size=256, seed=7, name="TIGER_PBR"):
    maps = generate_pbr_maps(material_preset, size=size, seed=seed)
    emissive = 1.0 if material_preset == "emissive" else 0.0
    material, textures = build_gltf_material(maps, name, emissive)
    # Caller meshes may omit material index; this export contains one material.
    normalized = []
    for source in meshes:
        mesh = dict(source)
        mesh["material"] = 0
        normalized.append(mesh)
    byte_count = Tiger3DEngineV3().export(
        path, normalized, [material], textures=textures
    )
    return {"path":str(path), "bytes":byte_count,
            "material":material_preset, "texture_count":len(textures),
            "texture_size":list(maps["albedo"].size)}


def validate_pbr_glb(path):
    data = Path(path).read_bytes()
    if len(data) < 28:
        raise ValueError("GLB too small")
    magic, version, total = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67 or version != 2 or total != len(data):
        raise ValueError("invalid GLB header")
    json_len, json_type = struct.unpack_from("<II", data, 12)
    if json_type != 0x4E4F534A:
        raise ValueError("missing JSON chunk")
    doc = json.loads(data[20:20+json_len].decode("utf-8").rstrip(" \\t\\r\\n"))
    if len(doc.get("images", [])) != 5 or len(doc.get("textures", [])) != 5:
        raise ValueError("expected five embedded PBR images/textures")
    mat = doc["materials"][0]
    refs = [
        mat["pbrMetallicRoughness"]["baseColorTexture"]["index"],
        mat["pbrMetallicRoughness"]["metallicRoughnessTexture"]["index"],
        mat["normalTexture"]["index"],
        mat["occlusionTexture"]["index"],
        mat["emissiveTexture"]["index"],
    ]
    if refs != [0,2,1,3,4]:
        raise ValueError("incorrect PBR texture slot mapping")
    for image in doc["images"]:
        if "bufferView" not in image or image.get("mimeType") != "image/png":
            raise ValueError("image is not embedded PNG")
    return {"valid":True, "images":len(doc["images"]), "textures":len(doc["textures"]),
            "material":mat["name"], "glb_bytes":len(data)}
