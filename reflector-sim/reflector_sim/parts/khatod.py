"""KCLP1859CR primary and secondary reflectors from drawing section B-B."""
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

DRAWING_URL = "https://www.khatod.com/downloads/documents/kclp1859cr_technical_datail.pdf"
DRAWING_HASH = SHEETS["kclp1859cr.pdf"][1]
MATERIAL = "metallized polymer"
REFLECTANCE = optics.material_reflectance(MATERIAL)
AXIS = 174.168
TOP, BASE = 168.131, 229.386
MM_PER_POINT = 61.85 / (BASE - TOP)
OUTER_CURVE = [(128.821, 172.034), (133.497, 186.163), (139.258, 201.233), (146.467, 214.284)]
INNER_CURVE = [(148.928, 170.082), (151.883, 184.711), (154.976, 199.371), (159.787, 213.520)]
BACK_CURVE = [(147.571, 170.082), (150.544, 184.374), (154.102, 199.766), (159.109, 213.520)]
SHOULDER = [(146.468, 214.284), (149.522, 216.575), (152.407, 219.035), (155.037, 221.750)]
NECK = [(155.037, 221.750), (161.060, 221.750), (161.060, 223.022), (161.060, 229.386)]


def bezier(points, subdivisions):
    t = np.linspace(0, 1, subdivisions + 1)[:, None]
    a, b, c, d = np.asarray(points)
    return (1 - t)**3 * a + 3 * (1 - t)**2 * t * b + 3 * (1 - t) * t**2 * c + t**3 * d


def profiles(subdivisions=256, base_height=0):
    if subdivisions < 1 or base_height < 0:
        raise ValueError("subdivisions must be positive and base height nonnegative")
    primary = np.vstack((bezier(OUTER_CURVE, subdivisions), SHOULDER[1:], NECK[1:]))
    sections = {"primary": primary, "secondary": bezier(INNER_CURVE, subdivisions),
                "secondary back": bezier(BACK_CURVE, subdivisions)}
    return {name: np.column_stack(((BASE - points[:, 1]) * MM_PER_POINT + base_height,
                                   (AXIS - points[:, 0]) * MM_PER_POINT))
            for name, points in sections.items()}


class KhatodWall(Assembly):
    def __init__(self, base_height=0, device: str | torch.device = "cpu", subdivisions=256, back_reflective=False):
        self.profiles = profiles(subdivisions, base_height)
        primary, inner, back = self.profiles.values()
        surfaces = [(primary, 1), (inner, 1), (back, float(back_reflective)),
                    (np.array([inner[-1], back[-1]]), 0),
                    (np.array([inner[0], back[0]]), 0)]
        super().__init__(surfaces, device)
        self.base_height = base_height


