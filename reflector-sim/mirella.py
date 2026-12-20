"""LEDiL F15558_MIRELLA-G2-S reflector as a surface of revolution for optics.trace.

Profile source: section A-A of LEDiL's drawing (A3, scale 1:1, so 1 PDF point = 25.4/72 mm), vertex coordinates
in PDF points read with PyMuPDF page.get_drawings(). The reflective surface is drawn as five straight conical
bands whose boundaries show as horizontal edges across the section. Heights are measured from the base datum
plane (bottom of the base ring, r 10.35-12.36 mm), from which LEDiL's 22.58 mm overall height is dimensioned;
the snap feet reach 1.03 mm below it. The Ø17.6 mm bottom lip sits 0.90 mm above the datum over a Ø20.6 mm recess.
usage: uv run --script mirella.py [drawing.pdf]   # re-checks the vertex table, writes output/mirella/profile_check.png
"""
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch

import optics

DRAWING_URL = ("https://www.ledil.com/data/prod/Mirella/15558/"
               "F15558_MIRELLA-G2-S_001_MechanicalDrawing_002.pdf")
POINT_MM = 25.4 / 72
AXIS_X_PT = 921.35
DATUM_Y_PT = 457.89
FEET_Y_PT = 460.82
RECESS_X_PT = 892.16
SECTION_BOX_PT = (840, 385, 1000, 470)
LEFT_PT = [(896.41, 455.34), (893.53, 450.76), (886.93, 439.37), (878.50, 422.18), (872.62, 408.01), (868.98, 398.55)]
RIGHT_PT = [(946.30, 455.34), (949.18, 450.76), (955.77, 439.37), (964.21, 422.18), (970.08, 408.01), (973.72, 398.55)]
FEET_HEIGHT = (FEET_Y_PT - DATUM_Y_PT) * POINT_MM
RECESS_RADIUS = (AXIS_X_PT - RECESS_X_PT) * POINT_MM


def profile():
    """(height above the datum plane, radius) of the reflective surface in mm, both section sides averaged"""
    left, right = np.array(LEFT_PT), np.array(RIGHT_PT)
    z = (DATUM_Y_PT - left[:, 1]) * POINT_MM
    r = ((AXIS_X_PT - left[:, 0]) + (right[:, 0] - AXIS_X_PT)) / 2 * POINT_MM
    return z, r


class MirellaWall:
    """revolved piecewise-linear r(z); wall z = 0 is the bottom lip, which sits at board height lip_height"""

    def __init__(self, base_height, device):
        z, r = profile()
        self.base_height = base_height
        self.lip_height = float(base_height + z[0])
        self.z = torch.tensor(z - z[0], dtype=torch.float32, device=device)
        self.r = torch.tensor(r, dtype=torch.float32, device=device)
        self.slopes = (self.r[1:] - self.r[:-1]) / (self.z[1:] - self.z[:-1])
        self.depth = float(self.z[-1])
        self.name = f"MIRELLA base={base_height:.2f}"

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
    z, r = profile()
    return r, z + wall.base_height


def outline(wall):
    """board-coordinate (radius, z) of the right half: recess, lip, reflective bands"""
    z, r = profile()
    base = wall.base_height
    return np.r_[RECESS_RADIUS + 2, RECESS_RADIUS, RECESS_RADIUS, r], np.r_[base, base, wall.lip_height, z + base]


def check_drawing(pdf_path):
    import pymupdf as fitz

    page = fitz.open(pdf_path)[0]
    segments = [(item[1], item[2]) for d in page.get_drawings() if abs((d.get("width") or 0) - 0.99) < 0.05
                for item in d["items"] if item[0] == "l"]
    for side in (LEFT_PT, RIGHT_PT):
        for a, b in zip(side[:-1], side[1:]):
            matches = [s for s in segments if {(round(p.x, 2), round(p.y, 2)) for p in s} == {a, b}]
            print(f"band {a} -> {b}: {'one straight line' if len(matches) == 1 else f'{len(matches)} matches'}")
    x0, y0, x1, y1 = SECTION_BOX_PT
    pixmap = page.get_pixmap(clip=fitz.Rect(*SECTION_BOX_PT), dpi=600)
    folder = Path(__file__).parent / "output" / "mirella"
    folder.mkdir(parents=True, exist_ok=True)
    pixmap.save(folder / "section.png")
    figure, axis = plt.subplots(figsize=(9, 5))
    axis.imshow(plt.imread(folder / "section.png"), extent=[(x0 - AXIS_X_PT) * POINT_MM, (x1 - AXIS_X_PT) * POINT_MM,
                                                            (DATUM_Y_PT - y1) * POINT_MM, (DATUM_Y_PT - y0) * POINT_MM])
    z, r = profile()
    for sign in (-1, 1):
        axis.plot(sign * r, z, "o-", color="tab:red", ms=3, lw=1, alpha=0.8)
    axis.axhline(0, color="tab:blue", lw=0.8, ls="--")
    axis.set(xlabel="r (mm)", ylabel="height above datum (mm)", title="MIRELLA-G2-S section A-A with extracted profile")
    figure.tight_layout()
    figure.savefig(folder / "profile_check.png", dpi=150)
    (folder / "section.png").unlink()
    print(f"wrote {folder / 'profile_check.png'}")


if __name__ == "__main__":
    check_drawing(sys.argv[1] if len(sys.argv) > 1 else "/tmp/mirella/mech2.pdf")
    for height, radius in zip(*profile()):
        print(f"z={height:6.3f} mm  r={radius:6.3f} mm")
    print(f"feet {FEET_HEIGHT:.3f} mm below datum, recess radius {RECESS_RADIUS:.3f} mm")
