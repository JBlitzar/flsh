"""the fused Metal hit kernel must match the reference torch hit search, and the full trace must match"""
import time

import numpy as np
import torch

from reflector_sim.core import fast_hit
from reflector_sim.core import optics
from reflector_sim.core import walls

device = torch.device("mps")
rng = np.random.default_rng(0)
base = np.linspace(12.6, 29.5, 7)
wall = walls.FreeformWall(30.0, base, base + rng.uniform(-1, 1, 7), base + rng.uniform(-1, 1, 7), device)
rays = optics.sample_rays(400_000, 3, device)
ox, oy, oz, dx, dy, dz = rays
tx, ty = dx / dz.clamp(min=1e-6), dy / dz.clamp(min=1e-6)
reference = optics.find_hit(wall, ox, oy, oz, tx, ty)
fused = fast_hit.find_hit(wall, ox, oy, oz, tx, ty)
mismatch = (reference[1] != fused[1]).float().mean().item()
both = reference[1] & fused[1]
error = (reference[0] - fused[0])[both].abs()
print(f"hit flag mismatch {mismatch:.2e}, hit height error max {error.max().item():.2e} mm, 99.9th pct {error.quantile(0.999).item():.2e} mm")
assert mismatch < 1e-4 and error.quantile(0.999) < 1e-3

for name, function in (("torch", optics.find_hit), ("fused", fast_hit.find_hit)):
    function(wall, ox, oy, oz, tx, ty)
    torch.mps.synchronize()
    start = time.perf_counter()
    for _ in range(5):
        function(wall, ox, oy, oz, tx, ty)
    torch.mps.synchronize()
    print(f"{name} hit search: {(time.perf_counter() - start) / 5 * 1e3:.1f} ms for 400k rays")

with torch.no_grad():
    fast = optics.metrics(*optics.trace(wall, rays)[:2])
    original = fast_hit.available
    fast_hit.available = lambda *a: False
    slow = optics.metrics(*optics.trace(wall, rays)[:2])
    fast_hit.available = original
for key in ("throw_gain", "soft_throw_gain", "spot_fraction", "flux_out"):
    print(f"{key}: fused {fast[key]:.5f} torch {slow[key]:.5f}")
    assert abs(fast[key] - slow[key]) <= 2e-3 * max(abs(slow[key]), 1e-3)
print("fused kernel matches")
