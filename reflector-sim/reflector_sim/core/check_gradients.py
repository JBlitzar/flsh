"""compare hybrid gradients of the smoothed score with central finite differences on the same rays, and time them"""
import sys
import time

import numpy as np

from . import optics
from .objective import value_and_gradient
from .walls import fit_bernstein, starting_profiles

DEGREE, STEP, RAYS = 6, 0.05, int(sys.argv[1]) if len(sys.argv) > 1 else 200_000
device = optics.pick_device()
rays = optics.sample_rays(RAYS, 1, device)
rng = np.random.default_rng(0)
for goal in ("throw", "spot"):
    name, depth, z, r = starting_profiles(goal, 30.0)[2]
    profile = np.clip(fit_bernstein(z, r, depth, DEGREE, 30.0), 12.8, 29.7)
    p = np.concatenate([[min(depth, 39.0)], profile, profile + rng.uniform(-0.3, 0.3, DEGREE + 1), profile])
    evaluate, score_of = value_and_gradient(goal, DEGREE, rays, device)
    start = time.perf_counter()
    score_of(p)
    forward = time.perf_counter() - start
    start = time.perf_counter()
    value, gradient = evaluate(p)
    with_gradient = time.perf_counter() - start
    finite = np.array([(score_of(p + STEP * e) - score_of(p - STEP * e)) / (2 * STEP) for e in np.eye(len(p))])
    hybrid = -gradient
    cosine = hybrid @ finite / (np.linalg.norm(hybrid) * np.linalg.norm(finite))
    worst = np.argsort(-np.abs(hybrid - finite))[:3]
    print(f"{goal}: start {name}, score {-value:.4f}, cosine(hybrid, finite diff) = {cosine:.4f}, "
          f"forward {forward*1e3:.0f} ms, value+gradient {with_gradient*1e3:.0f} ms ({RAYS} rays)")
    print("   largest differences at", worst, "hybrid", np.round(hybrid[worst], 4), "fd", np.round(finite[worst], 4))
