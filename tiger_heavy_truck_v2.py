import sys
import numpy as np

sys.path.insert(0, "tools/tiger_3d_engine")
from geometry_v2 import box, lathe, export_scene, calculate_normals

meshes = []

materials = [
    {"name":"TIGER Deep Blue Paint","pbrMetallicRoughness":{"baseColorFactor":[0.025,0.12,0.32,1],"metallicFactor":0.72,"roughnessFactor":0.28}},
    {"name":"Chassis Graphite Steel","pbrMetallicRoughness":{"baseColorFactor":[0.075,0.085,0.10,1],"metallicFactor":0.82,"roughnessFactor":0.42}},
    {"name":"Heavy Duty Rubber","pbrMetallicRoughness":{"baseColorFactor":[0.018,0.019,0.021,1],"metallicFactor":0,"roughnessFactor":0.94}},
    {"name":"Polished Alloy","pbrMetallicRoughness":{"baseColorFactor":[0.62,0.66,0.72,1],"metallicFactor":0.92,"roughnessFactor":0.22}},
    {"name":"Dark Glass","pbrMetallicRoughness":{"baseColorFactor":[0.025,0.10,0.15,1],"metallicFactor":0.25,"roughnessFactor":0.12}},
    {"name":"Headlamp LED","pbrMetallicRoughness":{"baseColorFactor":[0.92,0.94,1,1],"metallicFactor":0.15,"roughnessFactor":0.18}},
    {"name":"Signal Amber","pbrMetallicRoughness":{"baseColorFactor":[1,0.32,0.015,1],"metallicFactor":0.1,"roughnessFactor":0.3}},
    {"name":"Cargo Silver","pbrMetallicRoughness":{"baseColorFactor":[0.42,0.48,0.55,1],"metallicFactor":0.72,"roughnessFactor":0.38}},
    {"name":"Black Trim","pbrMetallicRoughness":{"baseColorFactor":[0.035,0.04,0.045,1],"metallicFactor":0.25,"roughnessFactor":0.55}}
]

def add_box(name, size, pos, mat, rz=0):
    m = box(name, size, material=mat)
    v = m["vertices"].copy()
    a = np.radians(rz)
    c, s = np.cos(a), np.sin(a)
    x = v[:,0].copy()
    y = v[:,1].copy()
    v[:,0] = x*c - y*s + pos[0]
    v[:,1] = x*s + y*c + pos[1]
    v[:,2] += pos[2]
    m["vertices"] = v
    m["normals"] = calculate_normals(v, m["indices"])
    meshes.append(m)

def add_wheel(name, x, z, radius, width, mat, offset=0):
    profile = [
        (radius*0.78,-width/2),
        (radius*0.94,-width*0.42),
        (radius,-width*0.25),
        (radius,width*0.25),
        (radius*0.94,width*0.42),
        (radius*0.78,width/2)
    ]
    m = lathe(name, profile, segments=48, material=mat)
    v = m["vertices"].copy()
    # Rotate lathe axis from Y to Z, then place at wheel position.
    old_y = v[:,1].copy()
    v[:,1] = v[:,2] + 0.72
    v[:,2] = old_y + z
    v[:,0] += x
    m["vertices"] = v
    m["normals"] = calculate_normals(v, m["indices"])
    meshes.append(m)

def add_detail_wheel(x,z):
    # Alloy rim, hub and central cap
    add_wheel("Alloy_Rim",x,z,0.39,0.30,3)
    add_wheel("Wheel_Hub",x,z,0.16,0.34,1)
    add_wheel("Hub_Cap",x,z,0.085,0.36,3)

    # Ten visible wheel bolts around the hub.
    for j in range(10):
        a = 2*np.pi*j/10
        bx = x + 0.245*np.cos(a)
        by = 0.72 + 0.245*np.sin(a)
        add_box("Rim_Bolt",(0.045,0.045,0.025),(bx,by,z+0.17),3)

# Main ladder chassis
add_box("Main_Chassis",(7.2,0.34,1.15),(-0.05,0.95,0),1)
add_box("Left_Chassis_Rail",(7.0,0.25,0.16),(-0.05,0.72,-0.43),1)
add_box("Right_Chassis_Rail",(7.0,0.25,0.16),(-0.05,0.72,0.43),1)

# Cross members
for x in [-3.0,-1.8,-0.3,1.2,2.7]:
    add_box("Chassis_Crossmember",(0.18,0.24,0.92),(x,0.73,0),1)

# Three axles and suspension assemblies
axle_positions = [-2.55,-1.35,2.35]
for x in axle_positions:
    add_box("Heavy_Axle",(0.20,0.20,2.05),(x,0.66,0),1)
    for z in [-0.58,0.58]:
        add_box("Leaf_Spring",(0.85,0.09,0.10),(x,0.48,z),1)
        add_box("Shock_Absorber",(0.12,0.52,0.12),(x,0.38,z),3,rz=-12)

# Six tyres and their rims
wheel_positions = []
for x in axle_positions:
    for z in [-0.94,0.94]:
        wheel_positions.append((x,z))

for i,(x,z) in enumerate(wheel_positions):
    add_wheel("Heavy_Tyre_%02d"%i,x,z,0.58,0.34,2)
    add_detail_wheel(x,z)

