"""Planar (2D slice) Monte Carlo raytrace of a foil reflector over one line of flsh LEDs, in torch.

Light model follows h-bot's flsh-reflector sim: each LED dome (R1.8 mm, center 0.35 mm above the
board) emits from uniform points on its surface with the datasheet p12 pattern, foil reflects 85%,
light sent back toward the board is lost, at most 4 bounces. In a planar slice the in-plane ray
density per angle is I(theta), without the 3D sin(theta) factor.
Coordinates: mm, z = 0 is the board top, mirrored walls at x = +-w(z) for 0 <= z <= depth.
"""
import json
import math
from pathlib import Path

import numpy as np
import torch

DOME_RADIUS = 1.8
DOME_CENTER_HEIGHT = 0.35
FOCUS_HEIGHT = 1.2  # mean dome surface height, used as each LED's optical center
FOIL_REFLECTANCE = 0.85
MAX_BOUNCES = 4
MIN_HALF_WIDTH = 12.5  # 1206 caps reach 11.4 mm from center
MAX_HALF_WIDTH = 30.0
PITCH = 5.0
SLICES = {"row": np.array([-1.0, 0.0, 1.0]) * PITCH,
          "diagonal": np.array([-1.0, 0.0, 1.0]) * PITCH * math.sqrt(2)}
_pattern = json.loads((Path(__file__).parent / "datasheet" / "radiation_pattern.json").read_text())
PATTERN_ANGLE = np.radians(_pattern["angle_deg"])
PATTERN_INTENSITY = np.array(_pattern["relative_intensity"])


def pick_device(name="auto"):
    if name != "auto":
        return torch.device(name)
    if torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def pattern(theta):
    return np.interp(np.abs(theta), PATTERN_ANGLE, PATTERN_INTENSITY)


def bare_on_axis_intensity():
    """in-plane flux per radian on axis for one bare LED emitting unit flux"""
    theta = np.linspace(-np.pi / 2, np.pi / 2, 4001)
    return 1 / np.trapezoid(pattern(theta), theta)


def sample_rays(led_x, count, seed, device, quasi=False):
    """quasi=True draws a scrambled Sobol set over (LED, dome point, angle) instead of iid samples"""
    fine = np.linspace(-np.pi / 2, np.pi / 2, 4001)
    cumulative = np.cumsum(pattern(fine))
    if quasi:
        u = torch.quasirandom.SobolEngine(3, scramble=True, seed=seed).draw(count, dtype=torch.float64).numpy()
        center = led_x[np.minimum((u[:, 0] * len(led_x)).astype(int), len(led_x) - 1)]
        dome_angle = (u[:, 1] - 0.5) * np.pi
        theta = np.interp(u[:, 2] * cumulative[-1], cumulative, fine)
    else:
        rng = np.random.default_rng(seed)
        center = rng.choice(led_x, count)
        dome_angle = rng.uniform(-np.pi / 2, np.pi / 2, count)
        theta = np.interp(rng.random(count) * cumulative[-1], cumulative, fine)
    columns = (center + DOME_RADIUS * np.sin(dome_angle), DOME_CENTER_HEIGHT + DOME_RADIUS * np.cos(dome_angle),
               np.sin(theta), np.cos(theta))
    return tuple(torch.tensor(c, dtype=torch.float32, device=device) for c in columns)


def bernstein(coefficients, u):
    points = list(coefficients)
    while len(points) > 1:
        points = [p + (q - p) * u for p, q in zip(points[:-1], points[1:])]
    return points[0]


class BernsteinWall:
    def __init__(self, depth, coefficients, device):
        self.depth = depth if torch.is_tensor(depth) else float(depth)
        c = coefficients if torch.is_tensor(coefficients) else torch.as_tensor(
            np.asarray(coefficients, dtype=np.float32), device=device)
        self.coefficients = list(c)
        self.slope_coefficients = list((c[1:] - c[:-1]) * ((len(c) - 1) / self.depth))

    def half_width(self, z):
        return bernstein(self.coefficients, z / self.depth)

    def slope(self, z):
        return bernstein(self.slope_coefficients, z / self.depth)


@torch.no_grad()
def find_hit(wall, ox, oz, dx, dz, samples=64, refine=8):
    """first height z where the ray crosses |x| = w(z) below the rim, by marching then bisection"""
    tangent = dx / dz.clamp(min=1e-6)
    fraction = torch.arange(1, samples + 1, device=ox.device, dtype=ox.dtype) / samples
    z = oz[:, None] + (wall.depth - oz).clamp(min=0)[:, None] * fraction
    gap = (ox[:, None] + tangent[:, None] * (z - oz[:, None])).abs() - wall.half_width(z)
    index = torch.arange(samples, device=ox.device).expand_as(gap)
    first = torch.where(gap > 0, index, samples).min(dim=1).values
    hit = first < samples
    first = first.clamp(max=samples - 1)
    high = z.gather(1, first[:, None]).squeeze(1)
    low = torch.where(first == 0, oz, z.gather(1, (first - 1).clamp(min=0)[:, None]).squeeze(1))
    gap_at = lambda height: (ox + tangent * (height - oz)).abs() - wall.half_width(height)
    for _ in range(refine):
        middle = (low + high) / 2
        outside = gap_at(middle) > 0
        high, low = torch.where(outside, middle, high), torch.where(outside, low, middle)
    gap_low, gap_high = gap_at(low), gap_at(high)
    secant = low + (high - low) * (-gap_low / (gap_high - gap_low).clamp(min=1e-12))
    return torch.where((gap_low <= 0) & (gap_high > 0), secant, high), hit


