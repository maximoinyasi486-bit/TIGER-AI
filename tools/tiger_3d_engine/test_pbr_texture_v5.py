import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pbr_texture_v5 import generate_pbr_maps, gltf_texture_payloads, metallic_roughness_image

def run():
    maps = generate_pbr_maps("painted_metal", size=64, seed=11)
    assert set(maps) == {"albedo", "normal", "roughness", "metallic", "ao", "emissive"}
    assert maps["albedo"].mode == "RGB" and maps["normal"].mode == "RGB"
    assert all(im.size == (64, 64) for im in maps.values())
    packed = metallic_roughness_image(maps)
    assert packed.getpixel((0, 0))[0] == 0
    assert packed.getpixel((0, 0))[1] == maps["roughness"].getpixel((0, 0))
    assert packed.getpixel((0, 0))[2] == maps["metallic"].getpixel((0, 0))
    payloads = gltf_texture_payloads(maps)
    assert len(payloads) == 6 and all(x["mimeType"] == "image/png" for x in payloads)
    with tempfile.TemporaryDirectory() as td:
        saved = generate_pbr_maps("asphalt", size=32, output_dir=td)
        assert len(list(Path(td).glob("*.png"))) == 6
    try:
        generate_pbr_maps("unknown", size=32)
    except ValueError:
        pass
    else:
        raise AssertionError("unknown material accepted")
    print("V5 PROCEDURAL PBR MAP GENERATION: PASS")
    print("V5 GLTF METALLIC-ROUGHNESS PACKING: PASS")
    print("V5 EMBEDDABLE PNG PAYLOADS: PASS")
    print("V5 FILE OUTPUT + INPUT VALIDATION: PASS")

if __name__ == "__main__":
    run()
