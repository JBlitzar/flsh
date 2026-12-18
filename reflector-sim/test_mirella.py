# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "torch"]
# ///
"""checks for the MIRELLA wall: profile interpolation and the base/lip handling"""
import numpy as np
import torch

import mirella
import optics2d as optics

DEVICE = optics.pick_device()
wall = mirella.MirellaWall(0.5, DEVICE)
z, r = mirella.profile()
knots = torch.tensor(z - z[0], dtype=torch.float32, device=DEVICE)
assert torch.allclose(wall.half_width(knots), torch.tensor(r, dtype=torch.float32, device=DEVICE), atol=1e-4)
middle = (knots[1:] + knots[:-1]) / 2
assert torch.allclose(wall.slope(middle), torch.tensor(np.diff(r) / np.diff(z), dtype=torch.float32, device=DEVICE))

as_tensors = lambda *columns: tuple(torch.tensor(c, dtype=torch.float32, device=DEVICE) for c in columns)
rays = as_tensors([0.0, 8.0, 0.0], [0.4, 0.4, 1.2], [0.0, 0.8, 0.6], [1.0, 0.6, 0.8])  # axial, blocked by base, reflected
state, weight, _ = mirella.trace(wall, rays)
assert weight.tolist() == [1.0, 0.0, optics.FOIL_REFLECTANCE] or torch.allclose(
    weight, torch.tensor([1.0, 0.0, optics.FOIL_REFLECTANCE], device=DEVICE)), weight
hit_z = float(state[1][2])
assert wall.lip_height < hit_z < wall.lip_height + wall.depth and abs(float(state[0][2]) - float(
    wall.half_width(torch.tensor([hit_z - wall.lip_height], device=DEVICE)))) < 1e-3
print("all checks passed, device", DEVICE)