def attach_hit_gradient(wall, ox, oz, dx, dz, z_hit):
    """one Newton step on the wall equation at the converged hit: same value, implicit-function gradient"""
    tangent = dx / dz.clamp(min=1e-6)
    side = torch.sign((ox + tangent * (z_hit - oz)).detach())
    gap = side * (ox + tangent * (z_hit - oz)) - wall.half_width(z_hit)
    gap_slope = side * tangent - wall.slope(z_hit)
    grazing = gap_slope.abs() < 1e-3  # near-tangent hits would give unbounded gradients
    return z_hit - torch.where(grazing, torch.zeros_like(gap), gap / torch.where(grazing, torch.ones_like(gap), gap_slope))


def trace(wall, rays, record=False):
    """returns final (ox, oz, dx, dz), weight, and per-bounce origins if record"""
    ox, oz, dx, dz = (r.clone() for r in rays)
    weight = torch.ones_like(ox)
    alive = torch.ones_like(ox, dtype=torch.bool)
    path = [(ox.clone(), oz.clone())] if record else None
    for _ in range(MAX_BOUNCES):
        index = torch.nonzero(alive).squeeze(1)
        if len(index) == 0:
            break
        x0, z0, dx0, dz0 = ox[index], oz[index], dx[index], dz[index]
        z_hit, hit = find_hit(wall, x0, z0, dx0, dz0)
        if torch.is_grad_enabled():
            z_hit = attach_hit_gradient(wall, x0, z0, dx0, dz0, z_hit)
        x_hit = x0 + dx0 / dz0.clamp(min=1e-6) * (z_hit - z0)
        normal_x, normal_z = torch.sign(x_hit), -wall.slope(z_hit)
        norm = torch.sqrt(normal_x**2 + normal_z**2)
        normal_x, normal_z = normal_x / norm, normal_z / norm
        dot = dx0 * normal_x + dz0 * normal_z
        new_dx, new_dz = dx0 - 2 * dot * normal_x, dz0 - 2 * dot * normal_z
        keep = hit & (new_dz > 0)
        reflected_weight = torch.where(hit, weight[index] * FOIL_REFLECTANCE, weight[index])
        weight[index] = torch.where(hit & ~keep, torch.zeros_like(reflected_weight), reflected_weight)
        alive[index] = keep
        ox[index], oz[index] = torch.where(keep, x_hit, x0), torch.where(keep, z_hit, z0)
        dx[index], dz[index] = torch.where(keep, new_dx, dx0), torch.where(keep, new_dz, dz0)
        if record:
            path.append((ox.clone(), oz.clone()))
    weight = torch.where(alive, torch.zeros_like(weight), weight)
    return (ox, oz, dx, dz), weight, path


def soft_throw_gain(state, weight, soft_width_deg=2.0):
    """on-axis intensity seen through a Gaussian window, relative to bare LEDs (differentiable tensor)"""
    angle = torch.rad2deg(torch.atan2(state[2], state[3]))
    window = torch.exp(-0.5 * (angle / soft_width_deg) ** 2)
    return (weight * window).sum() / len(weight) / (math.sqrt(2 * math.pi) * math.radians(soft_width_deg)) / bare_on_axis_intensity()


def soft_spot_fraction(state, weight, target=75.0, half_width=10.0, soft_edge=0.5):
    x = landing_x(state, target).abs()
    return (weight * torch.sigmoid((half_width - x) / soft_edge)).sum() / len(weight)


def throw_metrics(state, weight):
    _, _, dx, dz = state
    angle = torch.rad2deg(torch.atan2(dx, dz))
    count, bare = len(weight), bare_on_axis_intensity()
    within = lambda limit: float((weight * (angle.abs() <= limit)).sum()) / count
    return {"throw_gain": within(2.0) / math.radians(4.0) / bare,
            "soft_throw_gain": float(soft_throw_gain(state, weight)),
            "flux_within_5deg": within(5.0), "flux_within_10deg": within(10.0),
            "flux_out": float(weight.sum()) / count}


def landing_x(state, target):
    ox, oz, dx, dz = state
    return torch.where(dz > 1e-6, ox + dx / dz.clamp(min=1e-6) * (target - oz), torch.full_like(ox, 1e9))


def spot_metrics(state, weight, target=75.0, half_width=10.0):
    x = landing_x(state, target).abs()
    count = len(weight)
    return {"spot_fraction": float((weight * (x <= half_width)).sum()) / count,
            "soft_spot_fraction": float(soft_spot_fraction(state, weight, target, half_width)),
            "flux_within_5mm": float((weight * (x <= 5)).sum()) / count,
            "flux_out": float(weight.sum()) / count}


def bare_metrics(rays):
    weight = torch.ones_like(rays[0])
    return {**throw_metrics(rays, weight), **spot_metrics(rays, weight)}
