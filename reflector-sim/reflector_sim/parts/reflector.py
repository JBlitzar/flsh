"""Revolved reflector profiles: load a section as (z, r) and trace it over the 3x3 LED board.

A profile is a surface of revolution r(z), measured from the bottom lip (z = 0) to the rim.
Use --base-height to place the lip above the board. The first point is the lip opening; rays
that reach the lip plane outside that radius are blocked.
"""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
import torch

from ..core import optics


class ProfileWall:
    """revolved piecewise-linear r(z); wall z = 0 is the bottom lip"""

    def __init__(self, z, r, name="reflector", device=None):
        z, r = np.asarray(z, dtype=float), np.asarray(r, dtype=float)
        if len(z) != len(r) or len(z) < 2:
            raise ValueError("profile needs at least two matching z/r points")
        if not np.all(np.isfinite(z)) or not np.all(np.isfinite(r)) or np.any(r <= 0):
            raise ValueError("profile z/r must be finite and r must be positive")
        order = np.argsort(z)
        z, r = z[order], r[order]
        if np.any(np.diff(z) <= 0):
            raise ValueError("profile z values must be unique")
        device = torch.device(device) if device is not None else torch.device("cpu")
        self.lip_height = float(z[0])
        self.z = torch.tensor(z - z[0], dtype=torch.float32, device=device)
        self.r = torch.tensor(r, dtype=torch.float32, device=device)
        self.slopes = (self.r[1:] - self.r[:-1]) / (self.z[1:] - self.z[:-1])
        self.depth = float(self.z[-1])
        self.name = name

    def _segment(self, z):
        if not torch.is_tensor(z):
            z = torch.as_tensor(z, dtype=torch.float32, device=self.z.device)
        return (torch.searchsorted(self.z, z.contiguous()) - 1).clamp(0, len(self.slopes) - 1)

    def radius(self, z, c4=None, c8=None):
        i = self._segment(z)
        return self.r[i] + self.slopes[i] * (z - self.z[i])

    def slope(self, z):
        return self.slopes[self._segment(z)]

    def gradient(self, z, c4, s4, c8, s8):
        return self.slope(z), torch.zeros_like(z)

    def radius_at(self, z, phi):
        return self.radius(z)


def trace(wall, rays, reflectance=optics.FOIL_REFLECTANCE, record=False):
    """optics.trace in board coordinates; rays below the lip advance to its plane and are lost
    if they reach it outside the lip radius (base underside or recess wall)"""
    ox, oy, oz, dx, dy, dz = rays
    rise = (wall.lip_height - oz).clamp(min=0)
    lip_x = ox + dx / dz.clamp(min=1e-6) * rise
    lip_y = oy + dy / dz.clamp(min=1e-6) * rise
    blocked = torch.hypot(lip_x, lip_y) > wall.r[0]
    start = (lip_x, lip_y, oz + rise - wall.lip_height, dx, dy, dz)
    state, weight, path = optics.trace(wall, start, reflectance=reflectance, record=record)
    state = (state[0], state[1], state[2] + wall.lip_height, state[3], state[4], state[5])
    if record:
        path = [(ox.clone(), oy.clone(), oz.clone())] + [(x, y, z + wall.lip_height) for x, y, z in path]
    return state, torch.where(blocked, torch.zeros_like(weight), weight), path


def reflective_profile(wall):
    """(radius, z) of the reflective surface in board coordinates"""
    return wall.r.cpu().numpy(), (wall.z + wall.lip_height).cpu().numpy()


def load_profile(path):
    """read a CSV with z and r columns; header names may be z_mm/r_mm, z/r, or omitted"""
    with open(path, newline="") as handle:
        rows = [row for row in csv.reader(handle) if row and not row[0].lstrip().startswith("#")]
    if len(rows) < 2:
        raise ValueError(f"no profile rows in {path}")
    try:
        values = np.array(rows, dtype=float)
        return values[:, 0], values[:, 1]
    except ValueError:
        header = [cell.strip().lower() for cell in rows[0]]
        z_col = next((i for i, cell in enumerate(header) if cell.startswith("z")), None)
        r_col = next((i for i, cell in enumerate(header) if cell.startswith("r")), None)
        if z_col is None or r_col is None:
            raise ValueError(f"{path}: expected z and r columns")
        values = np.array(rows[1:], dtype=float)
        return values[:, z_col], values[:, r_col]


def main():
    parser = argparse.ArgumentParser(description="Trace a revolved reflector profile over the LED board.")
    parser.add_argument("profile", help="CSV with z (height above lip) and r (radius) in mm")
    parser.add_argument("--name", default=None, help="label for the reflector")
    parser.add_argument("--base-height", type=float, default=0.0, help="lip height above the board in mm")
    parser.add_argument("--rays", type=int, default=400_000)
    parser.add_argument("--reflectance", type=float, default=optics.FOIL_REFLECTANCE)
    parser.add_argument("--device", default="auto", help="mps|cuda|cpu")
    args = parser.parse_args()

    device = optics.pick_device(args.device)
    z, r = load_profile(args.profile)
    wall = ProfileWall(z + args.base_height, r, name=args.name or args.profile, device=device)
    rays = optics.sample_rays(args.rays, 101, device, source="uniform")
    state, weight, _ = trace(wall, rays, reflectance=args.reflectance)
    metrics = optics.metrics(state, weight)
    result = {"name": wall.name, "lip_height_mm": wall.lip_height, "depth_mm": wall.depth, **metrics}
    print(json.dumps(result, indent=1))
    import farfield

    folder = Path(__file__).resolve().parents[2] / "output" / Path(args.profile).stem
    folder.mkdir(parents=True, exist_ok=True)
    farfield.plot({wall.name: (state, weight)}, folder / "distribution3d.png", wall.name)


if __name__ == "__main__":
    main()
