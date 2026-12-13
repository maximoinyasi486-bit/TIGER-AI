"""TIGER 3D Engine V9: deterministic vertex-clustering mesh simplification.

This is an actual geometry reducer (not only a target-count planner). It is
best suited to static props/buildings; it does not preserve hard-edge seams,
UV seams, skin weights, or animation and must not be used on skinned meshes.
"""
from __future__ import annotations
import numpy as np


def _cluster_candidate(vertices, faces, cell_size, uv=None):
    v = np.asarray(vertices,dtype=np.float64)
    f = np.asarray(faces,dtype=np.int64).reshape(-1,3)
    origin = v.min(axis=0)
    keys = np.floor((v-origin)/cell_size).astype(np.int64)
    unique, inverse = np.unique(keys,axis=0,return_inverse=True)
    counts = np.bincount(inverse)
    out_v = np.zeros((len(unique),3),dtype=np.float64)
    np.add.at(out_v,inverse,v)
    out_v /= counts[:,None]
    mapped = inverse[f]
    keep = ((mapped[:,0]!=mapped[:,1]) &
            (mapped[:,1]!=mapped[:,2]) &
            (mapped[:,2]!=mapped[:,0]))
    mapped = mapped[keep]
    if len(mapped):
        canonical = np.sort(mapped,axis=1)
        _, first = np.unique(canonical,axis=0,return_index=True)
        mapped = mapped[np.sort(first)]
    if not len(mapped):
        return {"vertices":np.empty((0,3),dtype=np.float32),
                "indices":np.empty((0,),dtype=np.uint32)}
    used, compact = np.unique(mapped,return_inverse=True)
    mapped = compact.reshape(-1,3)
    out_v = out_v[used]
    out = {"vertices":out_v.astype(np.float32),
           "indices":mapped.astype(np.uint32).reshape(-1)}
    if uv is not None:
        source_uv=np.asarray(uv,dtype=np.float64)
        out_uv=np.zeros((len(unique),2),dtype=np.float64)
        np.add.at(out_uv,inverse,source_uv)
        out_uv/=counts[:,None]
        out["uv"]=out_uv[used].astype(np.float32)
    normals=np.zeros_like(out_v)
    for tri in mapped:
        a,b,c=out_v[tri]
        normal=np.cross(b-a,c-a)
        normals[tri]+=normal
    lengths=np.linalg.norm(normals,axis=1)
    if np.any(lengths<1e-12):
        raise ValueError("simplification produced isolated or degenerate vertices")
    normals/=lengths[:,None]
    out["normals"]=normals.astype(np.float32)
    return out


def simplify_mesh(mesh, target_ratio=0.5, max_iterations=40):
    """Reduce static triangle mesh by spatial clustering; return measured result."""
    if not 0 < target_ratio < 1:
        raise ValueError("target_ratio must be between zero and one")
    vertices=np.asarray(mesh.get("vertices"),dtype=np.float64)
    indices=np.asarray(mesh.get("indices"),dtype=np.int64)
    if vertices.ndim!=2 or vertices.shape[1]!=3 or len(vertices)<3:
        raise ValueError("vertices must be Nx3")
    if indices.ndim!=1 or len(indices)<3 or len(indices)%3:
        raise ValueError("indices must be a flat triangle list")
    if not np.isfinite(vertices).all() or np.any(indices<0) or np.any(indices>=len(vertices)):
        raise ValueError("invalid vertex or index data")
    if "uv" in mesh and np.asarray(mesh["uv"]).shape!=(len(vertices),2):
        raise ValueError("UV array must be Nx2")
    source_faces=indices.reshape(-1,3)
    source_count=len(source_faces)
    if source_count<2:
        raise ValueError("mesh needs at least two triangles")
    extent=float(np.max(np.ptp(vertices,axis=0)))
    if extent<=1e-12:
        raise ValueError("mesh has zero spatial extent")
    target=max(1,int(round(source_count*target_ratio)))
    low=max(extent*1e-7,1e-9)
    high=extent*2.0
    best=None
    best_error=float("inf")
    for _ in range(max_iterations):
        cell=(low+high)*0.5
        candidate=_cluster_candidate(vertices,source_faces,cell,mesh.get("uv"))
        count=len(candidate["indices"])//3
        if count>0:
            error=abs(count-target)
            if error<best_error:
                best,best_error=candidate,error
        if count>target:
            low=cell
        else:
            high=cell
    if best is None:
        raise ValueError("simplification collapsed all triangles")
    result=dict(best)
    result["name"]=mesh.get("name","TIGER_SimplifiedMesh")
    result["material"]=int(mesh.get("material",0))
    result["source_triangles"]=source_count
    result["target_triangles"]=target
    result["triangles"]=len(result["indices"])//3
    result["achieved_ratio"]=result["triangles"]/source_count
    result["method"]="VERTEX_CLUSTERING_STATIC_MESH"
    return result
