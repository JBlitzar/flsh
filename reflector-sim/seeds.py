"""Exact conic walls in the planar slice, used as optimizer starting points and as physics checks."""
import math

import numpy as np
import torch

from optics2d import FOCUS_HEIGHT, MAX_HALF_WIDTH, MIN_HALF_WIDTH


class ParabolaWall:
    """focus at (0, FOCUS_HEIGHT), axis along z: collimates a point source at the focus"""

    def __init__(self, focal_length, max_depth):
        self.focal_length = focal_length
        f = focal_length
        self.depth = min(MAX_HALF_WIDTH**2 / (4 * f) - f + FOCUS_HEIGHT, max_depth)
        self.name = f"parabola f={f:.2f}"

    def half_width(self, z):
        return torch.sqrt(4 * self.focal_length * (z + self.focal_length - FOCUS_HEIGHT))

    def slope(self, z):
        return 2 * self.focal_length / self.half_width(z)


class EllipseWall:
    """foci at (0, FOCUS_HEIGHT) and (0, target), passing through (base_half_width, 0)"""

    def __init__(self, target, base_half_width, max_depth):
        self.center = (FOCUS_HEIGHT + target) / 2
        self.major = (math.hypot(base_half_width, FOCUS_HEIGHT) + math.hypot(base_half_width, target)) / 2
        self.minor = math.sqrt(self.major**2 - ((target - FOCUS_HEIGHT) / 2) ** 2)
        top = self.center
        if self.minor > MAX_HALF_WIDTH:
            top = self.center - self.major * math.sqrt(1 - (MAX_HALF_WIDTH / self.minor) ** 2)
        self.depth = min(top, max_depth)
        self.name = f"ellipse base={base_half_width:.1f}"

    def half_width(self, z):
        return self.minor * torch.sqrt((1 - ((self.center - z) / self.major) ** 2).clamp(min=1e-9))

    def slope(self, z):
        return self.minor**2 * (self.center - z) / (self.major**2 * self.half_width(z))


def conic_candidates(goal, max_depth, target=75.0):
    if goal == "throw":
        f_min = (FOCUS_HEIGHT + math.sqrt(FOCUS_HEIGHT**2 + MIN_HALF_WIDTH**2)) / 2  # w(0) = MIN_HALF_WIDTH
        walls = [ParabolaWall(f, max_depth) for f in np.linspace(f_min + 1e-3, 14.0, 15)]
    else:
        walls = [EllipseWall(target, b, max_depth) for b in np.linspace(MIN_HALF_WIDTH, 22.0, 12)]
    return [wall for wall in walls if wall.depth >= 5.0]


def fit_bernstein(wall, degree):
    """least-squares Bernstein coefficients for wall.half_width on [0, depth], kept inside the width bounds"""
    u = np.linspace(0, 1, 400)
    target = wall.half_width(torch.tensor(u * wall.depth, dtype=torch.float64)).numpy()
    basis = np.stack([math.comb(degree, i) * u**i * (1 - u) ** (degree - i) for i in range(degree + 1)], axis=1)
    coefficients = np.linalg.lstsq(basis, target, rcond=None)[0]
    return np.clip(coefficients, MIN_HALF_WIDTH, MAX_HALF_WIDTH)
