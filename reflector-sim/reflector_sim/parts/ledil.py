"""LEDiL ALISE-70-S and BARBARA reflectors: revolved wall taken from the 1:1 front view of the drawing.

The mechanical drawings dimension the apertures and heights but publish no optical section; they draw
the reflector wall as a single 1:1 line between those dimensions. A constant-thickness shell has the
same surface normals as that line, so the reflected directions are the drawn ones and the unknown wall
thickness only shifts where rays land. The profile is anchored to the dimensioned aperture at the lip,
and the summary sweeps a radial wall offset to bracket the remaining uncertainty.

usage: uv run reflector ledil [part ...]   # writes output/<part>/profile_check.png, profile.csv, summary.json
"""
import functools
import hashlib
import io
import json
import sys
from typing import TypedDict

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

POINT_MM = 25.4 / 72


class PartSpec(TypedDict):
    label: str
    file: str
    url: str
    sha256: str
    wall: int
    fillet: int | None
    axis_pt: float
    datum_pt: float
    clip_pt: tuple[int, int, int, int]
    base_height: float
    aperture_mm: float
    material: str
    base_note: str


class PartSummary(TypedDict):
    part: str
    rays: int
    seed: int
    device: str
    material: str
    reflectance: float
    drawing: str
    drawing_sha256: str
    aperture_mm: float
    base_height_mm: float
    base_positioning: str
    profile_kind: str
    assumptions: list[str]
    nominal: dict[str, float]
    wall_offset_sweep: dict[str, dict[str, float]]
    base_height_sweep: dict[str, dict[str, float]]


PARTS: dict[str, PartSpec] = {
    "alise70": {
        "label": "LEDiL C16903_ALISE-70-S",
        "file": "alise70_mechanical.pdf",
        "url": "https://www.ledil.com/data/prod/Alise/16903/"
               "C16903_C16904_C16905_C16906_ALISE-70_20230113_MechanicalDrawing.pdf",
        "sha256": "db22923cf7ec34899920e88c7f0bc9972bc938e61622e59699d29f78f77a5576",
        "wall": 190, "fillet": None, "axis_pt": 197.285, "datum_pt": 282.0,
        "clip_pt": (55, 95, 355, 345), "base_height": 2.6, "aperture_mm": 25.0,
        "material": "aluminium",
        "base_note": "The drawing puts the LED optical center 2.6 mm below the reflector's lower edge, "
                     "so the lower edge sits 2.6 mm above the emitter plane.",
    },
    "barbara_s": {
        "label": "LEDiL C11552_BARBARA-S",
        "file": "barbara_s_mechanical.pdf",
        "url": "https://www.ledil.com/data/prod/Barbara/11552/"
               "C11552_BARBARA-S_Mechanical%20Drawing%2020190131_asu.pdf",
        "sha256": "879f74b81024af76fd5ac539a30480233aeb6285bfe971c0ee1caa968231b15e",
        "wall": 49, "fillet": 53, "axis_pt": 401.445, "datum_pt": 510.54,
        "clip_pt": (270, 360, 540, 560), "base_height": 0.0, "aperture_mm": 19.22,
        "material": "metallized polymer",
        "base_note": "No PCB datum is dimensioned; the lower edge is taken at PCB level.",
    },
    "barbara_pf": {
        "label": "LEDiL F13700_BARBARA-S-PF",
        "file": "barbara_pf_mechanical.pdf",
        "url": "https://www.ledil.com/data/prod/Barbara/13700/"
               "122b1d-BARBARA-PF_Datasheet%2020150129_ls.pdf",
        "sha256": "01b229fe3edab5426bed5a577c9fa561dffb3319660202ea01034d77d9347b77",
        "wall": 111, "fillet": 113, "axis_pt": 211.98, "datum_pt": 231.44,
        "clip_pt": (70, 70, 335, 280), "base_height": 0.0, "aperture_mm": 22.16,
        "material": "metallized polymer",
        "base_note": "The feet plane is taken at PCB level; the drawing puts the body's lower edge "
                     "0.66 mm above it.",
    },
}
OFFSETS_MM = (0.0, 0.5, 1.0, 2.0)


def _segments(page, index):
    items = page.get_drawings()[index]["items"]
    if not items or any(item[0] != "l" for item in items):
        raise ValueError(f"drawing path {index} is not a polyline")
    return np.array([(item[1].x, item[1].y) for item in items] + [(items[-1][2].x, items[-1][2].y)])


