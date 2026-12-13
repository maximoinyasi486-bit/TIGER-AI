"""TIGER 3D ENGINE V4 - Geometry to GLB pipeline."""

import numpy as np
from engine_v3_2 import Tiger3DEngineV3
from geometry_v4 import curved_panel, cylinder, sweep_tube


class Tiger3DEngineV4(Tiger3DEngineV3):
    VERSION = "TIGER 3D ENGINE V4"

    @staticmethod
    def prepare_mesh(mesh, name, material=0):
        return {
            "name": name,
            "vertices": mesh["vertices"],
            "normals": mesh["normals"],
            "uv": mesh["uvs"],
            "indices": mesh["faces"].reshape(-1).astype(np.uint32),
            "material": material
        }

    def export_v4(self, path, meshes, materials):
        prepared = [
            self.prepare_mesh(mesh, name, material)
            for mesh, name, material in meshes
        ]
        return self.export(path, prepared, materials)


def create_v4_test_scene():
    return [
        (curved_panel(), "V4_Curved_Panel", 0),
        (cylinder(0.55, 0.3, 32), "V4_Cylinder", 0),
        (sweep_tube([
            [0, 0, 0],
            [0.5, 0, 0.2],
            [1.0, 0.2, 0.4],
            [1.5, 0.5, 0.4]
        ]), "V4_Curved_Tube", 0)
    ]
