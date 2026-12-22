"""physics checks for the 3D tracer"""
import math

import numpy as np
import torch

from reflector_sim.core import optics
from reflector_sim.core import walls

DEVICE = optics.pick_device()


def point_source(height, count=40000):
    u = torch.rand(count, 2, device=DEVICE, generator=torch.Generator(device=DEVICE).manual_seed(0))
    theta, azimuth = 1.5 * u[:, 0], 2 * math.pi * u[:, 1]
    zero = torch.zeros(count, device=DEVICE)
    return (zero, zero, zero + height, torch.sin(theta) * torch.cos(azimuth), torch.sin(theta) * torch.sin(azimuth), torch.cos(theta))


def reflected(wall, height):
    rays = point_source(height)
    with torch.no_grad():
        state, weight, _ = optics.trace(wall, rays)
    return state, weight, (state[2] - rays[2]).abs() > 1e-6


state, weight, moved = reflected(walls.paraboloid(8.0, 1.0, 30.0), 1.0)
angle = torch.rad2deg(torch.acos(state[5].clamp(max=1)))[moved]
assert moved.sum() > 5000 and angle.max() < 0.1, angle.max()
assert torch.allclose(weight[moved], torch.tensor(optics.FOIL_REFLECTANCE, device=DEVICE))
assert optics.material_reflectance("aluminium") == optics.FOIL_REFLECTANCE
assert 0 < optics.material_reflectance("metallized polymer") <= 1

state, _, moved = reflected(walls.ellipsoid(75.0, 15.0, 1.0, 30.0), 1.0)
miss = optics.landing_radius(state)[moved]
assert moved.sum() > 5000 and miss.max() < 0.1, miss.max()

row, middle, diagonal = [13.0, 20.0, 30.0], [14.0, 22.0, 28.0], [15.0, 21.0, 26.0]
wall = walls.FreeformWall(20.0, row, middle, diagonal, DEVICE)
z = torch.linspace(0, 20, 11, device=DEVICE)
for profile, phi in ((row, 0.0), (middle, math.pi / 8), (diagonal, math.pi / 4)):
    expected = walls.bernstein(torch.tensor(profile, device=DEVICE), z / 20)
    assert torch.allclose(wall.radius_at(z, torch.full_like(z, phi)), expected, atol=1e-4)

z, phi, h = torch.tensor([7.0], device=DEVICE), torch.tensor([0.3], device=DEVICE), 1e-2
c4, s4, c8, s8 = (torch.cos(4 * phi), torch.sin(4 * phi), torch.cos(8 * phi), torch.sin(8 * phi))
radius_z, radius_phi = wall.gradient(z, c4, s4, c8, s8)
assert abs(float(radius_z - (wall.radius_at(z + h, phi) - wall.radius_at(z - h, phi)) / (2 * h))) < 1e-3
assert abs(float(radius_phi - (wall.radius_at(z, phi + h) - wall.radius_at(z, phi - h)) / (2 * h))) < 1e-2

rays_same = optics.sample_rays(4096, 7, DEVICE)
rays_again = optics.sample_rays(4096, 7, DEVICE)
rays_other = optics.sample_rays(4096, 8, DEVICE)
assert all(torch.equal(a, b) for a, b in zip(rays_same, rays_again))
assert any(not torch.equal(a, b) for a, b in zip(rays_same, rays_other))
sample_wall = walls.paraboloid(8.0, 1.0, 30.0)
assert optics.metrics(*optics.trace(sample_wall, rays_same)[:2]) == optics.metrics(*optics.trace(sample_wall, rays_again)[:2])

for source in ("uniform", "hbot"):
    rays = optics.sample_rays(1_000_000, 0, DEVICE, source=source)
    bare = optics.metrics(rays, torch.ones_like(rays[0]))
    assert abs(bare["soft_throw_gain"] - 1) < 0.03 and abs(bare["throw_gain"] - 1) < 0.05, (source, bare)
    assert float(rays[2].min()) >= 0 and float(rays[5].min()) >= 0
print("all checks passed, device", DEVICE)
