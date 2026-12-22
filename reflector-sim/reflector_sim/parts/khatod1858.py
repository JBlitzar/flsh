"""KCLP1858CR two-wall reflector from the vector section A-A on page 5 of the test report.

The drawing is vector PDF, so the wall curves are read as exact page-space line segments
(left half only; the right side carries a support rib). The base plate has a Ø16.93 hole
aligned with the secondary's bottom opening, so only rays launched inside r 8.47 mm enter.
"""
import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pymupdf
import torch

from .. import ROOT
from ..core import farfield
from ..core import optics
from .assembly import Assembly, trace as trace_assembly
from .fetch_datasheets import SHEETS, digest

DRAWING_URL = "https://www.khatod.com/downloads/documents/kclp1858cr_technical_datail.pdf"
DRAWING_HASH = SHEETS["kclp1858cr.pdf"][1]
MATERIAL = "metallized polymer"  # test report: "Material = APEC + Reflector Coating"
REFLECTANCE = optics.material_reflectance(MATERIAL)
DRAWING_PAGE = 4
AXIS, TOP, BASE = 142.91, 188.09, 266.0
MM_PER_POINT = 49.5 / (BASE - TOP)
HOLE_R = 8.465
# (z above the base bottom plane, radius) polylines, page points converted to mm
PRIMARY = [(49.50, 33.64), (47.44, 31.65), (41.21, 30.82), (34.99, 29.02), (28.76, 27.03),
           (22.59, 24.98), (17.78, 23.05), (13.03, 21.00), (8.98, 19.07), (6.99, 18.04),
           (5.00, 16.95)]
PRIMARY_OUTER = [(49.50, 36.02), (45.45, 36.02), (45.07, 34.42), (39.67, 33.39), (34.34, 32.04),
                 (29.08, 30.43), (23.94, 28.57), (18.87, 26.39), (13.99, 23.95), (9.18, 21.25),
                 (3.72, 21.25), (3.72, 14.32), (3.72, 13.23), (0.0, 13.23)]
SECONDARY = [(42.69, 10.98), (39.48, 10.59), (36.34, 10.21), (33.38, 9.89), (29.72, 9.37),
             (26.19, 8.92), (22.92, 8.47)]
SECONDARY_BACK = [(42.69, 12.39), (38.13, 11.81), (33.83, 11.24), (30.36, 10.72),
                  (27.09, 10.21), (23.94, 9.70)]
# straight drawing edges that must be present, as (z below the rim, radius) page-mm pairs
CHECK_SEGMENTS = [((0.0, 36.02), (4.05, 36.02)), ((45.78, 21.25), (45.78, 14.32))]


def profiles(base_height=0):
    def to_mm(points):
        array = np.asarray(points, dtype=np.float64)
        return np.column_stack((array[:, 0] + base_height, array[:, 1]))

    return {"primary": to_mm(PRIMARY), "primary outer": to_mm(PRIMARY_OUTER),
            "secondary": to_mm(SECONDARY), "secondary back": to_mm(SECONDARY_BACK)}


class Khatod1858Wall(Assembly):
    def __init__(self, base_height=0, device: str | torch.device = "cpu"):
        self.profiles = profiles(base_height)
        primary, outer, secondary, back = self.profiles.values()
        surfaces = [(primary, 1), (secondary, 1), (outer, 0), (back, 0),
                    (np.array([secondary[-1], back[-1]]), 0),
                    (np.array([secondary[0], back[0]]), 0),
                    (np.array([primary[-1], [primary[-1][0], 13.23]]), 0),
                    (np.array([primary[0], [primary[0][0], outer[0][1]]]), 0)]
        super().__init__(surfaces, device)
        self.base_height = base_height


def trace(wall, rays, reflectance=REFLECTANCE, record=False, max_bounces=8):
    chunk_size = 16384 if rays[0].device.type == "cpu" else len(rays[0])
    outputs = []
    for chunk in range(0, len(rays[0]), chunk_size):
        part = tuple(v[chunk:chunk + chunk_size] for v in rays)
        state, weight, path = trace_assembly(wall, part, reflectance, record, max_bounces)
        # the base plate is opaque outside the Ø16.93 hole aligned with the secondary
        inside = torch.hypot(part[0], part[1]) <= HOLE_R
        outputs.append((state, torch.where(inside, weight, torch.zeros_like(weight)), path))
    state = tuple(torch.cat([item[0][i] for item in outputs]) for i in range(6))
    weight = torch.cat([item[1] for item in outputs])
    path = None
    if record:
        count = max(len(item[2]) for item in outputs)
        path = [tuple(torch.cat([item[2][min(i, len(item[2]) - 1)][axis] for item in outputs])
                      for axis in range(3)) for i in range(count)]
    return state, weight, path


