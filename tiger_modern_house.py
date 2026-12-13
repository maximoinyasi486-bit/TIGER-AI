import json, struct, os, math

OUT = "TIGER_Modern_Luxury_House_V2.glb"

materials = [
    ("Warm Concrete", [0.78, 0.75, 0.68, 1], 0.0, 0.85),
    ("White Walls", [0.92, 0.91, 0.86, 1], 0.0, 0.8),
    ("Dark Metal", [0.075, 0.09, 0.11, 1], 0.7, 0.35),
    ("Blue Reflective Glass", [0.12, 0.42, 0.58, 0.72], 0.35, 0.18),
    ("Natural Wood", [0.35, 0.16, 0.075, 1], 0.0, 0.65),
    ("Roof Material", [0.19, 0.22, 0.24, 1], 0.15, 0.75),
    ("Solar Panels", [0.025, 0.07, 0.13, 1], 0.65, 0.2),
    ("Green Garden", [0.12, 0.30, 0.12, 1], 0.0, 1.0),
    ("Stone Paving", [0.42, 0.43, 0.40, 1], 0.0, 0.9),
    ("Water Tank", [0.68, 0.72, 0.73, 1], 0.1, 0.65),
]
geo = [[[], []] for _ in materials]

def box(mat, center, size):
    cx,cy,cz = center
    sx,sy,sz = [v/2 for v in size]
    x0,x1 = cx-sx,cx+sx
    y0,y1 = cy-sy,cy+sy
    z0,z1 = cz-sz,cz+sz

    faces = [
        [(x0,y0,z0),(x0,y1,z0),(x1,y1,z0),(x1,y0,z0)],
        [(x1,y0,z1),(x1,y1,z1),(x0,y1,z1),(x0,y0,z1)],
        [(x0,y0,z1),(x0,y1,z1),(x0,y1,z0),(x0,y0,z0)],
        [(x1,y0,z0),(x1,y1,z0),(x1,y1,z1),(x1,y0,z1)],
        [(x0,y1,z0),(x0,y1,z1),(x1,y1,z1),(x1,y1,z0)],
        [(x0,y0,z1),(x0,y0,z0),(x1,y0,z0),(x1,y0,z1)]
    ]
    p,idx = geo[mat]
    for face in faces:
        start = len(p)//3
        for v in face:
            p.extend(v)
        idx.extend([start,start+1,start+2,start,start+2,start+3])

def window_front(x, y, w, h):
    # Glass, dark frame and crossbars on the front facade
    box(3,(x,y,-5.075),(w,h,0.10))
    t=0.10
    box(2,(x-w/2-t/2,y,-5.16),(t,h+0.16,0.12))
    box(2,(x+w/2+t/2,y,-5.16),(t,h+0.16,0.12))
    box(2,(x,y-h/2-t/2,-5.16),(w+0.2,t,0.12))
    box(2,(x,y+h/2+t/2,-5.16),(w+0.2,t,0.12))
    box(2,(x,y,-5.18),(0.055,h,0.13))

# Main two-storey structure
box(0,(0,1.75,0),(10,3.3,10))
box(1,(0,5.0,0),(9.7,3.2,9.7))

# Ground floor front facade
window_front(-2.1,2.05,2.25,1.75)
window_front(2.0,2.05,2.6,1.75)

# Main entrance and wooden door
box(2,(0,1.25,-5.13),(1.5,2.5,0.16))
box(4,(0,1.25,-5.24),(1.25,2.3,0.08))
box(2,(0.43,1.25,-5.31),(0.07,0.07,0.07))
box(0,(0,2.65,-5.2),(1.9,0.18,0.35))

# Upper floor windows
window_front(-2.4,5.05,2.3,1.9)
window_front(1.9,5.05,2.5,1.9)

# Balcony slab and glass/metal railings
box(0,(2.0,3.55,-5.85),(4.3,0.25,1.65))
box(2,(2.0,4.15,-6.58),(4.3,0.09,0.10))
for x in [-0.05,0.5,1.05,1.6,2.15,2.7,3.25,3.8]:
    box(2,(x,3.95,-6.58),(0.055,0.48,0.07))

# Garage on left side
box(2,(-3.45,1.35,-5.14),(2.6,2.55,0.18))
for y in [0.3,0.55,0.8,1.05,1.3,1.55,1.8,2.05,2.3]:
    box(5,(-3.45,y,-5.25),(2.45,0.035,0.06))

# Roof slab and parapet
box(5,(0,6.72,0),(10.3,0.35,10.3))
box(1,(0,7.12,-4.95),(10.3,0.55,0.22))
box(1,(0,7.12,4.95),(10.3,0.55,0.22))
box(1,(-5,7.12,0),(0.22,0.55,10))
box(1,(5,7.12,0),(0.22,0.55,10))

# Rooftop solar panels, visible from aerial view
for x in [-3.2,-1.1,1.0]:
    box(2,(x,7.13,1.0),(1.75,0.12,2.8))
    box(6,(x,7.22,1.0),(1.58,0.07,2.62))
    for z in [-0.0,0.7,1.4,2.0]:
        box(2,(x,7.265,z),(1.58,0.018,0.025))