def trace(wall, rays, reflectance=REFLECTANCE, record=False, max_bounces=8):
    # small chunks only on CPU: on GPU they leave the device idle between launches
    chunk_size = 16384 if rays[0].device.type == "cpu" else len(rays[0])
    outputs = []
    for chunk in range(0, len(rays[0]), chunk_size):
        part = tuple(v[chunk:chunk + chunk_size] for v in rays)
        state, weight, path = trace_assembly(wall, part, reflectance, record, max_bounces)
        if wall.base_height > 0:
            rise = (wall.base_height - part[2]).clamp(min=0) / part[5].clamp(min=1e-8)
            radius = torch.hypot(part[0] + rise * part[3], part[1] + rise * part[4])
            weight = torch.where(radius > wall.profiles["primary"][-1, 1], 0, weight)
        outputs.append((state, weight, path))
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
        raise ValueError("KCLP1859CR drawing hash mismatch")
    page = pymupdf.open(drawing)[0]
    curves = [np.array([[p.x, p.y] for p in item[1:]]) for d in page.get_drawings()
              for item in d["items"] if item[0] == "c"]
    for name, control in (("primary", OUTER_CURVE), ("secondary", INNER_CURVE), ("back", BACK_CURVE)):
        if not any(np.allclose(candidate, control, atol=0.001, rtol=0)
                   for curve in curves for candidate in (curve, curve[::-1])):
            raise ValueError(f"{name} curve not found in drawing")
    lines = [np.array([[p.x, p.y] for p in item[1:]]) for d in page.get_drawings()
             for item in d["items"] if item[0] == "l"]
    for a, b in zip(SHOULDER + NECK[1:], (SHOULDER + NECK[1:])[1:]):
        if not any(np.allclose(candidate, (a, b), atol=0.002, rtol=0)
                   for line in lines for candidate in (line, line[::-1])):
            raise ValueError("primary shoulder/neck segment not found in drawing")
    box = pymupdf.Rect(115, 155, 235, 236)
    pixmap = page.get_pixmap(clip=box, matrix=pymupdf.Matrix(8, 8), alpha=False)
    image = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width, 3)
    figure, axis = plt.subplots(figsize=(11, 8))
    axis.imshow(image, extent=((box.x0 - AXIS) * MM_PER_POINT, (box.x1 - AXIS) * MM_PER_POINT,
                              (BASE - box.y1) * MM_PER_POINT, (BASE - box.y0) * MM_PER_POINT))
    for (name, points), color in zip(profiles(64).items(), ("tab:red", "tab:blue", "tab:orange")):
        for sign in (-1, 1):
            axis.plot(sign * points[:, 1], points[:, 0], color=color, lw=1.3,
                      label=name if sign == -1 else None)
    axis.axhline(0, color="0.4", ls="--", lw=0.8, label="mounting base / PCB")
    axis.set(xlabel="radius (mm)", ylabel="height above PCB (mm)",
             title="KCLP1859CR section B-B: revolved left-side profiles (right side has a support rib)")
    axis.legend()
    figure.tight_layout()
    figure.savefig(folder / "profile_check.png", dpi=160)
    plt.close(figure)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--drawing", type=Path, default=ROOT / "datasheets/kclp1859cr.pdf")
    parser.add_argument("--rays", type=int, default=400000)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--subdivisions", type=int, default=256)
    parser.add_argument("--base-height", type=float, default=0)
    args = parser.parse_args()
    if args.subdivisions < 1 or args.rays < 1 or args.base_height < 0:
        parser.error("subdivisions/rays must be positive and base height nonnegative")
    folder = ROOT / "output" / "kclp1859cr"
    folder.mkdir(parents=True, exist_ok=True)
    check_drawing(args.drawing, folder)
    device = optics.pick_device(args.device)
    wall = KhatodWall(args.base_height, device, args.subdivisions)
    rays = optics.sample_rays(args.rays, 101, device)
    state, weight, _ = trace(wall, rays)
    reflective = KhatodWall(args.base_height, device, args.subdivisions, back_reflective=True)
    back_state, back_weight, _ = trace(reflective, rays)
    summary = {"name": "Khatod KCLP1859CR", "rays": args.rays, "seed": 101,
               "device": str(device), "base_height_mm": args.base_height,
               "material": MATERIAL, "reflectance": REFLECTANCE, "subdivisions": args.subdivisions,
               "drawing": DRAWING_URL, "drawing_sha256": DRAWING_HASH,
               "assumptions": ["revolved left section; support ribs omitted",
                               f"primary includes neck and shoulder at {REFLECTANCE:.0%} wall reflectance",
                               "secondary backside and end edges absorb; no optional cover"],
               "reflective_secondary_back": optics.metrics(back_state, back_weight),
               **optics.metrics(state, weight)}
    (folder / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    for name, points in wall.profiles.items():
        np.savetxt(folder / f"{name.replace(' ', '_')}.csv", points, delimiter=",",
                   header="z_board_mm,radius_mm", comments="")
    farfield.plot({"KCLP1859CR": (state, weight)}, folder / "distribution3d.png",
                  "Khatod KCLP1859CR: two-wall trace")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
