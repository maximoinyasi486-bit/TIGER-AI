import json, struct

groups = [[], []]
indices = [[], []]

def cube(mat, x, y, z, w, h, d):
    v = [
        (x-w/2,y,z-d/2),(x+w/2,y,z-d/2),
        (x+w/2,y+h,z-d/2),(x-w/2,y+h,z-d/2),
        (x-w/2,y,z+d/2),(x+w/2,y,z+d/2),
        (x+w/2,y+h,z+d/2),(x-w/2,y+h,z+d/2)
    ]
    faces = [
        (0,1,2),(0,2,3),(4,6,5),(4,7,6),
        (0,4,5),(0,5,1),(3,2,6),(3,6,7),
        (0,3,7),(0,7,4),(1,5,6),(1,6,2)
    ]
    base = len(groups[mat])
    groups[mat].extend(v)
    for f in faces:
        indices[mat].extend(base+i for i in f)

# Main tower
cube(0, 0, 0, 0, 20, 60, 20)

# Glass windows on front and back
for y in range(2, 59, 3):
    for x in range(-8, 9, 3):
        cube(1, x, y, -10.15, 2.0, 2.1, 0.3)
        cube(1, x, y, 10.15, 2.0, 2.1, 0.3)

# Side windows
for y in range(2, 59, 3):
    for z in range(-8, 9, 3):
        cube(1, -10.15, y, z, 0.3, 2.1, 2.0)
        cube(1, 10.15, y, z, 0.3, 2.1, 2.0)

# Balconies
for y in range(5, 60, 10):
    for x in (-6, 0, 6):
        cube(0, x, y, -11.2, 3.5, 0.35, 2.5)

# Entrance and rooftop
cube(0, 0, 0, -10.8, 7, 4, 1.0)
cube(0, 0, 60, 0, 12, 2, 12)

binary = bytearray()
views, accessors, primitives = [], [], []

def align():
    while len(binary) % 4:
        binary.append(0)

for mat in range(2):
    align()
    start = len(binary)
    for p in groups[mat]:
        binary.extend(struct.pack('<3f', *p))
    length = len(binary)-start
    views.append({
        "buffer":0,"byteOffset":start,
        "byteLength":length,"target":34962
    })
    xs,ys,zs = zip(*groups[mat])
    accessors.append({
        "bufferView":len(views)-1,"componentType":5126,
        "count":len(groups[mat]),"type":"VEC3",
        "min":[min(xs),min(ys),min(zs)],
        "max":[max(xs),max(ys),max(zs)]
    })
    pos_accessor = len(accessors)-1

    align()
    start = len(binary)
    for i in indices[mat]:
        binary.extend(struct.pack('<I',i))
    length = len(binary)-start
    views.append({
        "buffer":0,"byteOffset":start,
        "byteLength":length,"target":34963
    })
    accessors.append({
        "bufferView":len(views)-1,
        "componentType":5125,
        "count":len(indices[mat]),"type":"SCALAR"
    })
    index_accessor = len(accessors)-1

    primitives.append({
        "attributes":{"POSITION":pos_accessor},
        "indices":index_accessor,"material":mat
    })

doc = {
    "asset":{"version":"2.0","generator":"TIGER Offline Studio"},
    "scene":0,"scenes":[{"nodes":[0]}],
    "nodes":[{"mesh":0}],
    "meshes":[{"primitives":primitives}],
    "materials":[
        {"name":"Concrete","pbrMetallicRoughness":{
            "baseColorFactor":[0.35,0.42,0.50,1],
            "metallicFactor":0.25,"roughnessFactor":0.7}},
        {"name":"Blue Glass","pbrMetallicRoughness":{
            "baseColorFactor":[0.08,0.55,0.85,1],
            "metallicFactor":0.65,"roughnessFactor":0.15}}
    ],
    "buffers":[{"byteLength":len(binary)}],
    "bufferViews":views,"accessors":accessors
}

j=json.dumps(doc,separators=(',',':')).encode()
j+=b' '*((4-len(j)%4)%4)
while len(binary)%4:
    binary.append(0)

total=12+8+len(j)+8+len(binary)
with open("TIGER_Modern_Skyscraper.glb","wb") as f:
    f.write(struct.pack('<III',0x46546C67,2,total))
    f.write(struct.pack('<II',len(j),0x4E4F534A))
    f.write(j)
    f.write(struct.pack('<II',len(binary),0x004E4942))
    f.write(binary)

print("SUCCESS: TIGER_Modern_Skyscraper.glb")
print("20-floor procedural building created offline.")
print("Size:",total,"bytes")
