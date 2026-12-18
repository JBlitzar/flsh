# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "torch"]
# ///
"""physics checks for the 2D tracer: exact conics must collimate / focus a point source at the focus"""
import math

import numpy as np
import torch

import optics2d as optics
from seeds import EllipseWall, ParabolaWall, fit_bernstein

DEVICE = optics.pick_device()


def point_source(count=20000):
    theta = torch.linspace(-1.5, 1.5, count, device=DEVICE)
    return (torch.zeros_like(theta), torch.full_like(theta, optics.FOCUS_HEIGHT), torch.sin(theta), torch.cos(theta))


def reflected(wall):
    rays = point_source()
    state, weight, _ = optics.trace(wall, rays)
    moved = (state[1] - rays[1]).abs() > 1e-6
    return state, weight, moved


state, weight, moved = reflected(ParabolaWall(8.0, 40.0))
angle = torch.rad2deg(torch.atan2(state[2], state[3]))[moved]
assert moved.sum() > 1000 and angle.abs().max() < 0.05, angle.abs().max()
assert torch.allclose(weight[moved], torch.tensor(optics.FOIL_REFLECTANCE, device=DEVICE))

state, _, moved = reflected(EllipseWall(75.0, 15.0, 40.0))
miss = optics.landing_x(state, 75.0).abs()[moved]
assert moved.sum() > 1000 and miss.max() < 0.05, miss.max()

u = torch.linspace(0, 1, 50, device=DEVICE)
wall = optics.BernsteinWall(20.0, [13.0, 20.0, 30.0], DEVICE)  # quadratic: 13 + 14u + 3u^2
assert torch.allclose(wall.half_width(u * 20), 13 + 14 * u + 3 * u**2, atol=1e-4)
assert torch.allclose(wall.slope(u * 20), (14 + 6 * u) / 20, atol=1e-5)

from seeds import conic_candidates
deepest_parabola = conic_candidates("throw", 40.0)[0]
assert abs(float(deepest_parabola.half_width(torch.zeros(1))) - optics.MIN_HALF_WIDTH) < 0.01
parabola = ParabolaWall(7.0, 40.0)
fit = optics.BernsteinWall(parabola.depth, fit_bernstein(parabola, 6), DEVICE)
z = u * parabola.depth
assert (fit.half_width(z) - parabola.half_width(z)).abs().max() < 0.05

rays = optics.sample_rays(optics.SLICES["row"], 400_000, 0, DEVICE)
bare = optics.bare_metrics(rays)
assert abs(bare["throw_gain"] - 1) < 0.05, bare["throw_gain"]  # sampling reproduces the datasheet on-axis intensity
print("all checks passed", {k: round(v, 4) for k, v in bare.items()}, "device", DEVICE)
