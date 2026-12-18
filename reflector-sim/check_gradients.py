# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "scipy", "torch"]
# ///
"""compare autograd gradients of the smoothed score with central finite differences on the same rays"""
import sys

import numpy as np
import torch

import optics2d as optics
from gradients import joint_soft_score, value_and_gradient
from seeds import conic_candidates, fit_bernstein

DEGREE, STEP = 6, 0.05
device = optics.pick_device(sys.argv[1] if len(sys.argv) > 1 else "auto")
for goal in ("throw", "spot"):
    for quasi in (False, True):
        rays = {n: optics.sample_rays(x, 200_000, 1, device, quasi=quasi) for n, x in optics.SLICES.items()}
        conic = conic_candidates(goal, 40.0)[0 if goal == "throw" else 3]
        p = np.concatenate([[min(conic.depth, 39.0)], np.tile(fit_bernstein(conic, DEGREE), 2)])
        p[1:] = np.clip(p[1:], 12.6, 29.9)
        _, gradient = value_and_gradient(goal, DEGREE, rays, device)(p)
        score = lambda q: float(joint_soft_score(torch.tensor(q, dtype=torch.float32, device=device), DEGREE, rays, goal, device))
        with torch.no_grad():
            finite = np.array([(score(p + STEP * e) - score(p - STEP * e)) / (2 * STEP) for e in np.eye(len(p))])
        autograd = -gradient  # rim entries (depth, top coefficients) are finite differences by design
        cosine = autograd @ finite / (np.linalg.norm(autograd) * np.linalg.norm(finite))
        print(f"{goal} quasi={quasi}: cosine(autograd, finite diff) = {cosine:.3f}")
        print("  depth   autograd %+.4f  fd %+.4f" % (autograd[0], finite[0]))
        print("  coeffs  autograd", np.round(autograd[1:], 4))
        print("          fd      ", np.round(finite[1:], 4))
