"""TIGER 3D ENGINE V5: deterministic procedural PBR texture generation.

Generates PNG maps for glTF 2.0 materials using Pillow and NumPy only.
2K is the recommended default on memory-constrained devices; 4K is optional.
This is procedural material authoring, not scanned/photographic texture capture.
"""
from __future__ import annotations

import io
from pathlib import Path
import numpy as np
from PIL import Image, ImageFilter

PRESETS = {
    "painted_metal": {"base": (92, 104, 118), "roughness": 72, "metallic": 210, "bump": 12, "emissive": 0},
    "steel":         {"base": (105, 112, 120), "roughness": 105, "metallic": 235, "bump": 22, "emissive": 0},
    "asphalt":       {"base": (50,50,50), "roughness": 220, "metallic": 0, "bump": 34, "emissive": 0},
    "concrete":      {"base": (142, 139, 130), "roughness": 235, "metallic": 0, "bump": 28, "emissive": 0},
    "rubber":        {"base": (30,30,30), "roughness": 190, "metallic": 0, "bump": 42, "emissive": 0},
    "emissive":      {"base": (32, 34, 38), "roughness": 100, "metallic": 0, "bump": 4, "emissive": 255},
}

def _size(size):
    if isinstance(size, int):
        size = (size, size)
    if len(size) != 2:
        raise ValueError("size must be an integer or (width, height)")
    w, h = map(int, size)
    if not (16 <= w <= 4096 and 16 <= h <= 4096):
        raise ValueError("texture dimensions must be between 16 and 4096")
    return w, h


def _gray(value, size):
    return Image.new("L", size, int(np.clip(value, 0, 255)))


def generate_pbr_maps(material="painted_metal", size=2048, seed=7, output_dir=None):
    """Return named PIL images: albedo, normal, roughness, metallic, ao, emissive."""
    if material not in PRESETS:
        raise ValueError("unknown material preset: " + str(material))
    w, h = _size(size)
    cfg = PRESETS[material]
    rng = np.random.default_rng(int(seed))
    # Generate one compact noise field; blur at multiple scales for natural variation.
    noise = rng.integers(0, 256, (h, w), dtype=np.uint8)
    grain = Image.fromarray(noise, "L")
    broad = grain.filter(ImageFilter.GaussianBlur(max(1, min(w, h) / 90)))
    fine = grain.filter(ImageFilter.GaussianBlur(0.6))
    broad_a = np.asarray(broad, dtype=np.int16)
    fine_a = np.asarray(fine, dtype=np.int16)
    variation = ((broad_a - 128) * 0.22 + (fine_a - 128) * 0.12).astype(np.int16)
    base = np.asarray(cfg["base"], dtype=np.int16)
    rgb = np.clip(base[None, None, :] + variation[:, :, None], 0, 255).astype(np.uint8)
    albedo = Image.fromarray(rgb, "RGB")

    # Height-derived tangent-space normal map. Pillow filters avoid large float arrays.
    height = Image.fromarray(np.clip(128 + variation * 2, 0, 255).astype(np.uint8), "L")
    gx = height.filter(ImageFilter.Kernel((3, 3), [-1, 0, 1, -2, 0, 2, -1, 0, 1], scale=8, offset=128))
    gy = height.filter(ImageFilter.Kernel((3, 3), [-1, -2, -1, 0, 0, 0, 1, 2, 1], scale=8, offset=128))
    nx = np.asarray(gx, dtype=np.uint8)
    ny = np.asarray(gy, dtype=np.uint8)
    nz = np.full((h, w), 245, dtype=np.uint8)
    normal = Image.merge("RGB", (Image.fromarray(nx), Image.fromarray(ny), Image.fromarray(nz)))

    rough_noise = np.asarray(fine, dtype=np.int16)
    rough = np.clip(cfg["roughness"] + ((rough_noise - 128) // 12), 0, 255).astype(np.uint8)
    metallic = np.clip(cfg["metallic"] + ((rough_noise - 128) // 24), 0, 255).astype(np.uint8)
    # glTF metallicRoughness texture convention: G=roughness, B=metallic.
    roughness = Image.fromarray(rough, "L")
    metallic_map = Image.fromarray(metallic, "L")
    ao_source = np.asarray(broad, dtype=np.int16)
    ao = np.clip(238 - np.abs(ao_source - 128) // 5, 0, 255).astype(np.uint8)
    ao_map = Image.fromarray(ao, "L")
    emissive_level = int(cfg["emissive"])
    emissive = Image.new("RGB", (w, h), (emissive_level,) * 3)

    maps = {"albedo": albedo, "normal": normal, "roughness": roughness,
            "metallic": metallic_map, "ao": ao_map, "emissive": emissive}
    if output_dir is not None:
        root = Path(output_dir)
        root.mkdir(parents=True, exist_ok=True)
        for name, image in maps.items():
            image.save(root / (material + "_" + name + ".png"), format="PNG", optimize=True)
    return maps


def gltf_texture_payloads(maps, prefix="TIGER"):
    """Convert generated maps into embedded-image payloads for the V3.2 GLB exporter."""
    required = ("albedo", "normal", "roughness", "metallic", "ao", "emissive")
    if any(k not in maps or not isinstance(maps[k], Image.Image) for k in required):
        raise ValueError("all six PBR maps are required")
    payloads = []
    for name in required:
        buf = io.BytesIO()
        maps[name].save(buf, format="PNG", optimize=True)
        payloads.append({"name": prefix + "_" + name.upper(),
                         "mimeType": "image/png", "data": buf.getvalue()})
    return payloads


def metallic_roughness_image(maps):
    """Pack glTF metallic-roughness channels (G=roughness, B=metallic)."""
    if "roughness" not in maps or "metallic" not in maps:
        raise ValueError("roughness and metallic maps are required")
    r = maps["roughness"].convert("L")
    m = maps["metallic"].convert("L")
    if r.size != m.size:
        raise ValueError("roughness and metallic dimensions must match")
    zero = Image.new("L", r.size, 0)
    return Image.merge("RGB", (zero, r, m))


def save_metallic_roughness(maps, path):
    packed = metallic_roughness_image(maps)
    packed.save(path, format="PNG", optimize=True)
    return path