# Rooftop water tank and support
box(2,(3.2,7.18,2.7),(1.5,0.16,1.5))
box(9,(3.2,7.8,2.7),(1.25,1.1,1.25))
box(2,(3.2,8.38,2.7),(1.3,0.08,1.3))
box(2,(3.2,7.8,2.05),(0.12,0.35,0.12))

# Rooftop ventilation / AC equipment
for x,z in [(-3.6,3.2),(0.5,3.5)]:
    box(2,(x,7.3,z),(1.25,0.45,0.9))
    box(5,(x,7.55,z),(0.85,0.08,0.65))

# Skylight
box(2,(-3.7,7.15,-2.7),(1.8,0.12,1.5))
box(3,(-3.7,7.23,-2.7),(1.6,0.08,1.3))

# Side windows on both sides
for z in [-2.8,0.0,2.8]:
    box(2,(5.06,2.0,z),(0.12,1.65,1.7))
    box(3,(5.13,2.0,z),(0.10,1.45,1.5))
    box(2,(-5.06,2.0,z),(0.12,1.65,1.7))
    box(3,(-5.13,2.0,z),(0.10,1.45,1.5))

# Entrance stairs
for i in range(5):
    box(8,(0,0.12+i*0.13,-6.0-i*0.35),(2.3,0.24,0.7))

# Front parking and driveway
box(8,(-3.4,-0.04,-8.0),(5.0,0.12,5.0))
box(8,(0,-0.04,-10.0),(2.4,0.12,3.0))

# Garden beds around the house
box(7,(-7,-0.02,-3),(2.0,0.18,8.0))
box(7,(7,-0.02,-3),(2.0,0.18,8.0))
box(7,(-6,-0.02,5),(7.0,0.18,1.5))
box(7,(6,-0.02,5),(7.0,0.18,1.5))

# Outdoor boundary walls and entrance pillars
box(0,(-8,0.65,-8),(0.25,1.3,8))
box(0,(8,0.65,-8),(0.25,1.3,8))
for x in [-8,8]:
    box(2,(x,1.45,-8),(0.45,0.25,0.45))

# Base ground
box(8,(0,-0.25,0),(20,0.3,22))

# Build GLB buffers and material primitives
binary = bytearray()
buffer_views = []
accessors = []
primitives = []

def align4():
    while len(binary)%4:
        binary.append(0)

for mi,(positions,indices) in enumerate(geo):
    if not indices:
        continue

    align4()
    pos_offset=len(binary)
    for v in positions:
        binary.extend(struct.pack("<f",v))
    pos_length=len(binary)-pos_offset

    align4()
    idx_offset=len(binary)
    for v in indices:
        binary.extend(struct.pack("<I",v))
    idx_length=len(binary)-idx_offset

    p=[positions[i:i+3] for i in range(0,len(positions),3)]
    mins=[min(v[a] for v in p) for a in range(3)]
    maxs=[max(v[a] for v in p) for a in range(3)]

    pv=len(buffer_views)
    buffer_views.append({"buffer":0,"byteOffset":pos_offset,
                         "byteLength":pos_length,"target":34962})
    pi=len(buffer_views)
    buffer_views.append({"buffer":0,"byteOffset":idx_offset,
                         "byteLength":idx_length,"target":34963})

    pa=len(accessors)
    accessors.append({"bufferView":pv,"componentType":5126,
                      "count":len(positions)//3,"type":"VEC3",
                      "min":mins,"max":maxs})
    ia=len(accessors)
    accessors.append({"bufferView":pi,"componentType":5125,
                      "count":len(indices),"type":"SCALAR",
                      "min":[min(indices)],"max":[max(indices)]})

    primitives.append({"attributes":{"POSITION":pa},
                       "indices":ia,"material":mi})

gltf = {
 "asset":{"version":"2.0","generator":"TIGER Offline House Generator"},
 "scene":0,"scenes":[{"nodes":[0]}],
 "nodes":[{"mesh":0,"name":"TIGER Modern Luxury House"}],
 "meshes":[{"name":"Modern Luxury House","primitives":primitives}],
 "materials":[
  {"name":n,"pbrMetallicRoughness":{
   "baseColorFactor":c,"metallicFactor":m,"roughnessFactor":r},
   "doubleSided":True}
  for n,c,m,r in materials
 ],
 "buffers":[{"byteLength":len(binary)}],
 "bufferViews":buffer_views,
 "accessors":accessors
}

js=json.dumps(gltf,separators=(",",":")).encode()
while len(js)%4:
    js+=b" "
while len(binary)%4:
    binary.append(0)

total=12+8+len(js)+8+len(binary)
with open(OUT,"wb") as f:
    f.write(struct.pack("<III",0x46546C67,2,total))
    f.write(struct.pack("<II",len(js),0x4E4F534A))
    f.write(js)
    f.write(struct.pack("<II",len(binary),0x004E4942))
    f.write(binary)

print("SUCCESS:",OUT)
print("SIZE:",os.path.getsize(OUT),"bytes")
print("MATERIALS:",len(materials))
print("MESH PRIMITIVES:",len(primitives))
print("ROOFTOP:", "solar panels, water tank, AC units, skylight")
