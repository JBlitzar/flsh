"""Reflector walls for optics.trace, and the starting profiles (paraboloid, ellipsoid, edge-ray CEC) they are fit from."""
import math

import numpy as np
import torch

from .optics import DOME_CENTER_HEIGHT, DOME_RADIUS, PITCH, SPOT_DISTANCE, SPOT_RADIUS

MIN_RADIUS = 7.5  # 15 mm minimum opening diameter; clears the outer package corners (~7 mm radius)


def depth_limit(max_radius):
    """deepest useful wall for an aperture: the f_min parabola, or the spot ellipse apex"""
    f_min = (DOME_CENTER_HEIGHT + math.hypot(DOME_CENTER_HEIGHT, MIN_RADIUS)) / 2
    parabola = max_radius**2 / (4 * f_min) - f_min + DOME_CENTER_HEIGHT
    return max(parabola, (DOME_CENTER_HEIGHT + SPOT_DISTANCE) / 2)


def bernstein(coefficients, u):
    points = list(coefficients)
    while len(points) > 1:
        points = [p + (q - p) * u for p, q in zip(points[:-1], points[1:])]
    return points[0]


def _tensor(values, device):
    return values if torch.is_tensor(values) else torch.as_tensor(np.asarray(values, dtype=np.float32), device=device)


class FreeformWall:
    """R(z, phi) = a0(z) + a4(z) cos 4phi + a8(z) cos 8phi, set by Bernstein profiles at phi = 0 (row), 22.5 and 45 deg (diagonal)"""

    def __init__(self, depth, row, middle, diagonal, device):
        self.depth = depth if torch.is_tensor(depth) else float(depth)
        row, middle, diagonal = (_tensor(c, device) for c in (row, middle, diagonal))
        half_sum = (row + diagonal) / 2
        terms = [(half_sum + middle) / 2, (row - diagonal) / 2, (half_sum - middle) / 2]
        degree = len(row) - 1
        self.terms = [list(c) for c in terms]
        self.slopes = [list((c[1:] - c[:-1]) * (degree / self.depth)) for c in terms]

    def coefficient_table(self):
        """(3, degree+1) Bernstein coefficients of a0, a4, a8, for the fused hit kernel"""
        return torch.stack([torch.stack(c) for c in self.terms])

    def is_axisymmetric(self, atol=1e-5):
        """true when the azimuthal terms vanish, as for a single revolved profile"""
        return all(float(torch.stack(c).abs().max()) <= atol for c in self.terms[1:])

    def radius(self, z, c4, c8):
        u = z / self.depth
        a0, a4, a8 = (bernstein(c, u) for c in self.terms)
        return a0 + a4 * c4 + a8 * c8

    def gradient(self, z, c4, s4, c8, s8):
        """(dR/dz, dR/dphi)"""
        u = z / self.depth
        d0, d4, d8 = (bernstein(c, u) for c in self.slopes)
        _, a4, a8 = (bernstein(c, u) for c in self.terms)
        return d0 + d4 * c4 + d8 * c8, -4 * a4 * s4 - 8 * a8 * s8

    def radius_at(self, z, phi):
        return self.radius(z, torch.cos(4 * phi), torch.cos(8 * phi))


class RevolvedWall:
    """exact rotationally symmetric wall from torch functions r(z) and dr/dz"""

    def __init__(self, depth, radius_function, slope_function):
        self.depth, self._radius, self._slope = depth, radius_function, slope_function

    def radius(self, z, c4, c8):
        return self._radius(z)

    def gradient(self, z, c4, s4, c8, s8):
        return self._slope(z), torch.zeros_like(z)

    def radius_at(self, z, phi):
        return self._radius(z)


def paraboloid(focal_length, focus_height, max_radius):
    """paraboloid cut where its radius reaches max_radius; depth follows from the aperture"""
    f, h = focal_length, focus_height
    depth = max_radius**2 / (4 * f) - f + h
    radius = lambda z: torch.sqrt(4 * f * (z + f - h))
    return RevolvedWall(depth, radius, lambda z: 2 * f / radius(z))


