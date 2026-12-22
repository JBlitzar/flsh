"""time one optimizer evaluation (degree-6 freeform wall) per device"""
import sys
import time

import torch

from . import optics
from . import walls

RAY_COUNT = int(sys.argv[1]) if len(sys.argv) > 1 else 200_000
PROFILE = [12.5, 14.0, 17.0, 20.0, 23.0, 26.0, 30.0]
devices = ["cpu"] + (["mps"] if torch.backends.mps.is_available() else []) + (["cuda"] if torch.cuda.is_available() else [])
for name in devices:
    device = torch.device(name)
    wall = walls.FreeformWall(30.0, PROFILE, PROFILE, PROFILE, device)
    rays = optics.sample_rays(RAY_COUNT, 1, device)
    times = []
    scores = []
    for repeat in range(4):
        start = time.perf_counter()
        state, weight, _ = optics.trace(wall, rays)
        scores.append(float(optics.soft_throw_gain(state, weight)))
        times.append(time.perf_counter() - start)
    print(f"{name}: first {times[0]*1e3:.0f} ms, steady {min(times[1:])*1e3:.0f} ms per evaluation, score {scores[-1]:.4f}")
