"""Compare the LEDiL MIRELLA-G2-S reflector with bare LEDs and the optimized 3D reflectors.

MIRELLA is a surface of revolution traced at --base-height (feet snipped, base ring on the board by default),
then swept over base height and metallization reflectance. Reflectance is varied by reweighting each ray by R^bounces.
usage: uv run --script compare_mirella.py [--base-height 0] [--rays 400000] [--device auto]
"""
import argparse
import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
from mpl_toolkits.mplot3d.art3d import Line3DCollection

import mirella
import optics
import plots3d

OUTPUT = Path(__file__).parent / "output"
BASE_HEIGHTS = [0.0, 0.5, round(mirella.FEET_HEIGHT, 2), 1.5, 2.0]
REFLECTANCES = [0.80, 0.85, 0.90]
TABLE_KEYS = ["throw_gain", "flux_within_5deg", "flux_within_10deg", "fwhm_deg", "spot_fraction", "flux_out"]
COLORS = {"bare": "0.6", "MIRELLA": "tab:green", "optimized throw": "tab:red", "optimized spot": "tab:purple"}


def fwhm_deg(state, weight, bin_deg=0.5):
    angle = torch.rad2deg(torch.acos(state[5].clamp(-1, 1))).cpu().numpy()
    edges = np.arange(0, 90 + bin_deg, bin_deg)
    counts, _ = np.histogram(angle, edges, weights=weight.cpu().numpy())
    smooth = np.convolve(counts, np.ones(3) / 3, "same")
    peak = int(smooth.argmax())
    half = smooth[peak] / 2

    def edge(values):
        i = int(np.argmax(values < half))
        return (i - 1 + (values[i - 1] - half) / (values[i - 1] - values[i])) * bin_deg if i > 0 else math.nan

    return edge(smooth[peak:]) + edge(smooth[peak::-1])


def metrics(state, weight):
    return {**optics.metrics(state, weight), "fwhm_deg": fwhm_deg(state, weight)}


def reweight(weight, reflectance):
    bounces = torch.round(torch.log(weight.clamp(min=1e-30)) / math.log(optics.FOIL_REFLECTANCE))
    return torch.where(weight > 0, reflectance**bounces, weight)


def optimized_wall(goal, device):
    summary = json.loads((OUTPUT / goal / "summary.json").read_text())
    return plots3d.wall_from_summary(summary, device), {key: summary[key] for key in
                                                         ("max_aperture_mm", "depth_mm", "row_coefficients",
                                                          "middle_coefficients", "diagonal_coefficients")}


def plot_rays(mirella_wall, throw_wall, rays, path, device, count=150):
    figure = plt.figure(figsize=(14, 7))
    angle = np.linspace(0, 2 * np.pi, 121)
    for k, (wall, label, trace) in enumerate(((mirella_wall, "MIRELLA", mirella.trace),
                                              (throw_wall, "optimized throw", optics.trace)), start=1):
        axis = figure.add_subplot(1, 2, k, projection="3d")
        if label == "MIRELLA":
            r, z = mirella.reflective_profile(wall)
            radius, phi = np.meshgrid(r, angle)
            axis.plot_surface(radius * np.cos(phi), radius * np.sin(phi), np.tile(z, (len(angle), 1)),
                              color="0.55", alpha=0.35, linewidth=0, shade=False)
            axis.plot(r[-1] * np.cos(angle), r[-1] * np.sin(angle), np.full_like(angle, z[-1]), "k", lw=1.5)
            limit = 22.0
        else:
            x, y, z, _ = plots3d.surface_grid(wall, float(wall.depth), device, n_z=30, n_phi=121)
            axis.plot_surface(x, y, z, color="0.55", alpha=0.35, linewidth=0, shade=False)
            axis.plot(x[-1], y[-1], z[-1], "k", lw=1.5)
            limit = max(32.0, float(np.ceil(1.15 * np.hypot(x, y).max() / 5) * 5))
        subset = tuple(r[:count] for r in rays)
        state, weight, history = trace(wall, subset, record=True)
        stop = float(wall.depth) + 25.0
        points = np.stack([np.stack([c.cpu().numpy() for c in p], axis=-1) for p in history])
        end = plots3d.ray_end(state, stop, limit)
        escaped = weight.cpu().numpy() > 0
        good = [np.vstack([points[:, i], end[i]]) for i in range(count) if escaped[i]]
        lost = [points[:, i] for i in range(count) if not escaped[i]]
        if lost:
            axis.add_collection3d(Line3DCollection(lost, colors="0.75", linewidths=0.5, alpha=0.5))
        if good:
            axis.add_collection3d(Line3DCollection(good, colors="darkorange", linewidths=0.7, alpha=0.75))
        plots3d.draw_leds(axis)
        plots3d.equal_box(axis, limit, stop)
        axis.view_init(elev=22, azim=-60)
        axis.set_title(f"{label}: {escaped.mean():.0%} of rays exit with flux")
    figure.tight_layout()
    figure.savefig(path, dpi=130)
    plt.close(figure)


