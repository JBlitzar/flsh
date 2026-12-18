# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "torch", "matplotlib"]
# ///
"""Compare the LEDiL MIRELLA-G2-S reflector with bare LEDs and the optimized polynomial reflectors (2D slices).

MIRELLA is traced at --base-height (feet snipped, base ring on the board by default), then swept over base
height and metallization reflectance. Reflectance is varied by reweighting each ray by R^bounces.
usage: uv run --script compare_mirella.py [--base-height 0] [--rays 400000] [--device auto]
"""
import argparse
import json
import math
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import torch

import mirella
import optics2d as optics
import plots

OUTPUT = Path(__file__).parent / "output"
BASE_HEIGHTS = [0.0, 0.5, round(mirella.FEET_HEIGHT, 2), 1.5, 2.0]
REFLECTANCES = [0.80, 0.85, 0.90]
TABLE_KEYS = ["throw_gain", "flux_within_5deg", "flux_within_10deg", "fwhm_deg", "spot_fraction", "flux_out"]
plots.COLORS.update({"MIRELLA": "tab:green", "optimized throw": "tab:red", "optimized spot": "tab:purple"})


def fwhm_deg(state, weight, bin_deg=0.5):
    angle = torch.rad2deg(torch.atan2(state[2], state[3])).cpu().numpy()
    edges = np.arange(-90, 90 + bin_deg, bin_deg)
    counts, _ = np.histogram(angle, edges, weights=weight.cpu().numpy())
    smooth = np.convolve(counts, np.ones(3) / 3, "same")
    peak = int(smooth.argmax())
    half = smooth[peak] / 2

    def edge(values):
        i = int(np.argmax(values < half))
        return (i - 1 + (values[i - 1] - half) / (values[i - 1] - values[i])) * bin_deg if i > 0 else math.nan

    return edge(smooth[peak:]) + edge(smooth[peak::-1])


def metrics(state, weight):
    return {**optics.throw_metrics(state, weight), **optics.spot_metrics(state, weight),
            "fwhm_deg": fwhm_deg(state, weight)}


def reweight(weight, reflectance):
    bounces = torch.round(torch.log(weight.clamp(min=1e-30)) / math.log(optics.FOIL_REFLECTANCE))
    return torch.where(weight > 0, reflectance**bounces, weight)


def polynomial_walls(goal, device):
    design = json.loads((OUTPUT / goal / "summary.json").read_text())
    walls = {name: optics.BernsteinWall(design["depth_mm"], design[f"{name}_coefficients"], device)
             for name in optics.SLICES}
    return walls, {key: design[key] for key in ("depth_mm", "row_coefficients", "diagonal_coefficients")}


def ray_figure(wall, ray_sets, path, count=150, stop=60.0):
    figure, axes = plt.subplots(1, 2, figsize=(12, 7))
    for axis, (name, rays) in zip(axes, ray_sets.items()):
        state, weight, history = mirella.trace(wall, tuple(r[:count] for r in rays), record=True)
        final_x = optics.landing_x(state, stop).cpu().numpy()
        points = [(x.cpu().numpy(), z.cpu().numpy()) for x, z in history]
        for i in range(count):
            axis.plot([p[0][i] for p in points] + [final_x[i]], [p[1][i] for p in points] + [stop],
                      color="orange" if weight[i] > 0 else "0.8", lw=0.5, alpha=0.7)
        x, z = mirella.outline(wall)
        axis.plot(x, z, "k", lw=2)
        axis.plot(-x, z, "k", lw=2)
        axis.axhline(0, color="0.4", lw=1)
        axis.plot(optics.SLICES[name], [optics.FOCUS_HEIGHT] * 3, "s", color="gold", ms=8)
        axis.set(title=f"MIRELLA, {name} slice", xlabel="x (mm)", ylabel="z (mm)", aspect="equal",
                 xlim=(-40, 40), ylim=(-2, stop))
    figure.tight_layout()
    figure.savefig(path, dpi=130)
    plt.close(figure)