def ellipsoid(target, base_radius, focus_height, max_radius):
    center = (focus_height + target) / 2
    major = (math.hypot(base_radius, focus_height) + math.hypot(base_radius, target)) / 2
    minor = math.sqrt(major**2 - ((target - focus_height) / 2) ** 2)
    top = center if minor <= max_radius else center - major * math.sqrt(1 - (max_radius / minor) ** 2)
    radius = lambda z: minor * torch.sqrt((1 - ((center - z) / major) ** 2).clamp(min=1e-9))
    return RevolvedWall(top, radius, lambda z: minor**2 * (center - z) / (major**2 * radius(z)))


def cec_profile(source_edge, target_edge, base_radius, max_radius, source_height=DOME_CENTER_HEIGHT):
    """meridional edge-ray wall: an ellipse with foci at a source edge and a target edge, through (base_radius, 0).
    Returns (depth, z, r) sampled on the outer branch, or None if it never reaches a usable depth."""
    f1, f2 = np.array([source_edge, source_height]), np.array([target_edge, SPOT_DISTANCE])
    total = np.hypot(*(np.array([base_radius, 0.0]) - f1)) + np.hypot(*(np.array([base_radius, 0.0]) - f2))
    z = np.linspace(0, (source_height + SPOT_DISTANCE) / 2, 400)  # the ellipse apex is its widest point
    x = np.linspace(0, max_radius, 6001)
    excess = (np.hypot(x[None] - f1[0], z[:, None] - f1[1]) + np.hypot(x[None] - f2[0], z[:, None] - f2[1])) - total
    inside = excess <= 0
    valid = inside.any(axis=1)
    outer = np.where(valid, len(x) - 1 - np.argmax(inside[:, ::-1], axis=1), 0)
    r = x[outer]
    usable = valid & (r <= max_radius) & (r >= MIN_RADIUS - 1e-6)
    stop = np.argmin(usable) if not usable.all() else len(z)
    if stop < 20:
        return None
    return float(z[stop - 1]), z[:stop], r[:stop]


def starting_profiles(goal, max_radius):
    """(name, depth, z, r) candidates, each cut at max_radius; the optimizer fits each and keeps the best-scoring one"""
    profiles = []
    for focus_height in (DOME_CENTER_HEIGHT, 1.2):
        if goal == "throw":
            f_min = (focus_height + math.sqrt(focus_height**2 + MIN_RADIUS**2)) / 2  # meets the board at MIN_RADIUS
            walls = [(f"paraboloid f={f:.2f} focus z={focus_height}", paraboloid(f, focus_height, max_radius))
                     for f in np.linspace(f_min + 1e-3, 14.0, 12)]
        else:
            walls = [(f"ellipsoid base={b:.1f} focus z={focus_height}", ellipsoid(SPOT_DISTANCE, b, focus_height, max_radius))
                     for b in np.linspace(MIN_RADIUS, min(22.0, max_radius), 10)]
        for name, wall in walls:
            if wall.depth >= 5:
                z = np.linspace(0, wall.depth, 400)
                profiles.append((name, wall.depth, z, wall.radius(torch.tensor(z), None, None).numpy()))
    if goal == "spot":
        source_half_width = PITCH + DOME_RADIUS
        for source_edge in (-source_half_width, source_half_width):
            for target_edge in (-SPOT_RADIUS, SPOT_RADIUS):
                for base in np.linspace(MIN_RADIUS, min(22.0, max_radius), 10):
                    result = cec_profile(source_edge, target_edge, base, max_radius)
                    if result and result[0] >= 5:
                        profiles.append((f"cec source {source_edge:+.1f} target {target_edge:+.0f} base={base:.1f}", *result))
    return profiles


def fit_bernstein(z, r, depth, degree, max_radius):
    u = np.asarray(z) / depth
    basis = np.stack([math.comb(degree, i) * u**i * (1 - u) ** (degree - i) for i in range(degree + 1)], axis=1)
    return np.clip(np.linalg.lstsq(basis, np.asarray(r), rcond=None)[0], MIN_RADIUS, max_radius)


def wall_from_parameters(parameters, degree, device, freeform=True):
    """parameters = [depth, coefficients] for a revolved profile, or [depth, row, middle, diagonal] for freeform"""
    n = degree + 1
    if freeform:
        return FreeformWall(parameters[0], parameters[1:1 + n], parameters[1 + n:1 + 2 * n], parameters[1 + 2 * n:], device)
    coefficients = parameters[1:1 + n]
    return FreeformWall(parameters[0], coefficients, coefficients, coefficients, device)