# Rear dual-wheel visual set on the two rear axles.
for x in [-2.55,-1.35]:
    for side in [-1,1]:
        z = side*1.30
        add_wheel("Rear_Outer_Tyre",x,z,0.55,0.28,2)
        add_wheel("Rear_Outer_Rim",x,z,0.36,0.25,3)

# Fuel tanks, battery box and exhaust
add_box("Fuel_Tank",(1.0,0.48,0.42),(0.55,0.52,-0.72),3)
add_box("Fuel_Tank_Strap",(1.05,0.08,0.46),(0.55,0.52,-0.72),1)
add_box("Battery_Box",(0.65,0.42,0.48),(-0.25,0.55,0.70),1)
add_box("Exhaust_Pipe",(0.16,1.15,0.16),(1.0,1.45,-0.62),3)

# Cargo container body
add_box("Cargo_Main_Body",(4.65,2.45,2.35),(-1.55,2.42,0),7)
add_box("Cargo_Roof",(4.72,0.10,2.42),(-1.55,3.70,0),3)
add_box("Cargo_Front_Frame",(0.12,2.50,2.40),(0.83,2.42,0),1)

# Longitudinal cargo ribs
for x in np.linspace(-3.75,0.65,20):
    add_box("Cargo_Vertical_Rib",(0.055,2.30,0.035),(x,2.42,1.19),3)
    add_box("Cargo_Vertical_Rib",(0.055,2.30,0.035),(x,2.42,-1.19),3)

# Horizontal cargo rails
for y in [1.35,2.40,3.48]:
    add_box("Cargo_Side_Rail",(4.60,0.055,0.06),(-1.55,y,1.22),3)
    add_box("Cargo_Side_Rail",(4.60,0.055,0.06),(-1.55,y,-1.22),3)

# Rear container doors and locking bars
for z in [-0.56,0.56]:
    add_box("Rear_Door",(0.09,2.30,1.10),(-3.92,2.42,z),7)
    add_box("Door_Locking_Bar",(0.12,2.12,0.055),(-3.99,2.42,z),3)
    for y in [1.55,3.25]:
        add_box("Door_Handle",(0.08,0.24,0.10),(-4.07,y,z),1)

# Cab lower body and bonnet
add_box("Cab_Lower_Body",(1.85,1.12,1.85),(2.20,1.75,0),0)
add_box("Front_Bonnet",(0.82,0.38,1.72),(3.32,1.85,0),0)
add_box("Front_Bumper",(0.24,0.28,2.05),(4.24,1.12,0),1)

# Cab roof and upper structure
add_box("Cab_Roof",(1.62,0.18,1.82),(2.38,3.22,0),0)
add_box("Cab_Back_Wall",(0.16,1.35,1.80),(1.53,2.52,0),0)

# Slanted windscreen and rear cab glass
add_box("Front_Windscreen",(0.12,0.90,1.55),(3.15,2.72,0),4,rz=-18)
add_box("Rear_Cab_Window",(0.08,0.58,1.35),(1.64,2.75,0),4)

# Side windows and doors
for side in [-1,1]:
    z = side*0.94
    add_box("Side_Window",(0.88,0.67,0.055),(2.45,2.78,z),4)
    add_box("Door_Panel",(0.95,0.95,0.09),(2.45,1.95,z),0)
    add_box("Door_Handle",(0.20,0.055,0.06),(2.70,2.25,z+side*0.055),3)
    add_box("Side_Mirror_Arm",(0.38,0.06,0.06),(3.05,2.65,z+side*0.20),1)
    add_box("Side_Mirror",(0.18,0.40,0.12),(3.22,2.72,z+side*0.28),1)

# Front grille, grille bars and lights
add_box("Front_Grille",(0.07,0.48,0.92),(4.30,1.82,0),8)
for y in np.linspace(1.62,2.02,6):
    add_box("Grille_Bar",(0.035,0.025,0.82),(4.35,y,0),3)

for z in [-0.70,0.70]:
    add_box("LED_Headlight",(0.12,0.25,0.38),(4.32,1.95,z),5)
    add_box("Amber_Indicator",(0.12,0.13,0.18),(4.32,1.68,z),6)
    add_box("Rear_Tail_Light",(0.10,0.38,0.20),(-4.02,1.45,z),6)

# Steps and side protection
for side in [-1,1]:
    z = side*1.02
    add_box("Cab_Step",(0.72,0.12,0.28),(2.15,1.12,z),3)
    add_box("Side_Guard",(2.1,0.12,0.12),(-0.05,0.48,z),1)

# Front registration plate
add_box("Number_Plate",(0.035,0.15,0.48),(4.37,1.35,0),3)

output = "assets/trucks/v2/TIGER_Heavy_Cargo_Truck_V2.glb"
size = export_scene(output, meshes, materials)

triangles = sum(len(m["indices"])//3 for m in meshes)

print("===== TIGER HEAVY TRUCK GENERATOR V2 =====")
print("MESHES:",len(meshes))
print("MATERIALS:",len(materials))
print("TRIANGLES:",triangles)
print("GLB SIZE:",size)
print("OUTPUT:",output)
print("STATUS: EXPORTED")
