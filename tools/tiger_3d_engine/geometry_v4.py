"""TIGER 3D ENGINE V4 - Advanced procedural geometry."""
import numpy as np


def calculate_normals(vertices, faces):
    v = np.asarray(vertices, dtype=np.float64)
    f = np.asarray(faces, dtype=np.int64)
    normals = np.zeros_like(v)

    for tri in f:
        a, b, c = v[tri]
        n = np.cross(b - a, c - a)
        for idx in tri:
            normals[idx] += n

    lengths = np.linalg.norm(normals, axis=1)
    lengths[lengths == 0] = 1.0
    return (normals / lengths[:, None]).astype(np.float32)


def curved_panel(width=2.0, height=1.0, segments_x=16,
                 segments_y=8, curvature=0.25):
    vertices, uvs, faces = [], [], []

    for j in range(segments_y + 1):
        v = j / segments_y
        y = (v - 0.5) * height

        for i in range(segments_x + 1):
            u = i / segments_x
            x = (u - 0.5) * width
            z = curvature * (1.0 - (2.0 * u - 1.0) ** 2)

            vertices.append([x, y, z])
            uvs.append([u, v])

    stride = segments_x + 1
    for j in range(segments_y):
        for i in range(segments_x):
            a = j * stride + i
            b = a + 1
            c = a + stride
            d = c + 1
            faces.extend([[a, c, b], [b, c, d]])

    return make_mesh(vertices, faces, uvs)


def cylinder(radius=0.5, depth=1.0, segments=32):
    vertices, uvs, faces = [], [], []

    for z in (-depth / 2, depth / 2):
        for i in range(segments):
            angle = 2 * np.pi * i / segments
            vertices.append([
                radius * np.cos(angle),
                radius * np.sin(angle),
                z
            ])
            uvs.append([i / segments, 0.0 if z < 0 else 1.0])

    for i in range(segments):
        nxt = (i + 1) % segments
        faces.extend([
            [i, nxt, segments + i],
            [nxt, segments + nxt, segments + i]
        ])

    return make_mesh(vertices, faces, uvs)


def sweep_tube(points, radius=0.1, sides=12):
    points = np.asarray(points, dtype=np.float64)
    if len(points) < 2 or radius <= 0 or sides < 3:
        raise ValueError("Invalid tube parameters")

    vertices, uvs, faces = [], [], []
    rings = []

    for i, point in enumerate(points):
        if i == 0:
            tangent = points[1] - points[0]
        elif i == len(points) - 1:
            tangent = points[-1] - points[-2]
        else:
            tangent = points[i + 1] - points[i - 1]

        length = np.linalg.norm(tangent)
        if length < 1e-9:
            raise ValueError("Duplicate path points")
        tangent /= length

        reference = np.array([0.0, 0.0, 1.0])
        if abs(np.dot(tangent, reference)) > 0.95:
            reference = np.array([0.0, 1.0, 0.0])

        normal = np.cross(tangent, reference)
        normal /= np.linalg.norm(normal)
        binormal = np.cross(tangent, normal)
        binormal /= np.linalg.norm(binormal)

        ring = []
        for j in range(sides):
            angle = 2 * np.pi * j / sides
            offset = radius * (
                np.cos(angle) * normal +
                np.sin(angle) * binormal
            )
            ring.append(len(vertices))
            vertices.append((point + offset).tolist())
            uvs.append([j / sides, i / (len(points) - 1)])
        rings.append(ring)

    for i in range(len(rings) - 1):
        for j in range(sides):
            k = (j + 1) % sides
            a, b = rings[i][j], rings[i][k]
            c, d = rings[i + 1][j], rings[i + 1][k]
            faces.extend([[a, b, c], [b, d, c]])

    return make_mesh(vertices, faces, uvs)


def make_mesh(vertices, faces, uvs):
    vertices = np.asarray(vertices, dtype=np.float32)
    faces = np.asarray(faces, dtype=np.uint32)
    uvs = np.asarray(uvs, dtype=np.float32)

    if len(vertices) == 0 or len(faces) == 0:
        raise ValueError("Mesh cannot be empty")
    if faces.max() >= len(vertices):
        raise ValueError("Face index out of range")

    normals = calculate_normals(vertices, faces)

    return {
        "vertices": vertices,
        "faces": faces,
        "normals": normals,
        "uvs": uvs,
        "vertex_count": len(vertices),
        "triangle_count": len(faces)
    }


ENGINE_VERSION = "TIGER 3D ENGINE V4"
