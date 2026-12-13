import numpy as np
from geometry_v4 import curved_panel, cylinder, sweep_tube

def check(name, mesh):
    assert mesh["vertices"].ndim == 2
    assert mesh["vertices"].shape[1] == 3
    assert mesh["normals"].shape == mesh["vertices"].shape
    assert mesh["uvs"].shape == (len(mesh["vertices"]), 2)
    assert mesh["faces"].ndim == 2
    assert mesh["faces"].shape[1] == 3
    assert np.isfinite(mesh["vertices"]).all()
    assert np.isfinite(mesh["normals"]).all()
    assert np.isfinite(mesh["uvs"]).all()
    assert mesh["faces"].max() < len(mesh["vertices"])
    print(name + ": PASS | vertices:", len(mesh["vertices"]),
          "| triangles:", len(mesh["faces"]))

panel = curved_panel()
wheel = cylinder(radius=0.55, depth=0.3, segments=32)
pipe = sweep_tube([
    [0, 0, 0], [0.5, 0, 0.2],
    [1.0, 0.2, 0.4], [1.5, 0.5, 0.4]
])

check("CURVED PANEL + UV + NORMALS", panel)
check("CYLINDER GEOMETRY", wheel)
check("CURVED SWEEP TUBE", pipe)

assert panel["vertex_count"] == 153
assert wheel["vertex_count"] == 64
assert pipe["vertex_count"] == 48

print("V4 ADVANCED GEOMETRY: ALL TESTS PASSED")