def run(base_height, ray_count, device):
    folder = OUTPUT / "mirella"
    folder.mkdir(parents=True, exist_ok=True)
    rays = {name: optics.sample_rays(x, ray_count, 2, device) for name, x in optics.SLICES.items()}
    wall = mirella.MirellaWall(base_height, device)
    designs = {goal: polynomial_walls(goal, device) for goal in ("throw", "spot")}
    states = {"bare": {n: (r, torch.ones_like(r[0])) for n, r in rays.items()},
              "MIRELLA": {n: mirella.trace(wall, r)[:2] for n, r in rays.items()}}
    for goal, (walls, _) in designs.items():
        states[f"optimized {goal}"] = {n: optics.trace(walls[n], r)[:2] for n, r in rays.items()}
    results = {label: {n: metrics(*s) for n, s in by_slice.items()} for label, by_slice in states.items()}
    sweep = []
    for height in BASE_HEIGHTS:
        traced = {n: mirella.trace(mirella.MirellaWall(height, device), r)[:2] for n, r in rays.items()}
        for reflectance in REFLECTANCES:
            sweep.append({"base_height_mm": height, "reflectance": reflectance,
                          **{n: metrics(s, reweight(w, reflectance)) for n, (s, w) in traced.items()}})
    single = optics.sample_rays(np.array([0.0]), ray_count, 2, device)
    sanity = {f"base {h:.2f} mm": fwhm_deg(*mirella.trace(mirella.MirellaWall(h, device), single)[:2])
              for h in (base_height, mirella.FEET_HEIGHT)}
    z, r = mirella.profile()
    summary = {"base_height_mm": base_height, "lip_height_mm": wall.lip_height, "rays_per_slice": ray_count,
               "reflectance": optics.FOIL_REFLECTANCE, "drawing": mirella.DRAWING_URL,
               "optimized_designs": {goal: info for goal, (_, info) in designs.items()},
               "by_slice": results, "sweep": sweep, "single_center_led_fwhm_deg": sanity}
    (folder / "summary.json").write_text(json.dumps(summary, indent=1))
    rows = "\n".join(f"{a + base_height:.3f},{a:.3f},{b:.3f}" for a, b in zip(z, r))
    (folder / "profile.csv").write_text(f"# MIRELLA-G2-S reflective surface, conical bands between vertices. mm\n"
                                        f"z_board_mm,z_datum_mm,radius_mm\n{rows}\n")
    ray_figure(wall, rays, folder / "rays.png")
    plots.distribution(states, "throw", folder / "distribution.png")
    plots.distribution(states, "spot", folder / "distribution_spot.png")
    return summary


def print_table(summary):
    print(f"{'design':16s} {'slice':9s} " + " ".join(f"{k:>17s}" for k in TABLE_KEYS))
    for label, by_slice in summary["by_slice"].items():
        for name, m in by_slice.items():
            print(f"{label:16s} {name:9s} " + " ".join(f"{m[k]:17.3f}" for k in TABLE_KEYS))
    print("\nsweep: base height, reflectance -> row / diagonal (throw_gain, fwhm_deg, spot_fraction, flux_out)")
    for row in summary["sweep"]:
        cells = [" ".join(f"{row[n][k]:.3f}" for k in ("throw_gain", "fwhm_deg", "spot_fraction", "flux_out"))
                 for n in optics.SLICES]
        print(f"{row['base_height_mm']:4.2f} mm R={row['reflectance']:.2f}: " + " | ".join(cells))
    print("\nsingle center LED FWHM (deg):", json.dumps(summary["single_center_led_fwhm_deg"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-height", type=float, default=0.0, help="datum plane above the board, mm")
    parser.add_argument("--rays", type=int, default=400_000, help="rays per slice")
    parser.add_argument("--device", default="auto")
    args = parser.parse_args()
    print_table(run(args.base_height, args.rays, optics.pick_device(args.device)))