def plot_distribution(states, goal, path):
    figure, axis = plt.subplots(figsize=(7.5, 4.8))
    if goal == "throw":
        edges = np.radians(np.linspace(0, 30, 61))
        ring = 2 * np.pi * (np.cos(edges[:-1]) - np.cos(edges[1:]))
        x = np.degrees((edges[:-1] + edges[1:]) / 2)
        for label, (state, weight) in states.items():
            angle = torch.acos(state[5].clamp(-1, 1)).cpu().numpy()
            counts, _ = np.histogram(angle, edges, weights=weight.cpu().numpy())
            axis.plot(x, counts / len(weight) / ring / optics.bare_on_axis_intensity(), color=COLORS[label], lw=2, label=label)
        axis.axvline(2, color="k", ls="--", lw=0.8)
        axis.set(xlabel="angle from axis (deg)", ylabel="intensity / bare on-axis")
    else:
        edges = np.linspace(0, 40, 41)
        x = (edges[:-1] + edges[1:]) / 2
        for label, (state, weight) in states.items():
            radius = optics.landing_radius(state).cpu().numpy()
            counts, _ = np.histogram(radius, edges, weights=weight.cpu().numpy())
            axis.plot(x, counts / len(weight) / (edges[1] - edges[0]), color=COLORS[label], lw=2, label=label)
        axis.axvline(10, color="k", ls="--", lw=0.8)
        axis.set(xlabel="landing radius at 75 mm (mm)", ylabel="flux fraction per mm")
    axis.set_title(f"{goal}: bare vs MIRELLA vs optimized")
    axis.grid(alpha=0.3)
    axis.legend()
    figure.tight_layout()
    figure.savefig(path, dpi=130)
    plt.close(figure)


def plot_distribution3d(states, goal, labels, path):
    """far-field maps plus azimuthally averaged profile for the compared designs"""
    if goal == "throw":
        half, bins, edges, target = 30.0, 60, np.linspace(0, 30, 31), 2.0
        pixel = np.radians(2 * half / bins) ** 2
        ring = 2 * np.pi * (np.cos(np.radians(edges[:-1])) - np.cos(np.radians(edges[1:])))
        scale = 1 / optics.bare_on_axis_intensity()
        unit = "intensity / bare on-axis"
        titles = ("x angle (deg)", "y angle (deg)", "angle from axis (deg)")

        def coordinates(s):
            _, _, _, dx, dy, dz = s
            return (np.degrees(np.arctan2(dx, dz)), np.degrees(np.arctan2(dy, dz)),
                    np.degrees(np.arccos(np.clip(dz, -1, 1))))
    else:
        half, bins, edges, target = 40.0, 80, np.linspace(0, 40, 41), optics.SPOT_RADIUS
        pixel = (2 * half / bins) ** 2
        ring = np.pi * (edges[1:] ** 2 - edges[:-1] ** 2)
        scale = 1.0
        unit = "flux fraction per mm$^2$"
        titles = (f"x at {optics.SPOT_DISTANCE:g} mm (mm)", f"y at {optics.SPOT_DISTANCE:g} mm (mm)", "radius (mm)")

        def coordinates(s):
            ox, oy, oz, dx, dy, dz = s
            t = (optics.SPOT_DISTANCE - oz) / np.maximum(dz, 1e-6)
            x, y = ox + dx * t, oy + dy * t
            return x, y, np.hypot(x, y)

    maps, profiles = {}, {}
    for label in labels:
        state, weight = states[label]
        state = tuple(c.cpu().numpy() for c in state)
        u, v, radial = coordinates(state)
        counts, _, _ = np.histogram2d(u, v, bins=bins, range=[[-half, half]] * 2, weights=weight.cpu().numpy())
        maps[label] = counts / len(weight) / pixel * scale
        ring_counts, _ = np.histogram(radial, edges, weights=weight.cpu().numpy())
        profiles[label] = ring_counts / len(weight) / ring * scale

    figure, axes = plt.subplots(1, len(labels) + 1, figsize=(6 * (len(labels) + 1), 5), constrained_layout=True)
    for axis, label in zip(axes[:len(labels)], labels):
        vmax = float(np.percentile(maps[label], 99.9))
        image = axis.imshow(maps[label].T, origin="lower", extent=[-half, half, -half, half],
                            vmin=0, vmax=vmax, cmap="inferno")
        axis.add_patch(plt.Circle((0, 0), target, fill=False, ec="white", ls="--", lw=1.2))
        axis.set(title=f"{label} (color max {vmax:.3g})", xlabel=titles[0], ylabel=titles[1], aspect="equal")
        figure.colorbar(image, ax=axis, shrink=0.8, label=unit)
    centers = (edges[:-1] + edges[1:]) / 2
    for label in labels:
        axes[-1].plot(centers, profiles[label], color=COLORS[label], lw=2, label=label)
    axes[-1].axvline(target, color="k", ls="--", lw=0.8)
    axes[-1].set(title="azimuthally averaged profile", xlabel=titles[2], ylabel=unit)
    axes[-1].legend()
    axes[-1].grid(alpha=0.3)
    figure.savefig(path, dpi=130)
    plt.close(figure)


