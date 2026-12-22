"""3D Monte Carlo raytrace of a foil reflector over the flsh 3x3 LED grid, vectorized in torch (GPU when available).

Each LED is an R1.8 mm dome centered 0.35 mm above the board, emitting with the datasheet p12 pattern.
Default source "uniform": each dome has uniform luminance, so from any direction it looks like an evenly lit disc
(rays start on the disc perpendicular to their direction, pushed onto the dome surface). Source "hbot" reproduces
h-bot's model: uniform points on the dome surface, which makes the rim brighter than a uniform-luminance dome allows when seen from above.
Wall reflectance depends on the finish (see MATERIAL_REFLECTANCE), light sent back toward the board is lost,
at most 4 bounces.
Coordinates: mm, z = 0 is the board top, the wall is r = R(z, phi) for 0 <= z <= depth.
"""
import json
import math

import numpy as np
import torch

from .. import ROOT
from . import fast_hit

DOME_RADIUS = 1.8
DOME_CENTER_HEIGHT = 0.35
FOIL_REFLECTANCE = 0.85
# Total visible reflectance by wall finish. The manufacturers' coating notes separate the parts:
# LEDiL "Aluminium metal, Anodized/gloss" and hand-formed aluminium foil lose more light to the
# oxide layer; vacuum metallizations under a protective coat (LEDiL HMDS/lacquer, Khatod
# "APEC + Reflector Coating", Optosource metallized PC) reflect a few percent more.
MATERIAL_REFLECTANCE = {"aluminium": 0.85, "metallized polymer": 0.88}
MAX_BOUNCES = 4
PITCH = 5.0
LED_XY = np.array([(i * PITCH, j * PITCH) for j in (-1, 0, 1) for i in (-1, 0, 1)])
THROW_CONE_DEG = 1.5
SPOT_DISTANCE, SPOT_RADIUS = 75.0, 10.0
_pattern = json.loads((ROOT / "datasheet" / "radiation_pattern.json").read_text())
PATTERN_ANGLE = np.radians(_pattern["angle_deg"])
PATTERN_INTENSITY = np.array(_pattern["relative_intensity"])
_theta = np.linspace(0, np.pi / 2, 4001)
_intensity = np.interp(_theta, PATTERN_ANGLE, PATTERN_INTENSITY)
FLUX_PER_PEAK = np.trapezoid(_intensity * 2 * np.pi * np.sin(_theta), _theta)
_PATTERN_CDF = np.cumsum(_intensity * np.sin(_theta))


def material_reflectance(material):
    return MATERIAL_REFLECTANCE[material]


def pick_device(name="auto"):
    if name != "auto":
        return torch.device(name)
    if torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def sample_rays(count, seed, device, quasi=True, source="uniform", led_xy=LED_XY):
    u = (torch.quasirandom.SobolEngine(5, scramble=True, seed=seed).draw(count, dtype=torch.float64).numpy()
         if quasi else np.random.default_rng(seed).random((count, 5)))
    center = led_xy[np.minimum((u[:, 0] * len(led_xy)).astype(int), len(led_xy) - 1)]
    theta = np.interp(u[:, 3] * _PATTERN_CDF[-1], _PATTERN_CDF, _theta)
    azimuth = 2 * np.pi * u[:, 4]
    d = np.stack([np.sin(theta) * np.cos(azimuth), np.sin(theta) * np.sin(azimuth), np.cos(theta)], axis=1)
    if source == "uniform":
        helper = np.where(np.abs(d[:, 2:3]) < 0.9, [[0.0, 0, 1]], [[1.0, 0, 0]])
        e1 = np.cross(helper, d)
        e1 /= np.linalg.norm(e1, axis=1, keepdims=True)
        e2 = np.cross(d, e1)
        r, angle = DOME_RADIUS * np.sqrt(u[:, 1]), 2 * np.pi * u[:, 2]
        offset = r[:, None] * (np.cos(angle)[:, None] * e1 + np.sin(angle)[:, None] * e2)
        offset += np.sqrt(DOME_RADIUS**2 - r**2)[:, None] * d
        offset[:, 2] = np.maximum(offset[:, 2], 0.0)  # the dome has no lower half
    else:
        cos_polar, polar_azimuth = u[:, 1], 2 * np.pi * u[:, 2]
        sin_polar = np.sqrt(1 - cos_polar**2)
        offset = DOME_RADIUS * np.stack([sin_polar * np.cos(polar_azimuth), sin_polar * np.sin(polar_azimuth), cos_polar], 1)
    origin = np.column_stack([center, np.full(count, DOME_CENTER_HEIGHT)]) + offset
    return tuple(torch.tensor(c, dtype=torch.float32, device=device) for c in (*origin.T, *d.T))


