"""Analytic checks for independent walls, finite ends, and reflected return paths."""
import math

import numpy as np
import torch

from reflector_sim.parts.assembly import Assembly, trace, trace_chunks
from reflector_sim.parts.khatod import KhatodWall, profiles


def ray(origin, direction):
    direction = np.asarray(direction, dtype=float)
    direction /= np.linalg.norm(direction)
    return tuple(torch.tensor([v], dtype=torch.float32) for v in (*origin, *direction))


wall = Assembly([([(0, 2), (10, 2)], 1)])
rays = ray((0, 0, 1), (1, 0, 1))
distance, _, _, _ = wall.first_hit(rays)
assert abs(float(distance[0]) - 2 * math.sqrt(2)) < 1e-5
state, weight, _ = trace(wall, rays, reflectance=1, max_bounces=8)
assert weight[0] == 1 and state[5][0] > 0
assert torch.allclose(state[3]**2 + state[4]**2 + state[5]**2, torch.ones(1))
_, weight, _ = trace(wall, rays)
assert abs(float(weight[0]) - 0.85**2) < 1e-6

# A ray outside a finite inner wall must not be clipped to its opening.
walls = Assembly([([(0, 5), (10, 5)], 1), ([(3, 2), (6, 2)], 1)])
distance, index, _, _ = walls.first_hit(ray((3, 0, 1), (1, 0, 1)))
assert index[0] == 0 and abs(float(distance[0]) - 2 * math.sqrt(2)) < 1e-5
distance, index, _, _ = walls.first_hit(ray((0, 0, 1), (1, 0, 2)))
assert index[0] == 1 and abs(float(distance[0]) - 2 * math.sqrt(5)) < 1e-5
distance, _, _, _ = walls.first_hit(ray((0, 0, 1), (0, 0, 1)))
assert torch.isinf(distance[0])

cap = Assembly([([(3, 1), (3, 4)], 0)])
_, weight, _ = trace(cap, ray((2, 0, 1), (0, 0, 1)))
assert weight[0] == 0
_, weight, _ = trace(cap, ray((0, 0, 1), (0, 0, 1)))
assert weight[0] == 1

cone = Assembly([([(0, 1), (10, 11)], 1)])
distance, _, _, _ = cone.first_hit(ray((0, 0, 1), (1, 0, 1)))
assert torch.isinf(distance[0])

returning = Assembly([([(0, 2), (10, 2)], 1), ([(5, 1), (5, 3)], 1)])
state, weight, path = trace(returning, ray((0, 0, 1), (0.3, 0, 1)), record=True)
assert path is not None
assert weight[0] == 0 and state[5][0] < 0 and len(path) >= 3

lost = ray((0, 0, 1), (0.3, 0, 1))
survivor = ray((0, 0, 1), (0, 0, 1))
many = tuple(torch.cat([v.repeat(16384), w.repeat(4000)]) for v, w in zip(lost, survivor))
chunked_state, chunked_weight, chunked_path = trace_chunks(returning, many, record=True)
whole_state, whole_weight, whole_path = trace(returning, many, record=True)
assert all(torch.equal(a, b) for a, b in zip(chunked_state, whole_state))
assert torch.equal(chunked_weight, whole_weight)
assert len(chunked_path) == len(whole_path)
assert all(torch.equal(a, b) for frame_a, frame_b in zip(chunked_path, whole_path)
           for a, b in zip(frame_a, frame_b))

section = profiles()
assert abs(section["primary"][-1, 0]) < 1e-6
assert abs(section["secondary"][-1, 0] - 16) < 0.03
assert abs(2 * section["secondary"][0, 1] - 51.01) < 0.04
assert abs(2 * section["secondary"][-1, 1] - 29.03) < 0.04
assert np.all(section["secondary back"][:, 1] > section["secondary"][:, 1])
assert len(KhatodWall().segments) > 90
print("all assembly checks passed")
