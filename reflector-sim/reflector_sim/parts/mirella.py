"""LEDiL F15558_MIRELLA-G2-S reflector as a surface of revolution for optics.trace.

Profile source: section A-A of LEDiL's drawing (A3, scale 1:1, so 1 PDF point = 25.4/72 mm), vertex coordinates
in PDF points read with PyMuPDF page.get_drawings(). The reflective surface is drawn as five straight conical
bands whose boundaries show as horizontal edges across the section. Heights are measured from the base datum
plane (bottom of the base ring, r 10.35-12.36 mm), from which LEDiL's 22.58 mm overall height is dimensioned;
the snap feet reach 1.03 mm below it. The Ø17.6 mm bottom lip sits 0.90 mm above the datum over a Ø20.6 mm recess.
usage: uv run reflector mirella [drawing.pdf]   # re-checks the vertex table, writes output/mirella/summary.json,
                                                # profile.csv, profile_check.png and distribution3d.png
"""
import json
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from .. import ROOT
from ..core import farfield
from ..core import optics
from .fetch_datasheets import SHEETS, digest
from .ledil import fwhm_deg
from .reflector import ProfileWall, reflective_profile, trace as profile_trace

DRAWING_URL = ("https://www.ledil.com/data/prod/Mirella/15558/"
               "F15558_MIRELLA-G2-S_001_MechanicalDrawing_002.pdf")
MATERIAL = "metallized polymer"  # LEDiL datasheet: "PC metal"
REFLECTANCE = optics.material_reflectance(MATERIAL)
DEFAULT_DRAWING = ROOT / "datasheets" / "mirella_mechanical.pdf"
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


class MirellaWall(ProfileWall):
    """revolved piecewise-linear r(z); wall z = 0 is the bottom lip, which sits at board height lip_height"""

    def __init__(self, base_height, device):
        z, r = profile()
        self.base_height = base_height
        super().__init__(z + base_height, r, name=f"MIRELLA base={base_height:.2f}", device=device)


def trace(wall, rays, reflectance=REFLECTANCE, record=False):
    return profile_trace(wall, rays, reflectance=reflectance, record=record)


def outline(wall):
    """board-coordinate (radius, z) of the right half: recess, lip, reflective bands"""
    z, r = profile()
    base = wall.base_height
    return np.r_[RECESS_RADIUS + 2, RECESS_RADIUS, RECESS_RADIUS, r], np.r_[base, base, wall.lip_height, z + base]


def check_drawing(pdf_path):
    if digest(pdf_path) != SHEETS["mirella_mechanical.pdf"][1]:
        raise ValueError(f"{pdf_path}: hash changed; recheck the extracted profile")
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
    folder = ROOT / "output" / "mirella"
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


def main():
    check_drawing(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_DRAWING)
    for height, radius in zip(*profile()):
        print(f"z={height:6.3f} mm  r={radius:6.3f} mm")
    print(f"feet {FEET_HEIGHT:.3f} mm below datum, recess radius {RECESS_RADIUS:.3f} mm")
    device = optics.pick_device()
    folder = ROOT / "output" / "mirella"
    folder.mkdir(parents=True, exist_ok=True)
    rays = optics.sample_rays(400_000, 101, device)
    wall = MirellaWall(0, device)
    state, weight, _ = trace(wall, rays)
    nominal = {**optics.metrics(state, weight), "fwhm_deg": fwhm_deg(state, weight)}
    summary = {
        "part": "LEDiL F15558_MIRELLA-G2-S", "rays": 400_000, "seed": 101,
        "device": str(device), "material": MATERIAL, "reflectance": REFLECTANCE,
        "drawing": DRAWING_URL, "drawing_sha256": SHEETS["mirella_mechanical.pdf"][1],
        "aperture_mm": 17.6, "base_height_mm": 0.0, "lip_height_mm": wall.lip_height,
        "base_positioning": "the drawing datum (base ring bottom) is taken at PCB level; "
                            "the Ø17.6 mm lip sits 0.90 mm above it",
        "profile_kind": "revolved section A-A wall; five straight conical bands",
        "assumptions": ["the recess and snap feet below the lip are not modeled",
                        f"smooth revolved surface; {MATERIAL} wall at {REFLECTANCE:.0%} reflectance"],
        "nominal": {key: float(value) for key, value in nominal.items()},
    }
    (folder / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    z, r = profile()
    np.savetxt(folder / "profile.csv", np.column_stack((z, r)), delimiter=",",
               header="z_board_mm,radius_mm", comments="")
    farfield.plot({"MIRELLA-G2-S": (state, weight)},
                  folder / "distribution3d.png",
                  "flsh emitters behind MIRELLA-G2-S, 400k rays")


if __name__ == "__main__":
    main()
