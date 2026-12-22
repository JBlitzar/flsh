"""LEDiL ADELIA and ALISE-110 walls digitized from the datasheets' rasterized drawing views.

The newer LEDiL datasheets embed the mechanical drawing as one high-resolution image instead of
vector paths (the older parts use vector PDFs, see ledil.py). The extractor scans the section or
front view for the cavity boundary (topmost dark pixel per column below the lip line), calibrates
the px/mm scale from the dimensioned lip diameter, cross-checks it against the dimensioned height,
and rejects points that jump off the wall curve (dimension lines crossing the view).
"""
import functools
import hashlib
import json
from typing import NotRequired, TypedDict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pymupdf as fitz
import torch

from .. import ROOT
from ..core import farfield
from ..core import optics
from . import reflector
from .ledil import OFFSETS_MM, PartSummary, fwhm_deg

DARK = 128


class PartSpec(TypedDict):
    label: str
    file: str
    url: str
    sha256: str
    page: int
    image_xref: int
    crop_px: tuple[int, int, int, int]
    lip_row: int
    scan_from_row: int
    bottom_min_row: NotRequired[int]
    mask_rows: NotRequired[list[tuple[int, int]]]
    aperture_mm: float
    width_mm: float
    height_mm: NotRequired[float]
    min_r_mm: float
    material: str
    base_height: float
    fwhm_nominal_deg: float
    base_note: str


PARTS: dict[str, PartSpec] = {
    "adelia110": {
        "label": "LEDiL C18319_ADELIA-110-S",
        "file": "adelia110.pdf",
        "url": "https://www.ledil.com/data/prod/Adelia/18319/18319-ds.pdf",
        "sha256": "f2b5fda02866cfb34fbfa90e4132ee495b9b360d4d4ef43ba935034bd08bcf2c",
        "page": 1, "image_xref": 29,
        "crop_px": (1750, 2920, 3070, 3700),
        "lip_row": 2968, "scan_from_row": 2988,
        "aperture_mm": 98.81, "width_mm": 109.8, "height_mm": 57.9, "min_r_mm": 18.2,
        "material": "aluminium", "base_height": 0.0, "fwhm_nominal_deg": 14.0,
        "base_note": "no optical datum is dimensioned (twist-lock adapter mount); "
                     "the wall bottom plane is taken at PCB level",
    },
    "adelia70": {
        "label": "LEDiL C16423_ADELIA-70-S",
        "file": "adelia70.pdf",
        "url": "https://www.ledil.com/data/prod/Adelia/16423/16423-ds.pdf",
        "sha256": "4130ba3024fb10180e81ff83e8d5da8b3b51191366664ff2685d8a745a054f90",
        "page": 1, "image_xref": 29,
        "crop_px": (1850, 2050, 3250, 2960),
        "lip_row": 2255, "scan_from_row": 2285, "bottom_min_row": 2850,
        "aperture_mm": 62.13, "width_mm": 69.7, "height_mm": 42.8, "min_r_mm": 13.9,
        "material": "aluminium", "base_height": 0.0, "fwhm_nominal_deg": 12.0,
        "base_note": "top flange spans 69.7 mm, the aperture inside it is 62.13; "
                     "no optical datum is dimensioned (twist-lock adapter mount); "
                     "the wall bottom plane is taken at PCB level",
    },
    "lena": {
        "label": "LEDiL C11979_LENA-S",
        "file": "lena.pdf",
        "url": "https://www.ledil.com/data/prod/Lena/11979/11979-ds.pdf",
        "sha256": "1f5bc65bc0bb8dd9a345c99e4a12a19c8220fba05940f84fc6bfe4445906e79b",
        "page": 1, "image_xref": 101,
        "crop_px": (2900, 1500, 4800, 2900),
        "lip_row": 1598, "scan_from_row": 1665,
        "aperture_mm": 94.43, "width_mm": 111.0, "min_r_mm": 17.8,
        "material": "metallized polymer", "base_height": 0.0, "fwhm_nominal_deg": 12.0,
        "base_note": "metallized PC; no optical datum is dimensioned (screw base); "
                     "the wall bottom plane is taken at PCB level",
    },
    "alise110": {
        "label": "LEDiL C16899_ALISE-110-S",
        "file": "alise110.pdf",
        "url": "https://www.ledil.com/data/prod/Alise/16899/16899-ds.pdf",
        "sha256": "1158e4b7e610c676584a447e756b21c1046e2818836188a683514bd96e6a7aab",
        "page": 1, "image_xref": 27,
        "crop_px": (3350, 2150, 4700, 3060),
        "lip_row": 2219, "scan_from_row": 2260, "mask_rows": [(2890, 2905)],
        "aperture_mm": 95.7, "width_mm": 110.0, "min_r_mm": 14.0,
        "material": "aluminium", "base_height": 2.6, "fwhm_nominal_deg": 15.0,
        "base_note": "the 5:3 section detail puts the optimal LES plane 2.6 mm below the wall "
                     "bottom (as ALISE-70); the wall spans 95.7 mm at its top edge inside the "
                     "110 mm flange",
    },
}


