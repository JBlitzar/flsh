# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "torch"]
# ///
"""time one optimizer evaluation (both slices, degree-6 wall) per device"""
import sys
import time

import torch

import optics2d as optics

RAY_COUNT = int(sys.argv[1]) if len(sys.argv) > 1 else 100_000
devices = ["cpu"] + (["mps"] if torch.backends.mps.is_available() else []) + (["cuda"] if torch.cuda.is_available() else [])
for name in devices:
    device = torch.device(name)
    wall = optics.BernsteinWall(30.0, [12.5, 14, 17, 20, 23, 26, 30], device)
    ray_sets = [optics.sample_rays(x, RAY_COUNT, 1, device) for x in optics.SLICES.values()]
    times = []
    for repeat in range(4):
        start = time.perf_counter()
        score = sum(optics.throw_metrics(*optics.trace(wall, rays)[:2])["soft_throw_gain"] for rays in ray_sets)
        times.append(time.perf_counter() - start)
    print(f"{name}: first {times[0]*1e3:.0f} ms, steady {min(times[1:])*1e3:.0f} ms per evaluation, score {score:.4f}")