def check_drawing(drawing, folder):
    if digest(drawing) != DRAWING_HASH:
        raise ValueError("KCLP1858CR drawing hash mismatch")
    page = pymupdf.open(drawing)[DRAWING_PAGE]
    lines = [np.array([[p.x, p.y] for p in item[1:] if hasattr(p, "x")])
             for d in page.get_drawings() for item in d["items"] if item[0] == "l"]

    def to_page(z_below_rim, radius):
        return np.array([AXIS - radius / MM_PER_POINT, TOP + z_below_rim / MM_PER_POINT])

    for a, b in CHECK_SEGMENTS:
        pa, pb = to_page(*a), to_page(*b)

        def on_segment(line):
            ab, length = pb - pa, np.linalg.norm(pb - pa)
            if abs(np.linalg.norm(line[1] - line[0]) - length) > 0.15:
                return False
            for p in (line[0], line[1]):
                cross = abs(float(np.cross(ab, p - pa))) / length
                if cross > 0.15 or np.dot(p - pa, ab) < -0.15 or np.dot(p - pb, -ab) < -0.15:
                    return False
            return True

        if not any(on_segment(line) for line in lines if len(line) == 2):
            raise ValueError("expected wall segment not found in drawing")
    box = pymupdf.Rect(75, 160, 300, 320)
    pixmap = page.get_pixmap(clip=box, matrix=pymupdf.Matrix(8, 8), alpha=False)
    image = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width, 3)
    figure, axis = plt.subplots(figsize=(11, 8))
    axis.imshow(image, extent=((box.x0 - AXIS) * MM_PER_POINT, (box.x1 - AXIS) * MM_PER_POINT,
                               (BASE - box.y1) * MM_PER_POINT, (BASE - box.y0) * MM_PER_POINT))
    for (name, points), color in zip(profiles().items(), ("tab:red", "tab:orange", "tab:blue", "tab:cyan")):
        for sign in (-1, 1):
            axis.plot(sign * points[:, 1], points[:, 0], color=color, lw=1.3,
                      label=name if sign == -1 else None)
    axis.axhline(0, color="0.4", ls="--", lw=0.8, label="mounting base / PCB")
    axis.set(xlabel="radius (mm)", ylabel="height above PCB (mm)",
             title="KCLP1858CR section A-A: revolved left-side profiles (right side has a support rib)")
    axis.legend()
    figure.tight_layout()
    figure.savefig(folder / "profile_check.png", dpi=160)
    plt.close(figure)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--drawing", type=Path, default=ROOT / "datasheets/kclp1858cr.pdf")
    parser.add_argument("--rays", type=int, default=400000)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--base-height", type=float, default=0)
    args = parser.parse_args()
    if args.rays < 1 or args.base_height < 0:
        parser.error("rays must be positive and base height nonnegative")
    folder = ROOT / "output" / "kclp1858cr"
    folder.mkdir(parents=True, exist_ok=True)
    check_drawing(args.drawing, folder)
    device = optics.pick_device(args.device)
    wall = Khatod1858Wall(args.base_height, device)
    rays = optics.sample_rays(args.rays, 101, device)
    state, weight, _ = trace(wall, rays)
    summary = {"name": "Khatod KCLP1858CR", "rays": args.rays, "seed": 101,
               "device": str(device), "base_height_mm": args.base_height,
               "material": MATERIAL, "reflectance": REFLECTANCE,
               "drawing": DRAWING_URL, "drawing_sha256": DRAWING_HASH,
               "assumptions": ["revolved left section; support rib omitted",
                               "emitter at the base-bottom plane; light enters through the "
                               "Ø16.93 base hole only (r > 8.47 mm is absorbed by the base)",
                               "secondary backside and edges absorb; no optional cover"],
               **optics.metrics(state, weight)}
    (folder / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    for name, points in wall.profiles.items():
        np.savetxt(folder / f"{name.replace(' ', '_')}.csv", points, delimiter=",",
                   header="z_board_mm,radius_mm", comments="")
    farfield.plot({"KCLP1858CR": (state, weight)}, folder / "distribution3d.png",
                  "Khatod KCLP1858CR: two-wall trace")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
