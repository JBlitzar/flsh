"""mesh export checks: closed surface, outward orientation, thickness"""
import tempfile
from pathlib import Path

import numpy as np
import torch

from reflector_sim import mesh
from reflector_sim.core import walls

DEVICE = torch.device("cpu")
depth, radius, thickness = 20.0, 20.0, 1.5


def check_closed(vertices, triangles):
    edges = np.concatenate([triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]])
    _, counts = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
    assert np.all(counts == 2), "mesh has unpaired edges"
    assert mesh.signed_volume(vertices, triangles) > 0, "mesh is oriented inward"


def test_solid_cylinder_volume():
    wall = walls.FreeformWall(depth, [radius] * 2, [radius] * 2, [radius] * 2, DEVICE)
    vertices, triangles = mesh.build_shell(wall, thickness, rows=24, segments=96)
    check_closed(vertices, triangles)

    inner = vertices[: 24 * 96]
    assert np.allclose(np.hypot(inner[:, 0], inner[:, 1]), radius, atol=1e-4)
    assert np.isclose(inner[:, 2].min(), 0) and np.isclose(inner[:, 2].max(), depth)

    expected = np.pi * ((radius + thickness)**2 - radius**2) * depth
    assert abs(mesh.signed_volume(vertices, triangles) - expected) / expected < 1e-3, "volume does not match the offset shell"

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "wall.stl"
        mesh.write_stl(path, vertices, triangles)
        data = path.read_bytes()
        assert len(data) == 84 + 50 * len(triangles)
        assert int(np.frombuffer(data[80:84], dtype="<u4")[0]) == len(triangles)


def test_freeform_shell_is_closed():
    wall = walls.FreeformWall(depth, [13.0, 20.0, 22.0], [14.0, 19.0, 21.0], [15.0, 18.0, 20.0], DEVICE)
    vertices, triangles = mesh.build_shell(wall, thickness, rows=24, segments=96)
    check_closed(vertices, triangles)


test_solid_cylinder_volume()
test_freeform_shell_is_closed()
print("mesh checks passed")
