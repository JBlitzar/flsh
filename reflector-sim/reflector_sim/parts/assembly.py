"""Exact ray intersections with separate, finite revolved polyline surfaces."""
import torch

from ..core import optics


class Assembly:
    def __init__(self, surfaces, device: str | torch.device = "cpu"):
        segments, coatings = [], []
        for points, coating in surfaces:
            points = torch.as_tensor(points, dtype=torch.float32, device=device)
            if (points.ndim != 2 or points.shape[1] != 2 or len(points) < 2
                    or not torch.isfinite(points).all() or (points[:, 1] <= 0).any()):
                raise ValueError("surfaces need finite (z, positive radius) points")
            if not 0 <= coating <= 1:
                raise ValueError("coating must be between 0 and 1")
            pairs = torch.stack((points[:-1], points[1:]), dim=1)
            if ((pairs[:, 1] - pairs[:, 0]).abs().sum(dim=1) == 0).any():
                raise ValueError("surface segments must have nonzero length")
            segments.append(pairs)
            coatings.extend([coating] * len(pairs))
        if not segments:
            raise ValueError("assembly needs at least one surface")
        self.segments = torch.cat(segments)
        self.coatings = torch.tensor(coatings, dtype=torch.float32, device=device)

    def first_hit(self, rays):
        ox, oy, oz, dx, dy, dz = (v[:, None] for v in rays)
        za, ra = self.segments[:, 0].T
        zb, rb = self.segments[:, 1].T
        horizontal = (zb - za).abs() < 1e-8
        slope = (rb - ra) / torch.where(horizontal, torch.ones_like(za), zb - za)
        radius = ra + slope * (oz - za)
        a = dx * dx + dy * dy - (slope * dz) ** 2
        b = ox * dx + oy * dy - radius * slope * dz
        c = ox * ox + oy * oy - radius * radius
        discriminant = b * b - a * c
        root = discriminant.clamp(min=0).sqrt()
        q = -b - torch.where(b >= 0, root, -root)
        safe_a = torch.where(a.abs() > 1e-8, a, torch.ones_like(a))
        safe_q = torch.where(q.abs() > 1e-12, q, torch.ones_like(q))
        linear = -c / torch.where(b.abs() > 1e-12, 2 * b, torch.ones_like(b))
        t1 = torch.where(a.abs() > 1e-8, q / safe_a, linear)
        t2 = torch.where(a.abs() > 1e-8, c / safe_q, linear)
        plane_t = (za - oz) / torch.where(dz.abs() > 1e-12, dz, torch.ones_like(dz))
        candidates = []
        for t in (t1, t2):
            z = oz + t * dz
            valid = ((discriminant >= 0) & ((a.abs() > 1e-8) | (b.abs() > 1e-12))
                     & (z >= torch.minimum(za, zb) - 1e-5)
                     & (z <= torch.maximum(za, zb) + 1e-5))
            t = torch.where(horizontal, plane_t, t)
            r = torch.hypot(ox + t * dx, oy + t * dy)
            plane_valid = ((dz.abs() > 1e-12) & (r >= torch.minimum(ra, rb))
                           & (r <= torch.maximum(ra, rb)))
            valid = torch.where(horizontal, plane_valid, valid) & (t > 1e-4)
            candidates.append(torch.where(valid, t, torch.inf))
        distance, index = torch.minimum(*candidates).min(dim=1)
        return distance, index, slope, horizontal


@torch.no_grad()
def trace(assembly, rays, reflectance=optics.FOIL_REFLECTANCE, record=False, max_bounces=8):
    state = [v.clone() for v in rays]
    weight = torch.ones_like(state[0])
    alive = torch.ones_like(weight, dtype=torch.bool)
    path = [tuple(v.clone() for v in state[:3])] if record else None
    for bounce in range(max_bounces + 1):
        active = torch.nonzero(alive).flatten()
        if len(active) == 0:
            break
        current = [v[active] for v in state]
        distance, segment, slopes, horizontal = assembly.first_hit(current)
        hit = distance.isfinite()
        board = torch.where(current[5] < -1e-8, -current[2] / current[5], torch.inf)
        lost = (board >= 0) & (board < distance)
        weight[active[lost]] = 0
        hit &= ~lost
        alive[active] = False
        if bounce == max_bounces:
            weight[active[hit]] = 0
            break
        target = active[hit]
        if len(target) == 0:
            continue
        selected = segment[hit]
        x, y, z = [current[i][hit] + distance[hit] * current[i + 3][hit] for i in range(3)]
        rho = torch.hypot(x, y).clamp(min=1e-12)
        plane = horizontal[selected]
        nx = torch.where(plane, 0, x / rho)
        ny = torch.where(plane, 0, y / rho)
        nz = torch.where(plane, torch.ones_like(x), -slopes[selected])
        norm = torch.sqrt(nx * nx + ny * ny + nz * nz)
        nx, ny, nz = nx / norm, ny / norm, nz / norm
        dot = current[3][hit] * nx + current[4][hit] * ny + current[5][hit] * nz
        direction = [current[i + 3][hit] - 2 * dot * n for i, n in enumerate((nx, ny, nz))]
        for array, value in zip(state, (x, y, z, *direction)):
            array[target] = value
        weight[target] *= reflectance * assembly.coatings[selected]
        alive[target] = weight[target] > 0
        if path is not None:
            path.append(tuple(v.clone() for v in state[:3]))
    return tuple(state), weight, path
