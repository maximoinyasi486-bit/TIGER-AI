"""Generate a first complete procedural sedan asset through TIGER V10.

Geometry is deliberately assembled from explicit 3D parts. The current V10
exporter applies one shared PBR material to this mesh; per-part material
assignment and photorealistic glass/paint remain future work.
"""
from __future__ import annotations
import numpy as np
from asset_pipeline_v10 import build_asset_bundle


class _Mesh:
    def __init__(self):
        self.vertices=[]
        self.indices=[]
        self.uv=[]

    def tri(self, a, b, c):
        base=len(self.vertices)
        self.vertices.extend((a,b,c))
        self.indices.extend((base,base+1,base+2))
        self.uv.extend(((0.,0.),(1.,0.),(1.,1.)))

    def quad(self, a,b,c,d):
        self.tri(a,b,c)
        self.tri(a,c,d)

    def box(self, center, size):
        x,y,z=center
        hx,hy,hz=(v/2 for v in size)
        p=[
            (x-hx,y-hy,z-hz),(x+hx,y-hy,z-hz),
            (x+hx,y+hy,z-hz),(x-hx,y+hy,z-hz),
            (x-hx,y-hy,z+hz),(x+hx,y-hy,z+hz),
            (x+hx,y+hy,z+hz),(x-hx,y+hy,z+hz)
        ]
        # Outward-facing faces, with independent triangle vertices.
        faces=((0,3,2,1),(4,5,6,7),(0,1,5,4),
               (3,7,6,2),(0,4,7,3),(1,2,6,5))
        for a,b,c,d in faces:
            self.quad(p[a],p[b],p[c],p[d])

    def wheel(self, center, radius, width, segments=32):
        cx,cy,cz=center
        x0,x1=cx-width/2,cx+width/2
        for i in range(segments):
            a=2*np.pi*i/segments
            b=2*np.pi*(i+1)/segments
            p0=(x0,cy+radius*np.cos(a),cz+radius*np.sin(a))
            p1=(x0,cy+radius*np.cos(b),cz+radius*np.sin(b))
            q0=(x1,cy+radius*np.cos(a),cz+radius*np.sin(a))
            q1=(x1,cy+radius*np.cos(b),cz+radius*np.sin(b))
            self.quad(p0,p1,q1,q0)
            self.tri((x0,cy,cz),p1,p0)
            self.tri((x1,cy,cz),q0,q1)

    def build(self):
        return {
            "name":"TIGER_V10_Sedan",
            "vertices":np.asarray(self.vertices,dtype=np.float32),
            "indices":np.asarray(self.indices,dtype=np.uint32),
            "uv":np.asarray(self.uv,dtype=np.float32),
            "material":0
        }


def make_sedan_mesh():
    m=_Mesh()
    # Lower chassis, sculpted body volumes, hood, trunk and cabin.
    m.box((0.0,0.66,0.0),(1.82,0.55,4.25))
    m.box((0.0,0.91,-1.40),(1.78,0.22,1.25))
    m.box((0.0,0.88,1.48),(1.76,0.20,0.95))
    m.box((0.0,1.25,-0.12),(1.48,0.78,2.12))
    m.box((0.0,1.67,-0.12),(1.40,0.12,1.85))
    # Front/rear bumpers, grille, headlights and tail lamps.
    m.box((0.0,0.53,-2.18),(1.86,0.20,0.16))
    m.box((0.0,0.53,2.18),(1.86,0.20,0.16))
    m.box((0.0,0.72,-2.145),(0.72,0.24,0.035))
    for side in (-1,1):
        m.box((side*0.62,0.83,-2.16),(0.38,0.17,0.07))
        m.box((side*0.65,0.86,2.15),(0.30,0.16,0.07))
        # Side mirrors and door handles.
        m.box((side*0.91,1.30,-0.78),(0.22,0.13,0.20))
        m.box((side*0.91,1.02,0.10),(0.035,0.045,0.24))
        # Four wheel arches are suggested by dark recessed wheel volumes.
        for z in (-1.32,1.32):
            m.wheel((side*0.91,0.43,z),0.39,0.25,40)
            # Raised rim face and hub, concentric with tyre.
            m.wheel((side*1.045,0.43,z),0.235,0.035,32)
            m.wheel((side*1.068,0.43,z),0.075,0.045,24)
            # Five visible lug details around each hub.
            for k in range(5):
                a=2*np.pi*k/5
                m.wheel((side*1.074,0.43+0.125*np.cos(a),
                         z+0.125*np.sin(a)),0.018,0.018,8)
    # Roof pillars and front/rear glass volumes, visibly separated geometry.
    for side in (-1,1):
        m.box((side*0.70,1.37,-0.94),(0.075,0.60,0.10))
        m.box((side*0.70,1.37,0.72),(0.075,0.60,0.10))
    m.box((0.0,1.38,-1.19),(1.20,0.48,0.055))
    m.box((0.0,1.38,0.95),(1.20,0.46,0.055))
    # Roof antenna and exhaust tips.
    m.box((0.0,1.76,0.48),(0.035,0.12,0.035))
    for side in (-1,1):
        m.wheel((side*0.48,0.28,2.18),0.055,0.12,12)
    return m.build()


def build_sedan(output_dir, texture_size=256, seed=73):
    mesh=make_sedan_mesh()
    return build_asset_bundle(
        mesh,output_dir,preset="painted_metal",texture_size=texture_size,
        seed=seed,lod_ratios=(1.0,0.5,0.25)
    )
