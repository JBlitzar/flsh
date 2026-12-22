"""Revolved reflector profiles: load a section as (z, r) and trace it over the 3x3 LED board.

A profile is a surface of revolution r(z), measured from the bottom lip (z = 0) to the rim.
Use --base-height to place the lip above the board. The first point is the lip opening; rays
that reach the lip plane outside that radius are blocked.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from typing import NotRequired, TypedDict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pymupdf
import torch

from .. import ROOT
from ..core import optics
from ..core import farfield


class CheckView(TypedDict):
    file: str
    page: int
    xref: int
    width_mm: float
    anchors: NotRequired[tuple[int, int, int, int]]
    crop: NotRequired[tuple[int, int, int, int]]
    rot: NotRequired[int]

# side-view drawings for the profile checks. "anchors" (rim row, flange left/right px, base
# row) are measured once and committed where the view is not uniformly scaled or is cropped
# (the br062 side view loses its bottom); views with "crop"/"rot" instead rely on the
# auto-detected bounding box after stripping long dimension lines.
CHECK_VIEWS: dict[str, CheckView] = {
    "br075": {"file": "br075.pdf", "page": 3, "xref": 33, "width_mm": 74.50,
              "anchors": (12, 5, 214, 195)},
    "br062": {"file": "br062.pdf", "page": 3, "xref": 32, "width_mm": 62.0,
              "anchors": (330, 32, 260, 502)},
    "hg085": {"file": "hg085.pdf", "page": 3, "xref": 13, "width_mm": 85.0,
              "crop": (520, 20, 850, 600), "rot": 1},
}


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
    if path is not None:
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


def plot_check(stem, folder):
    """overlay a profiles/<stem>.csv wall on its datasheet side view at the committed anchors"""
    from .fetch_datasheets import SHEETS

    spec = CHECK_VIEWS[stem]
    drawing = ROOT / "datasheets" / spec["file"]
    if hashlib.sha256(drawing.read_bytes()).hexdigest() != SHEETS[spec["file"]][1]:
        raise ValueError(f"{drawing}: hash changed; recheck the overlay")
    doc = pymupdf.open(drawing)
    pix = pymupdf.Pixmap(doc, spec["xref"])
    if pix.n > 3:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3].mean(axis=2)
    if "anchors" in spec:
        rim_row, left, right, base_row = spec["anchors"]
    else:
        if "crop" in spec:
            c = spec["crop"]
            image = image[c[1]:c[3], c[0]:c[2]]
        if "rot" in spec:
            image = np.rot90(image, spec["rot"])
        dark = image < 128
        dark[:3, :] = dark[-3:, :] = dark[:, :3] = dark[:, -3:] = False  # drawing frame
        # drop long, nearly-continuous dimension/extension lines so the bounding box is the part
        height, width = dark.shape
        for lines, other in ((dark.T, height), (dark, width)):
            for i, line in enumerate(lines):
                cols = np.flatnonzero(line)
                if len(cols) and cols[-1] - cols[0] > 0.7 * other and line.sum() / (cols[-1] - cols[0]) > 0.8:
                    lines[i] = False
        rows_any = np.nonzero(dark.sum(axis=1) >= 0.1 * dark.sum(axis=1).max())[0]
        cols_any = np.nonzero(dark.sum(axis=0) >= 0.1 * dark.sum(axis=0).max())[0]
        top, bottom = rows_any[0], rows_any[-1]
        left, right = cols_any[0], cols_any[-1]
        rim_row, base_row = top, bottom
    axis = (left + right) / 2
    px_mm = (right - left) / spec["width_mm"]
    z, r = load_profile(ROOT / "profiles" / f"{stem}.csv")
    z = z - z[0]
    depth = z[-1]
    figure, axis_ = plt.subplots(figsize=(6, 8))
    axis_.imshow(image, cmap="gray")
    for sign in (-1, 1):
        axis_.plot(axis + sign * r * px_mm, rim_row + (depth - z) * (base_row - rim_row) / depth,
                   "r-", lw=1.2, label="profile" if sign == -1 else None)
    axis_.set(title=f"{stem}: profile over {spec['file']} side view", xlabel="px", ylabel="px")
    axis_.legend()
    figure.tight_layout()
    figure.savefig(Path(folder) / "profile_check.png", dpi=150)
    plt.close(figure)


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
    folder = Path(__file__).resolve().parents[2] / "output" / Path(args.profile).stem
    folder.mkdir(parents=True, exist_ok=True)
    farfield.plot({wall.name: (state, weight)}, folder / "distribution3d.png", wall.name)
    if Path(args.profile).stem in CHECK_VIEWS:
        plot_check(Path(args.profile).stem, folder)


if __name__ == "__main__":
    main()
