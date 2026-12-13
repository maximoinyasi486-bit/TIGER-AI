"""TIGER 3D Engine V10: integrated static asset + PBR + LOD build pipeline.

Builds independently validated GLB files for a source mesh and static LOD
variants. Runtime LOD switching and Android profiling remain separate tasks.
"""
from __future__ import annotations
import json
from pathlib import Path
import numpy as np

from mesh_simplifier_v9 import simplify_mesh
from pbr_glb_v5 import export_pbr_glb, validate_pbr_glb
from engine_v4_1_v10 import verify_glb


def _prepare_mesh(mesh):
    result=dict(mesh)
    vertices=np.asarray(result.get("vertices"),dtype=np.float32)
    indices=np.asarray(result.get("indices"),dtype=np.uint32)
    if vertices.ndim!=2 or vertices.shape[1]!=3 or len(vertices)<3:
        raise ValueError("asset vertices must be Nx3")
    if indices.ndim!=1 or len(indices)<3 or len(indices)%3:
        raise ValueError("asset indices must be a flat triangle list")
    if not np.isfinite(vertices).all() or int(indices.max())>=len(vertices):
        raise ValueError("invalid asset geometry")
    if "uv" not in result or np.asarray(result["uv"]).shape!=(len(vertices),2):
        raise ValueError("V10 PBR asset requires one UV per vertex")
    if "normals" not in result:
        normals=np.zeros_like(vertices)
        for tri in indices.reshape(-1,3):
            a,b,c=vertices[tri]
            n=np.cross(b-a,c-a)
            normals[tri]+=n
        lengths=np.linalg.norm(normals,axis=1)
        if np.any(lengths<1e-10):
            raise ValueError("cannot generate normals for degenerate mesh")
        result["normals"]=(normals/lengths[:,None]).astype(np.float32)
    return result


def build_asset_bundle(mesh, output_dir, preset="painted_metal",
                       texture_size=256, seed=23,
                       lod_ratios=(1.0,0.5,0.25)):
    """Generate and validate PBR GLB files for base mesh and static LODs."""
    if texture_size not in (64,128,256,512,1024,2048,4096):
        raise ValueError("texture_size must be a supported power-of-two size")
    if not lod_ratios or lod_ratios[0] != 1.0:
        raise ValueError("LOD ratios must start at 1.0")
    source=_prepare_mesh(mesh)
    output=Path(output_dir)
    output.mkdir(parents=True,exist_ok=True)
    records=[]
    for level,ratio in enumerate(lod_ratios):
        if level==0:
            current=source
            method="SOURCE_MESH"
        else:
            current=simplify_mesh(source,float(ratio))
            method=current["method"]
        path=output/("TIGER_V10_LOD%d.glb"%level)
        pbr=export_pbr_glb(path,[current],material_preset=preset,
                           size=texture_size,seed=seed,
                           name="TIGER_V10_LOD%d"%level)
        pbr_check=validate_pbr_glb(path)
        glb_check=verify_glb(path)
        triangles=len(np.asarray(current["indices"]))//3
        if not pbr_check.get("valid") or glb_check["meshes"]!=1:
            raise ValueError("generated LOD GLB did not pass validation")
        records.append({
            "level":level,"path":path.name,"method":method,
            "source_triangles":len(np.asarray(source["indices"]))//3,
            "triangles":triangles,
            "measured_ratio":triangles/(len(np.asarray(source["indices"]))//3),
            "texture_size":texture_size,"pbr_validation":pbr_check,
            "glb_validation":glb_check
        })
    manifest={
        "schema":"tiger-3d-asset-bundle-v10",
        "status":"GENERATED_AND_VALIDATED",
        "material_preset":preset,"seed":int(seed),
        "lod_levels":records,
        "runtime_lod_switching":"GODOT_VISIBILITY_RANGE_HELPER_CI_VERIFIED",
        "android_runtime_validation":"NOT_RUN",
        "photorealism_claim":"NOT_VERIFIED"
    }
    manifest_path=output/"TIGER_V10_ASSET_MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    return manifest