def _sheet(part):
    spec = PARTS[part]
    path = ROOT / "datasheets" / spec["file"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != spec["sha256"]:
        raise ValueError(f"{path}: drawing hash changed; recheck the extraction")
    doc = fitz.open(path)
    pix = fitz.Pixmap(doc, spec["image_xref"])
    if pix.n > 3:
        pix = fitz.Pixmap(fitz.csRGB, pix)
    array = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    return array[:, :, :3].mean(axis=2)


@functools.lru_cache(maxsize=None)
def _extract(part):
    """(z_mm above the emitter plane, r_mm, lip_row, axis_px, px_per_mm, bottom_px)

    All row constants in the specs are native sheet-image pixel rows, determined once from the
    drawing and committed here; the hash check keeps them tied to the exact PDF.
    """
    spec = PARTS[part]
    sheet = _sheet(part)
    x0, y0, x1, y1 = spec["crop_px"]
    crop = sheet[y0:y1, x0:x1] < DARK

    def runs_of(row):
        edges = np.diff(np.r_[False, row, False].astype(np.int8))
        starts, ends = np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)
        return np.c_[ends - starts, starts, ends] if len(starts) else np.zeros((0, 3))

    all_runs = [runs_of(row) for row in crop]
    widths = np.array([runs[:, 0].max() if len(runs) else 0 for runs in all_runs])
    span_row = int(widths.argmax())
    px_per_mm = widths[span_row] / spec["width_mm"]
    axis_px = all_runs[span_row][:, 1:].mean()
    # scan the wall below the committed start row; the bottom plane is the longest run that is
    # centered on the axis (text underlines and off-axis dimension lines are centered elsewhere)
    scan_from = spec["scan_from_row"] - y0
    first = np.where(crop[scan_from:].any(axis=0), crop[scan_from:].argmax(axis=0), -1).astype(float)
    first = np.where(first >= 0, first + scan_from, -1)

    def on_axis_run(row_runs):
        if not len(row_runs):
            return 0
        centers = row_runs[:, 1:].mean(axis=1)
        return row_runs[np.abs(centers - axis_px).argmin(), 0]

    search = all_runs[scan_from:]
    # a wide top flange's underside is longer than the base; commit where the bottom search starts
    bottom_from = spec.get("bottom_min_row", spec["scan_from_row"]) - y0 - scan_from
    bottom_offset = max(range(len(search))[bottom_from:], key=lambda offset: on_axis_run(search[offset]))
    bottom_px = bottom_offset + scan_from
    # committed mask for annotation lines crossing the cavity (section arrows, leader lines)
    valid = np.ones(crop.shape[0], dtype=bool)
    for a0, a1 in spec.get("mask_rows", []):
        valid[max(0, a0 - y0 - 3):a1 - y0 + 4] = False
    masked = crop[scan_from:] & valid[scan_from:, None]
    # the optical surface is the inside line of the drawn wall band: take the END of the first
    # dark run per column (the band's cavity-side edge), not its start (the outer silhouette)
    first = np.full(crop.shape[1], -1.0)
    for c in range(crop.shape[1]):
        column = masked[:, c]
        if column.any():
            start = int(column.argmax())
            inner = start + int(column[start:].argmin())  # first False at/after the run start
            first[c] = inner + scan_from
    height_mm = spec.get("height_mm")
    if height_mm and abs((bottom_px - (spec["lip_row"] - y0)) / px_per_mm
                         - height_mm) > 0.03 * height_mm:
        raise ValueError(f"{part}: height {(bottom_px - (spec['lip_row'] - y0)) / px_per_mm:.2f} mm "
                         f"differs from the expected {height_mm} mm; recheck the crop")
    columns = np.flatnonzero(first >= 0)
    first = first[columns]
    r_px = np.abs(columns - axis_px)
    keep = (r_px > 2 * px_per_mm) & (r_px < spec["width_mm"] / 2 * px_per_mm + 0.6 * px_per_mm)
    if spec["min_r_mm"]:  # the bottom opening is open; central columns only see the socket
        keep &= r_px > spec["min_r_mm"] * px_per_mm
    columns, r_px, first = columns[keep], r_px[keep], first[keep]
    order = np.argsort(r_px)
    r_mm = r_px[order] / px_per_mm
    z_mm = (bottom_px - first[order]) / px_per_mm
    for _ in range(2):  # dimension lines crossing the view show up as jumps off the curve
        smooth = np.convolve(np.pad(z_mm, 10, mode="edge"), np.ones(21) / 21, "valid")
        keep = np.abs(z_mm - smooth) < 1.5
        r_mm, z_mm = r_mm[keep], z_mm[keep]
    return z_mm + spec["base_height"], r_mm, spec["lip_row"] - y0, axis_px, px_per_mm, bottom_px