def run(base_height, ray_count, device):
    folder = OUTPUT / "mirella"
    folder.mkdir(parents=True, exist_ok=True)
    rays = optics.sample_rays(ray_count, 2, device)
    wall = mirella.MirellaWall(base_height, device)
    designs = {goal: optimized_wall(goal, device) for goal in ("throw", "spot")}
    weights = torch.ones_like(rays[0])
    states = {"bare": (rays, weights),
              "MIRELLA": mirella.trace(wall, rays)[:2]}
    for goal, (design, _) in designs.items():
        states[f"optimized {goal}"] = optics.trace(design, rays)[:2]
    results = {label: metrics(*state) for label, state in states.items()}
    sweep = []
    for height in BASE_HEIGHTS:
        traced = mirella.trace(mirella.MirellaWall(height, device), rays)[:2]
        for reflectance in REFLECTANCES:
            sweep.append({"base_height_mm": height, "reflectance": reflectance,
                          **metrics(traced[0], reweight(traced[1], reflectance))})
    center = optics.sample_rays(ray_count, 2, device, led_xy=np.array([[0.0, 0.0]]))
    sanity = {f"base {h:.2f} mm": fwhm_deg(*mirella.trace(mirella.MirellaWall(h, device), center)[:2])
              for h in (base_height, mirella.FEET_HEIGHT)}
    z, r = mirella.profile()
    summary = {"base_height_mm": base_height, "lip_height_mm": wall.lip_height, "rays": ray_count,
               "reflectance": optics.FOIL_REFLECTANCE, "drawing": mirella.DRAWING_URL,
               "optimized_designs": {goal: info for goal, (_, info) in designs.items()},
               "by_design": results, "sweep": sweep, "single_center_led_fwhm_deg": sanity}
    (folder / "summary.json").write_text(json.dumps(summary, indent=1))
    rows = "\n".join(f"{a + base_height:.3f},{a:.3f},{b:.3f}" for a, b in zip(z, r))
    (folder / "profile.csv").write_text(f"# MIRELLA-G2-S reflective surface, conical bands between vertices. mm\n"
                                        f"z_board_mm,z_datum_mm,radius_mm\n{rows}\n")
    plot_rays(wall, designs["throw"][0], rays, folder / "rays.png", device)
    plot_distribution(states, "throw", folder / "distribution.png")
    plot_distribution(states, "spot", folder / "distribution_spot.png")
    plot_distribution3d(states, "throw", ("bare", "MIRELLA", "optimized throw"), folder / "distribution3d.png")
    plot_distribution3d(states, "spot", ("bare", "MIRELLA", "optimized spot"), folder / "distribution3d_spot.png")
    return summary


def print_table(summary):
    print(f"{'design':16s} " + " ".join(f"{k:>17s}" for k in TABLE_KEYS))
    for label, m in summary["by_design"].items():
        print(f"{label:16s} " + " ".join(f"{m[k]:17.3f}" for k in TABLE_KEYS))
    print("\nsweep: base height, reflectance -> throw_gain, fwhm_deg, spot_fraction, flux_out")
    for row in summary["sweep"]:
        cells = " ".join(f"{row[k]:.3f}" for k in ("throw_gain", "fwhm_deg", "spot_fraction", "flux_out"))
        print(f"{row['base_height_mm']:4.2f} mm R={row['reflectance']:.2f}: {cells}")
    print("\nsingle center LED FWHM (deg):", json.dumps(summary["single_center_led_fwhm_deg"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-height", type=float, default=0.0, help="datum plane above the board, mm")
    parser.add_argument("--rays", type=int, default=400_000, help="rays per evaluation")
    parser.add_argument("--device", default="auto")
    args = parser.parse_args()
    print_table(run(args.base_height, args.rays, optics.pick_device(args.device)))