@functools.lru_cache(maxsize=None)
def _drawing(part):
    spec = PARTS[part]
    path = ROOT / "datasheets" / spec["file"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != spec["sha256"]:
        raise ValueError(f"{path}: drawing hash changed; recheck the extracted wall")
    return fitz.open(path)[0]


@functools.lru_cache(maxsize=None)
def profile(part):
    """(height above the emitter plane, radius) of the drawn wall in mm, bottom to top"""
    spec = PARTS[part]
    page = _drawing(part)
    chains = [_segments(page, index) for index in (spec["fillet"], spec["wall"]) if index is not None]
    points = np.vstack(chains)
    z = (spec["datum_pt"] - points[:, 1]) * POINT_MM
    r = (points[:, 0] - spec["axis_pt"]) * POINT_MM
    order = np.argsort(z)
    z, r = z[order], r[order]
    keep = np.r_[True, np.diff(z) > 1e-3]
    return z[keep] + spec["base_height"], r[keep]


def wall(part, offset=0.0, base_height=None, device=None):
    """revolved wall for optics; offset shifts the drawn wall inward (toward the axis) in mm"""
    z, r = profile(part)
    if offset:
        if np.any(r - offset <= 0):
            raise ValueError("wall offset larger than the profile radius")
        r = r - offset
    if base_height is not None:
        z = z - PARTS[part]["base_height"] + base_height
    return reflector.ProfileWall(z, r, name=part, device=device)


trace = reflector.trace


def fwhm_deg(state, weight, bin_deg=0.5):
    angle = torch.rad2deg(torch.acos(state[5].clamp(-1, 1))).cpu().numpy()
    counts, _ = np.histogram(angle, np.arange(0, 90 + bin_deg, bin_deg), weights=weight.cpu().numpy())
    smooth = np.convolve(counts, np.ones(3) / 3, "same")
    peak, half = int(smooth.argmax()), smooth.max() / 2

    def edge(values):
        i = int(np.argmax(values < half))
        if i == 0 or not np.isfinite(values[i]):
            return np.nan
        return (i - 1 + (values[i - 1] - half) / (values[i - 1] - values[i])) * bin_deg

    return edge(smooth[peak:]) + edge(smooth[peak::-1])


def measure(part, offset, base_height, rays, device):
    state, weight, _ = trace(wall(part, offset, base_height, device), rays,
                             reflectance=optics.material_reflectance(PARTS[part]["material"]))
    result = optics.metrics(state, weight)
    result["fwhm_deg"] = fwhm_deg(state, weight)
    return {key: float(value) for key, value in result.items()}


def plot_check(part, folder):
    spec = PARTS[part]
    page = _drawing(part)
    clip = fitz.Rect(*spec["clip_pt"])
    pixmap = page.get_pixmap(clip=clip, dpi=300)
    base = spec["base_height"]
    extent = ((clip.x0 - spec["axis_pt"]) * POINT_MM, (clip.x1 - spec["axis_pt"]) * POINT_MM,
              (spec["datum_pt"] - clip.y1) * POINT_MM + base,
              (spec["datum_pt"] - clip.y0) * POINT_MM + base)
    figure, axis = plt.subplots(figsize=(10, 8))
    axis.imshow(plt.imread(io.BytesIO(pixmap.tobytes("png"))), extent=extent)
    z, r = profile(part)
    for sign in (-1, 1):
        axis.plot(sign * r, z, "o-", color="tab:red", ms=2.5, lw=1.0,
                  label="traced wall (drawing front view)" if sign == 1 else None)
    axis.axhline(0, color="tab:blue", lw=0.8, ls="--", label="emitter plane")
    axis.set(xlabel="radius (mm)", ylabel="height above emitter plane (mm)",
             title=f"{spec['label']}\nwall from the 1:1 front view; no optical section is published")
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
        "profile_kind": "revolved 1:1 front-view wall; the drawing has no optical section",
        "assumptions": [f"drawn lip radius {profile(part)[1][0]:.2f} mm is the wall's outer edge; "
                        "a constant-thickness shell keeps the drawn surface normals",
                        "smooth revolved surface: molded facets and the Zhaga socket are not modeled",
                        f"no clear cover; {spec['material']} wall at {reflectance:.0%} reflectance"],
        "nominal": {key: float(value) for key, value in nominal.items()},
        "wall_offset_sweep": {f"{offset:.1f} mm": measure(part, offset, base, rays, device)
                              for offset in OFFSETS_MM if offset < profile(part)[1].min()},
        "base_height_sweep": {f"{base + shift:.2f} mm": measure(part, 0.0, base + shift, rays, device)
                              for shift in (-1.0, 1.0) if base + shift >= 0},
    }
    (folder / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    z, r = profile(part)
    np.savetxt(folder / "profile.csv", np.column_stack((z, r)), delimiter=",",
               header="z_board_mm,radius_mm", comments="")
    farfield.plot({spec["label"].replace("LEDiL ", ""): (state, weight)}, folder / "distribution3d.png",
                  f"{spec['label']}: front-view wall")
    return summary


def main():
    names = sys.argv[1:] or list(PARTS)
    for part in names:
        summary = run(part)
        nominal = summary["nominal"]
        print(f"{summary['part']:28s} soft {nominal['soft_throw_gain']:6.2f} "
              f"hard {nominal['throw_gain']:6.2f} flux {nominal['flux_out']:.3f} "
              f"fwhm {nominal['fwhm_deg']:5.1f} deg")


if __name__ == "__main__":
    main()