@functools.lru_cache(maxsize=None)
def profile(part):
    """(height above the emitter plane, radius) of the wall in mm, bottom to top"""
    z, r = _extract(part)[:2]
    # flat steps (flange tops) give one z for many columns; keep their mean radius
    unique, inverse = np.unique(z, return_inverse=True)
    mean_r = np.bincount(inverse, weights=r) / np.bincount(inverse)
    return unique, mean_r


def wall(part, offset=0.0, base_height=None, device=None):
    """revolved wall for optics; offset shifts the drawn wall toward the axis in mm"""
    z, r = profile(part)
    if offset:
        if np.any(r - offset <= 0):
            raise ValueError("wall offset larger than the profile radius")
        r = r - offset
    if base_height is not None:
        z = z - PARTS[part]["base_height"] + base_height
    return reflector.ProfileWall(z, r, name=part, device=device)


trace = reflector.trace


def plot_check(part, folder):
    spec = PARTS[part]
    x0, y0, x1, y1 = spec["crop_px"]
    crop = _sheet(part)[y0:y1, x0:x1]
    z, r, lip_row, axis_px, px_per_mm, bottom_px = _extract(part)
    z_draw = z - spec["base_height"]
    figure, axis = plt.subplots(figsize=(10, 8))
    axis.imshow(crop, cmap="gray", vmin=0, vmax=255)
    axis.plot(axis_px + r * px_per_mm, bottom_px - z_draw * px_per_mm, "o-", color="tab:red",
              ms=2, lw=1.0, label="traced wall (image extraction)")
    axis.axhline(lip_row, color="tab:orange", lw=0.8, ls="--", label="lip line")
    axis.set(xticks=[], yticks=[], title=f"{spec['label']}\nwall from the rasterized drawing view")
    axis.legend(loc="upper left", fontsize=8)
    figure.tight_layout()
    figure.savefig(folder / "profile_check.png", dpi=150)
    plt.close(figure)


def run(part, rays_count=400_000, device_name="auto"):
    spec = PARTS[part]
    device = optics.pick_device(device_name)
    folder = ROOT / "output" / part
    folder.mkdir(parents=True, exist_ok=True)
    plot_check(part, folder)
    rays = optics.sample_rays(rays_count, 101, device, source="uniform")
    base = spec["base_height"]
    reflectance = optics.material_reflectance(spec["material"])
    state, weight, _ = trace(wall(part, 0.0, base, device), rays, reflectance=reflectance)
    nominal = {**optics.metrics(state, weight), "fwhm_deg": fwhm_deg(state, weight)}
    summary: PartSummary = {
        "part": spec["label"], "rays": rays_count, "seed": 101, "device": str(device),
        "material": spec["material"], "reflectance": reflectance, "drawing": spec["url"],
        "drawing_sha256": spec["sha256"], "aperture_mm": spec["aperture_mm"],
        "base_height_mm": base, "base_positioning": spec["base_note"],
        "profile_kind": f"revolved wall digitized from the rasterized drawing view "
                        f"({spec['fwhm_nominal_deg']:g} deg manufacturer FWHM)",
        "assumptions": ["cavity boundary = topmost dark pixel per column; scale calibrated on the "
                        "dimensioned lip diameter and cross-checked against the dimensioned height",
                        f"smooth revolved surface; {spec['material']} wall at {reflectance:.0%} reflectance"],
        "nominal": {key: float(value) for key, value in nominal.items()},
        "wall_offset_sweep": {f"{offset:.1f} mm": {k: float(v) for k, v in _measure(part, offset, base, rays, device).items()}
                              for offset in OFFSETS_MM if offset < profile(part)[1].min()},
        "base_height_sweep": {f"{base + shift:.2f} mm": {k: float(v) for k, v in _measure(part, 0.0, base + shift, rays, device).items()}
                              for shift in (-1.0, 1.0) if base + shift >= 0},
    }
    (folder / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    z, r = profile(part)
    np.savetxt(folder / "profile.csv", np.column_stack((z, r)), delimiter=",",
               header="z_board_mm,radius_mm", comments="")
    farfield.plot({spec["label"].replace("LEDiL ", ""): (state, weight)},
                  folder / "distribution3d.png", f"{spec['label']}: digitized wall")
    return summary


def _measure(part, offset, base_height, rays, device):
    state, weight, _ = trace(wall(part, offset, base_height, device), rays,
                             reflectance=optics.material_reflectance(PARTS[part]["material"]))
    result = optics.metrics(state, weight)
    result["fwhm_deg"] = fwhm_deg(state, weight)
    return result


def main():
    import sys
    for part in sys.argv[1:] or PARTS:
        summary = run(part)
        nominal = summary["nominal"]
        print(f"{summary['part']:28s} soft {nominal['soft_throw_gain']:6.2f} "
              f"hard {nominal['throw_gain']:6.2f} flux {nominal['flux_out']:.3f} "
              f"fwhm {nominal['fwhm_deg']:5.1f} deg")