def harmonics(x, y):
    rho2 = (x * x + y * y).clamp(min=1e-12)
    c2, s2 = (x * x - y * y) / rho2, 2 * x * y / rho2
    c4, s4 = 2 * c2 * c2 - 1, 2 * s2 * c2
    return c4, s4, 2 * c4 * c4 - 1, 2 * s4 * c4


def gap_along(wall, ox, oy, oz, tx, ty, z):
    x, y = ox + tx * (z - oz), oy + ty * (z - oz)
    c4, _, c8, _ = harmonics(x, y)
    return torch.sqrt(x * x + y * y) - wall.radius(z, c4, c8)


@torch.no_grad()
def find_hit(wall, ox, oy, oz, tx, ty, samples=64, refine=8):
    """first height where the ray leaves r < R(z, phi) below the rim: march, bisect, then one secant step"""
    fraction = torch.arange(1, samples + 1, device=ox.device, dtype=ox.dtype) / samples
    z = oz[:, None] + (wall.depth - oz).clamp(min=0)[:, None] * fraction
    gap = gap_along(wall, ox[:, None], oy[:, None], oz[:, None], tx[:, None], ty[:, None], z)
    index = torch.arange(samples, device=ox.device).expand_as(gap)
    first = torch.where(gap > 0, index, samples).min(dim=1).values
    hit = first < samples
    first = first.clamp(max=samples - 1)
    high = z.gather(1, first[:, None]).squeeze(1)
    low = torch.where(first == 0, oz, z.gather(1, (first - 1).clamp(min=0)[:, None]).squeeze(1))
    gap_at = lambda height: gap_along(wall, ox, oy, oz, tx, ty, height)
    for _ in range(refine):
        middle = (low + high) / 2
        outside = gap_at(middle) > 0
        high, low = torch.where(outside, middle, high), torch.where(outside, low, middle)
    gap_low, gap_high = gap_at(low), gap_at(high)
    secant = low + (high - low) * (-gap_low / (gap_high - gap_low).clamp(min=1e-12))
    return torch.where((gap_low <= 0) & (gap_high > 0), secant, high), hit


def attach_hit_gradient(wall, ox, oy, oz, tx, ty, z_hit, step=1e-2):
    """one Newton step on the wall equation at the converged hit: same value, implicit-function gradient"""
    with torch.no_grad():
        slope = (gap_along(wall, ox, oy, oz, tx, ty, z_hit + step) - gap_along(wall, ox, oy, oz, tx, ty, z_hit - step)) / (2 * step)
    grazing = slope.abs() < 1e-3  # near-tangent hits would give unbounded gradients
    gap = gap_along(wall, ox, oy, oz, tx, ty, z_hit)
    return z_hit - torch.where(grazing, torch.zeros_like(gap), gap / torch.where(grazing, torch.ones_like(slope), slope))


