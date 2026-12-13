import json,struct,os,math

M=[
("Red Paint",[0.65,0.025,0.015,1],0.3,0.3),
("Chassis",[0.04,0.05,0.06,1],0.5,0.6),
("Rubber",[0.012,0.014,0.016,1],0,0.95),
("Steel",[0.48,0.51,0.53,1],0.8,0.3),
("Glass",[0.06,0.23,0.34,1],0.3,0.15),
("Cargo",[0.78,0.80,0.78,1],0.2,0.65),
("Lights",[1,0.75,0.25,1],0,0.25)
]
G=[[[],[]] for _ in M]

def box(m,c,s):
 x,y,z=c;a,b,d=[v/2 for v in s]
 x0,x1=x-a,x+a;y0,y1=y-b,y+b;z0,z1=z-d,z+d
 F=[
 [(x0,y0,z0),(x0,y1,z0),(x1,y1,z0),(x1,y0,z0)],
 [(x1,y0,z1),(x1,y1,z1),(x0,y1,z1),(x0,y0,z1)],
 [(x0,y0,z1),(x0,y1,z1),(x0,y1,z0),(x0,y0,z0)],
 [(x1,y0,z0),(x1,y1,z0),(x1,y1,z1),(x1,y0,z1)],
 [(x0,y1,z0),(x0,y1,z1),(x1,y1,z1),(x1,y1,z0)],
 [(x0,y0,z1),(x0,y0,z0),(x1,y0,z0),(x1,y0,z1)]]
 p,I=G[m]
 for f in F:
  n=len(p)//3
  for v in f:p.extend(v)
  I.extend([n,n+1,n+2,n,n+2,n+3])

def wheel(x,y,z):
 # 24-sided tire oriented along X
 p,I=G[2];n=len(p)//3;N=24;r=.48;depth=.34
 for xx in [x-depth/2,x+depth/2]:
  for i in range(N):
   a=2*math.pi*i/N
   p.extend([xx,y+r*math.cos(a),z+r*math.sin(a)])
 for i in range(N):
  j=(i+1)%N
  I.extend([n+i,n+j,n+N+j,n+i,n+N+j,n+N+i])
 # metal rim
 box(3,(x+depth/2+0.035,y,z),(0.08,0.55,0.55))
 box(1,(x+depth/2+0.09,y,z),(0.06,0.17,0.17))

# Long chassis
box(1,(0,0.95,0),(1.8,0.28,7.6))
for x in [-0.78,0.78]:
 box(1,(x,1.0,0),(0.13,0.35,7.8))

# Cargo container
box(5,(0,2.55,1.35),(2.5,2.65,4.7))
box(3,(0,3.91,1.35),(2.55,0.12,4.8))
# Side ribs
for x in [-1.27,1.27]:
 for y in [1.45,1.8,2.15,2.5,2.85,3.2,3.55]:
  box(3,(x,y,1.35),(0.05,0.045,4.5))

# Rear double cargo doors
box(1,(0,2.55,3.75),(2.25,2.45,0.08))
for x in [-0.5,0.5]:
 box(5,(x,2.55,3.81),(1.0,2.3,0.04))
 box(3,(x,2.55,3.85),(0.035,2.15,0.05))

# Cab
box(0,(0,2.05,-3.05),(2.35,2.0,2.0))
box(0,(0,1.4,-4.0),(2.3,0.7,0.8))
# Windshield
box(4,(0,2.65,-4.08),(1.95,0.8,0.06))
# Side windows
for x in [-1.19,1.19]:
 box(4,(x,2.65,-3.1),(0.06,0.75,1.25))
 box(1,(x,2.65,-3.1),(0.08,0.83,1.33))
 # mirror
 box(3,(x*1.2,2.7,-3.8),(0.12,0.12,0.45))
 box(4,(x*1.25,2.85,-3.85),(0.16,0.38,0.12))
# Roof
box(0,(0,3.1,-3.05),(2.4,0.18,2.0))
# Grille and headlights
box(1,(0,1.45,-4.43),(1.0,0.42,0.08))
for y in [1.3,1.4,1.5,1.6]:
 box(3,(0,y,-4.48),(0.9,0.025,0.025))
for x in [-0.9,0.9]:
 box(6,(x,1.65,-4.45),(0.38,0.24,0.08))
 box(3,(x,1.1,-4.42),(0.18,0.14,0.1))
 # door handles
 box(3,(x*1.02,2.05,-2.8),(0.06,0.06,0.2))
 # steps
 box(3,(x*1.05,0.85,-2.8),(0.4,0.12,0.6))

# Three axles, six wheels
for z in [-2.5,1.1,2.45]:
 for x in [-1.22,1.22]:
  wheel(x,0.58,z)

# Fuel tanks
for x in [-1,1]:
 box(3,(x,0.8,-0.8),(0.38,0.42,0.9))

# Rear lights and bumper
for x in [-1,1]:
 box(6,(x,1.35,3.95),(0.18,0.4,0.1))
box(3,(0,0.9,4.0),(2.5,0.18,0.22))

# Front plate
box(5,(0,1.15,-4.47),(0.5,0.15,0.04))

# Export GLB
B=bytearray();V=[];A=[];P=[]
def align():
 while len(B)%4:B.append(0)

for mi,(pos,ind) in enumerate(G):
 if not ind:continue
 align();po=len(B)
 for v in pos:B.extend(struct.pack("<f",v))
 pl=len(B)-po
 align();io=len(B)
 for v in ind:B.extend(struct.pack("<I",v))
 il=len(B)-io
 verts=[pos[i:i+3] for i in range(0,len(pos),3)]
 mn=[min(v[k] for v in verts) for k in range(3)]
 mx=[max(v[k] for v in verts) for k in range(3)]
 pv=len(V);V.append({"buffer":0,"byteOffset":po,"byteLength":pl,"target":34962})
 iv=len(V);V.append({"buffer":0,"byteOffset":io,"byteLength":il,"target":34963})
 pa=len(A);A.append({"bufferView":pv,"componentType":5126,"count":len(pos)//3,"type":"VEC3","min":mn,"max":mx})
 ia=len(A);A.append({"bufferView":iv,"componentType":5125,"count":len(ind),"type":"SCALAR","min":[min(ind)],"max":[max(ind)]})
 P.append({"attributes":{"POSITION":pa},"indices":ia,"material":mi})

D={"asset":{"version":"2.0","generator":"TIGER Truck Generator"},
"scene":0,"scenes":[{"nodes":[0]}],"nodes":[{"mesh":0}],
"meshes":[{"primitives":P}],
"materials":[{"name":n,"pbrMetallicRoughness":{"baseColorFactor":c,"metallicFactor":m,"roughnessFactor":r},"doubleSided":True} for n,c,m,r in M],
"buffers":[{"byteLength":len(B)}],"bufferViews":V,"accessors":A}
J=json.dumps(D,separators=(",",":")).encode()
while len(J)%4:J+=b" "
align()
total=12+8+len(J)+8+len(B)
with open("TIGER_Heavy_Cargo_Truck_V1.glb","wb") as f:
 f.write(struct.pack("<III",0x46546C67,2,total))
 f.write(struct.pack("<II",len(J),0x4E4F534A));f.write(J)
 f.write(struct.pack("<II",len(B),0x004E4942));f.write(B)
print("SUCCESS: TIGER_Heavy_Cargo_Truck_V1.glb")
print("SIZE:",os.path.getsize("TIGER_Heavy_Cargo_Truck_V1.glb"))
print("MATERIALS:",len(M),"PRIMITIVES:",len(P))
