"""Binary STL meshes of the optimized reflector walls.

Reads output/<goal>/summary.json (written by optimize.py) and writes output/<goal>/wall.stl: a closed
solid whose inner face is the simulated reflective surface and whose back is that surface offset
along its normal by --thickness. The mesh starts at board level (z = 0) and has no mounting flange.

usage: uv run reflector mesh throw|spot|both [--thickness 1.5] [--rows 128] [--segments 192]
"""
import argparse
import json
from pathlib import Path

import numpy as np
import torch

from .core import plots3d


def surface_points(wall, rows, segments, device):
    z, phi = np.meshgrid(np.linspace(0, float(wall.depth), rows),
                         np.linspace(0, 2 * np.pi, segments, endpoint=False), indexing="ij")
    r = plots3d.radius_at(wall, z, phi, device)
    return np.stack([r * np.cos(phi), r * np.sin(phi), z], axis=-1)


def outward_normals(points):
    """unit normals away from the axis; the phi derivative wraps around the seam"""
    along_z = np.gradient(points, axis=0)
    along_phi = (np.roll(points, -1, axis=1) - np.roll(points, 1, axis=1)) / 2
    normals = np.cross(along_phi, along_z)
    length = np.linalg.norm(normals, axis=-1, keepdims=True)
    return normals / np.where(length > 0, length, 1)


def _grid_faces(rows, segments, offset, flip):
    i, j = np.meshgrid(np.arange(rows - 1), np.arange(segments), indexing="ij")
    j_next = (j + 1) % segments
    a, b = offset + i * segments + j, offset + i * segments + j_next
    c, d = offset + (i + 1) * segments + j, offset + (i + 1) * segments + j_next
    faces = ((a, c, b), (b, c, d)) if flip else ((a, b, c), (b, d, c))
    return np.concatenate([np.stack(f, axis=-1).reshape(-1, 3) for f in faces])


def _ring_faces(segments, row, offset, top):
    j = np.arange(segments)
    j_next = (j + 1) % segments
    inner, inner_next = row * segments + j, row * segments + j_next
    outer, outer_next = offset + row * segments + j, offset + row * segments + j_next
    if top:
        faces = [(inner, outer, outer_next), (inner, outer_next, inner_next)]
    else:
        faces = [(inner, inner_next, outer_next), (inner, outer_next, outer)]
    return np.concatenate([np.stack(f, axis=-1) for f in faces])


def build_shell(wall, thickness=1.5, rows=128, segments=192, device=torch.device("cpu")):
    """closed offset solid: returns (vertices (n, 3), triangles (m, 3))"""
    if thickness <= 0:
        raise ValueError("thickness must be positive")
    inner = surface_points(wall, rows, segments, device)
    outer = inner + thickness * outward_normals(inner)  # material sits behind the reflective face
    if np.any(np.hypot(outer[..., 0], outer[..., 1]) <= 0):
        raise ValueError(f"thickness {thickness} mm collapses the wall at the throat; reduce it")

    count = rows * segments
    inner_faces = _grid_faces(rows, segments, 0, flip=True)   # reflective face points at the axis
    outer_faces = _grid_faces(rows, segments, count, flip=False)
    top_faces = _ring_faces(segments, rows - 1, count, top=True)
    bottom_faces = _ring_faces(segments, 0, count, top=False)

    vertices = np.concatenate([inner, outer]).reshape(-1, 3).astype(np.float32)
    triangles = np.concatenate([inner_faces, outer_faces, top_faces, bottom_faces]).astype(np.int32)
    if signed_volume(vertices, triangles) < 0:
        triangles = triangles[:, ::-1]
    return vertices, triangles


def signed_volume(vertices, triangles):
    facets = vertices[triangles].astype(np.float64)
    return float(np.einsum("ij,ij->i", facets[:, 0], np.cross(facets[:, 1], facets[:, 2])).sum() / 6)


def write_stl(path, vertices, triangles):
    facets = vertices[triangles]
    normals = np.cross(facets[:, 1] - facets[:, 0], facets[:, 2] - facets[:, 0])
    length = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = normals / np.where(length > 0, length, 1)
    records = np.zeros(len(triangles), dtype=[("normal", "<f4", (3,)), ("vertices", "<f4", (3, 3)), ("attribute", "<u2")])
    records["normal"] = normals
    records["vertices"] = facets
    with open(path, "wb") as handle:
        handle.write(b"flsh reflector mesh".ljust(80, b"\0"))
        handle.write(np.uint32(len(triangles)).tobytes())
        handle.write(records.tobytes())


def mesh_goal(goal, folder, thickness, rows, segments):
    summary_path = folder / goal / "summary.json"
    summary = json.loads(summary_path.read_text())
    if "middle_coefficients" not in summary:
        raise SystemExit(f"{summary_path} has no 3D coefficients; re-run optimize.py for this goal")
    wall = plots3d.wall_from_summary(summary, torch.device("cpu"))
    vertices, triangles = build_shell(wall, thickness, rows, segments)
    volume = signed_volume(vertices, triangles)
    path = folder / goal / "wall.stl"
    write_stl(path, vertices, triangles)
    print(f"{path}: {len(triangles)} triangles, {volume / 1000:.1f} cm^3, thickness {thickness} mm")


def main():
    parser = argparse.ArgumentParser(description="Write STL meshes for the optimized reflector walls.")
    parser.add_argument("goal", choices=["throw", "spot", "both"])
    parser.add_argument("--thickness", type=float, default=1.5, help="wall thickness behind the reflective face (mm)")
    parser.add_argument("--rows", type=int, default=128, help="samples from lip to rim")
    parser.add_argument("--segments", type=int, default=192, help="samples around the circumference")
    args = parser.parse_args()
    goals = ("throw", "spot") if args.goal == "both" else (args.goal,)
    for goal in goals:
        mesh_goal(goal, Path(__file__).resolve().parents[1] / "output", args.thickness, args.rows, args.segments)


if __name__ == "__main__":
    main()