def trace(wall, rays, reflectance=FOIL_REFLECTANCE, record=False):
    """returns final rays (ox, oy, oz, dx, dy, dz), weights, and per-bounce positions if record"""
    ox, oy, oz, dx, dy, dz = (r.clone() for r in rays)
    weight = torch.ones_like(ox)
    alive = torch.ones_like(ox, dtype=torch.bool)
    path = [(ox.clone(), oy.clone(), oz.clone())] if record else None
    for _ in range(MAX_BOUNCES):
        index = torch.nonzero(alive).squeeze(1)
        if len(index) == 0:
            break
        x0, y0, z0, dx0, dy0, dz0 = ox[index], oy[index], oz[index], dx[index], dy[index], dz[index]
        tx, ty = dx0 / dz0.clamp(min=1e-6), dy0 / dz0.clamp(min=1e-6)
        z_hit, hit = (fast_hit.find_hit if fast_hit.available(wall, ox.device) else find_hit)(wall, x0, y0, z0, tx, ty)
        if torch.is_grad_enabled():
            z_hit = attach_hit_gradient(wall, x0, y0, z0, tx, ty, z_hit)
        x_hit, y_hit = x0 + tx * (z_hit - z0), y0 + ty * (z_hit - z0)
        rho2 = (x_hit * x_hit + y_hit * y_hit).clamp(min=1e-12)
        rho = torch.sqrt(rho2)
        c4, s4, c8, s8 = harmonics(x_hit, y_hit)
        radius_z, radius_phi = wall.gradient(z_hit, c4, s4, c8, s8)
        nx, ny, nz = x_hit / rho + radius_phi * y_hit / rho2, y_hit / rho - radius_phi * x_hit / rho2, -radius_z
        norm = torch.sqrt(nx * nx + ny * ny + nz * nz)
        nx, ny, nz = nx / norm, ny / norm, nz / norm
        dot = dx0 * nx + dy0 * ny + dz0 * nz
        new = (dx0 - 2 * dot * nx, dy0 - 2 * dot * ny, dz0 - 2 * dot * nz)
        keep = hit & (new[2] > 0)
        reflected = torch.where(hit, weight[index] * reflectance, weight[index])
        weight[index] = torch.where(hit & ~keep, torch.zeros_like(reflected), reflected)
        alive[index] = keep
        for array, value, old in ((ox, x_hit, x0), (oy, y_hit, y0), (oz, z_hit, z0), (dx, new[0], dx0), (dy, new[1], dy0), (dz, new[2], dz0)):
            array[index] = torch.where(keep, value, old)
        if path is not None:
            path.append((ox.clone(), oy.clone(), oz.clone()))
    weight = torch.where(alive, torch.zeros_like(weight), weight)
    return (ox, oy, oz, dx, dy, dz), weight, path


def bare_on_axis_intensity():
    """on-axis intensity per unit emitted flux of the bare LEDs"""
    return 1 / float(FLUX_PER_PEAK)


def _window_solid_angle(width_deg):
    sigma = math.radians(width_deg)
    return float(np.trapezoid(np.exp(-np.sin(_theta) ** 2 / (2 * sigma**2)) * 2 * np.pi * np.sin(_theta), _theta))


def soft_throw_gain(state, weight, width_deg=THROW_CONE_DEG):
    """on-axis intensity through a Gaussian window in sin(theta), relative to bare LEDs (differentiable)"""
    sin2 = state[3] ** 2 + state[4] ** 2
    window = torch.exp(-sin2 / (2 * math.radians(width_deg) ** 2))
    return (weight * window).sum() / len(weight) / _window_solid_angle(width_deg) / bare_on_axis_intensity()


def landing_radius(state, distance=SPOT_DISTANCE):
    ox, oy, oz, dx, dy, dz = state
    t = (distance - oz) / dz.clamp(min=1e-6)
    radius = torch.sqrt((ox + dx * t) ** 2 + (oy + dy * t) ** 2 + 1e-12)
    return torch.where(dz > 1e-6, radius, torch.full_like(radius, 1e9))


def soft_spot_fraction(state, weight, soft_edge=0.5):
    return (weight * torch.sigmoid((SPOT_RADIUS - landing_radius(state)) / soft_edge)).sum() / len(weight)


def metrics(state, weight):
    count, dz = len(weight), state[5]
    within_cone = lambda deg: float((weight * (dz >= math.cos(math.radians(deg)))).sum()) / count
    radius = landing_radius(state)
    cone = 2 * math.pi * (1 - math.cos(math.radians(THROW_CONE_DEG)))
    return {"throw_gain": within_cone(THROW_CONE_DEG) / cone / bare_on_axis_intensity(),
            "soft_throw_gain": float(soft_throw_gain(state, weight)),
            "flux_within_5deg": within_cone(5), "flux_within_10deg": within_cone(10),
            "spot_fraction": float((weight * (radius <= SPOT_RADIUS)).sum()) / count,
            "soft_spot_fraction": float(soft_spot_fraction(state, weight)),
            "flux_out": float(weight.sum()) / count}
