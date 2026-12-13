import struct, json

# Create a simple modern building mesh
vertices = [
(-10,0,-10),(10,0,-10),(10,30,-10),(-10,30,-10),
(-10,0,10),(10,0,10),(10,30,10),(-10,30,10)
]
faces = [
(0,1,2),(0,2,3),(4,6,5),(4,7,6),
(0,4,5),(0,5,1),(3,2,6),(3,6,7),
(0,3,7),(0,7,4),(1,5,6),(1,6,2)
]
binary = b''.join(struct.pack('<3f',*v) for v in vertices)
offset = len(binary)
binary += b''.join(struct.pack('<3H',*f) for f in faces)
binary += b'\0' * ((4-len(binary)%4)%4)

doc = {
"asset":{"version":"2.0","generator":"TIGER OFFLINE 3D"},
"scene":0,"scenes":[{"nodes":[0]}],
"nodes":[{"mesh":0}],
"meshes":[{"primitives":[{"attributes":{"POSITION":0},"indices":1,"material":0}]}],
"materials":[{"pbrMetallicRoughness":{"baseColorFactor":[0.25,0.55,0.8,1],"metallicFactor":0.3,"roughnessFactor":0.35}}],
"buffers":[{"byteLength":len(binary)}],
"bufferViews":[
{"buffer":0,"byteOffset":0,"byteLength":offset,"target":34962},
{"buffer":0,"byteOffset":offset,"byteLength":72,"target":34963}],
"accessors":[
{"bufferView":0,"componentType":5126,"count":8,"type":"VEC3","min":[-10,0,-10],"max":[10,30,10]},
{"bufferView":1,"componentType":5123,"count":36,"type":"SCALAR"}]
}
j=json.dumps(doc,separators=(',',':')).encode()
j+=b' '*((4-len(j)%4)%4)
binary+=b'\0'*((4-len(binary)%4)%4)
total=12+8+len(j)+8+len(binary)
with open("Modern_Building.glb","wb") as f:
 f.write(struct.pack('<III',0x46546C67,2,total))
 f.write(struct.pack('<II',len(j),0x4E4F534A)+j)
 f.write(struct.pack('<II',len(binary),0x004E4942)+binary)
print("SUCCESS: Modern_Building.glb created offline")
