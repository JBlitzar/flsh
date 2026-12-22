"""3D figures for the flsh reflector optimization (companion to optimize.py / optics.py).

Reads output/<goal>/summary.json (or output/<goal>/degree_<n>/summary.json with --degree) written by optimize.py,
rebuilds the wall, and writes these files next to it:
    wall3d.png          reflector surface in 3D, plus wall radius vs height at three azimuths
    rays3d.png          3D ray paths through the reflector (oblique and side view)
    distribution3d.png  far-field map, bare LEDs vs optimized, plus radial profile (fresh rays)
    degree_sweep3d.png  only if output/<goal>/degree_*/summary.json exist

usage: uv run reflector plots throw|spot [--degree 6] [--rays 400000] [--device auto]
"""
import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
from matplotlib import cm
from matplotlib.colors import Normalize
from matplotlib.patches import Circle
from mpl_toolkits.mplot3d.art3d import Line3DCollection

from . import optics
from . import walls

COLORS = {"bare": "0.6", "optimized": "tab:red"}
VIEW_LIMIT = 40.0  # mm, minimum horizontal extent of the 3D ray plots; larger walls widen it


# ---------------------------------------------------------------- wall helpers

def wall_from_summary(summary, device):
    as_tensor = lambda v: torch.tensor(v, dtype=torch.float32, device=device)
    return walls.FreeformWall(
        as_tensor(summary["depth_mm"]),
        as_tensor(summary["row_coefficients"]),
        as_tensor(summary["middle_coefficients"]),
        as_tensor(summary["diagonal_coefficients"]),
        device,
    )


@torch.no_grad()
def radius_at(wall, z, phi, device):
    """wall radius R(z, phi) for numpy arrays z and phi of the same shape"""
    z_t = torch.tensor(z, dtype=torch.float32, device=device)
    phi_t = torch.tensor(phi, dtype=torch.float32, device=device)
    c4, _, c8, _ = optics.harmonics(torch.cos(phi_t), torch.sin(phi_t))
    return wall.radius(z_t, c4, c8).cpu().numpy()


def surface_grid(wall, depth, device, n_z=60, n_phi=241):
    z, phi = np.meshgrid(np.linspace(0, depth, n_z), np.linspace(0, 2 * np.pi, n_phi), indexing="ij")
    r = radius_at(wall, z, phi, device)
    return r * np.cos(phi), r * np.sin(phi), z, r


def draw_leds(axis):
    xy = optics.LED_XY
    axis.scatter(xy[:, 0], xy[:, 1], np.full(len(xy), optics.DOME_CENTER_HEIGHT),
                 color="gold", edgecolor="k", s=25, depthshade=False)


def equal_box(axis, limit, height):
    axis.set(xlim=(-limit, limit), ylim=(-limit, limit), zlim=(0, height),
             xlabel="x (mm)", ylabel="y (mm)", zlabel="z (mm)")
    axis.set_box_aspect((2 * limit, 2 * limit, height))


# ---------------------------------------------------------------- figures

def plot_wall(wall, depth, path, device):
    x, y, z, r = surface_grid(wall, depth, device)
    limit = float(np.ceil(r.max() / 5) * 5)
    figure = plt.figure(figsize=(13, 6))

    axis = figure.add_subplot(1, 2, 1, projection="3d")
    norm = Normalize(r.min(), r.max())
    axis.plot_surface(x, y, z, facecolors=cm.viridis(norm(r)), rstride=1, cstride=1,
                      linewidth=0, antialiased=False, shade=False)
    axis.plot(x[-1], y[-1], z[-1], "k", lw=1.5)
    draw_leds(axis)
    equal_box(axis, limit, depth)
    axis.view_init(elev=25, azim=-60)
    figure.colorbar(cm.ScalarMappable(norm=norm, cmap="viridis"), ax=axis, shrink=0.6, pad=0.1,
                    label="wall radius (mm)")
    axis.set_title(f"reflector wall, depth {depth:.1f} mm")

    profile = figure.add_subplot(1, 2, 2)
    heights = np.linspace(0, depth, 200)
    if wall.is_axisymmetric():
        radius = radius_at(wall, heights, np.zeros_like(heights), device)
        profile.plot(radius, heights, lw=2, label="r(z)")
        profile.set(xlabel="wall radius (mm)", ylabel="z (mm)", title="radius vs height")
    else:
        for degrees in (0.0, 22.5, 45.0):
            radius = radius_at(wall, heights, np.full_like(heights, np.radians(degrees)), device)
            profile.plot(radius, heights, lw=2, label=f"phi = {degrees:g} deg")
        profile.set(xlabel="wall radius (mm)", ylabel="z (mm)", title="profile vs azimuth")
        profile.legend()
    profile.grid(alpha=0.3)
    figure.tight_layout()
    figure.savefig(path, dpi=130)
    plt.close(figure)


def ray_end(state, stop, limit):
    """where each final ray ends: the plane z = stop, or the horizontal view limit if that comes first"""
    ox, oy, oz, dx, dy, dz = (s.cpu().numpy() for s in state)
    t_plane = (stop - oz) / np.maximum(dz, 1e-6)
    t_side = np.maximum((limit - np.hypot(ox, oy)) / np.maximum(np.hypot(dx, dy), 1e-9), 0)
    t = np.minimum(t_plane, t_side)
    return np.stack([ox + dx * t, oy + dy * t, oz + dz * t], axis=-1)


def plot_rays(wall, depth, goal, path, device, count=150):
    rays = optics.sample_rays(count, 3, device)
    with torch.no_grad():
        state, weight, history = optics.trace(wall, rays, record=True)
    assert history is not None
    stop = optics.SPOT_DISTANCE if goal == "spot" else depth + 25.0
    x, y, z, r = surface_grid(wall, depth, device, n_z=30, n_phi=121)
    limit = max(VIEW_LIMIT, float(np.ceil(1.15 * r.max() / 5) * 5))
    points = np.stack([np.stack([c.cpu().numpy() for c in p], axis=-1) for p in history])  # (bounces+1, N, 3)
    end = ray_end(state, stop, limit)
    escaped = weight.cpu().numpy() > 0
    good = [np.vstack([points[:, i], end[i]]) for i in range(len(escaped)) if escaped[i]]
    lost = [points[:, i] for i in range(len(escaped)) if not escaped[i]]
    if not good:
        print("WARNING: none of the traced rays escaped the reflector; check the wall parameters in summary.json")

    angles = np.linspace(0, 2 * np.pi, 100)

    figure = plt.figure(figsize=(14, 7))
    for k, (elev, azim) in enumerate(((22, -60), (4, 0)), start=1):
        axis = figure.add_subplot(1, 2, k, projection="3d")
        axis.plot_surface(x, y, z, color="0.5", alpha=0.2, linewidth=0, shade=False)
        axis.plot(x[-1], y[-1], z[-1], "k", lw=1.5)
        # matplotlib raises on an empty 3D collection, so only add the groups that have rays
        if lost:
            axis.add_collection3d(Line3DCollection(lost, colors="0.75", linewidths=0.5, alpha=0.6))
        if good:
            axis.add_collection3d(Line3DCollection(good, colors="orange", linewidths=0.6, alpha=0.7))
        draw_leds(axis)
        if goal == "spot":
            axis.plot(optics.SPOT_RADIUS * np.cos(angles), optics.SPOT_RADIUS * np.sin(angles),
                      np.full_like(angles, stop), "g", lw=3)
        equal_box(axis, limit, stop)
        axis.view_init(elev=elev, azim=azim)
    figure.suptitle(f"{goal}: {escaped.mean():.0%} of {len(escaped)} traced rays exit with flux "
                    f"(orange = escaped, gray = absorbed)")
    figure.tight_layout()
    figure.savefig(path, dpi=130)
    plt.close(figure)


def plot_distribution(wall, goal, path, device, ray_count):
    rays = optics.sample_rays(ray_count, 2, device)
    with torch.no_grad():
        state, weight, _ = optics.trace(wall, rays)
    cases = {"bare": ([r.cpu().numpy() for r in rays], np.ones(ray_count)),
             "optimized": ([s.cpu().numpy() for s in state], weight.cpu().numpy())}

    if goal == "throw":
        half, bins, edges, target = 30.0, 60, np.linspace(0, 30, 31), 2.0  # 1 degree bins
        pixel = np.radians(2 * half / bins) ** 2
        ring = 2 * np.pi * (np.cos(np.radians(edges[:-1])) - np.cos(np.radians(edges[1:])))
        scale = 1 / optics.bare_on_axis_intensity()
        unit, names = "intensity / bare on-axis", ("x angle (deg)", "y angle (deg)", "angle from axis (deg)")

        def coordinates(s):
            _, _, _, dx, dy, dz = s
            return (np.degrees(np.arctan2(dx, dz)), np.degrees(np.arctan2(dy, dz)),
                    np.degrees(np.arccos(np.clip(dz, -1, 1))))
    else:
        half, bins, edges, target = 40.0, 80, np.linspace(0, 40, 41), optics.SPOT_RADIUS  # 1 mm bins
        pixel = (2 * half / bins) ** 2
        ring = np.pi * (edges[1:] ** 2 - edges[:-1] ** 2)
        scale = 1.0
        unit, names = "flux fraction per mm$^2$", (
            f"x at {optics.SPOT_DISTANCE:g} mm (mm)", f"y at {optics.SPOT_DISTANCE:g} mm (mm)", "radius (mm)")

        def coordinates(s):
            ox, oy, oz, dx, dy, dz = s
            t = (optics.SPOT_DISTANCE - oz) / np.maximum(dz, 1e-6)
            x, y = ox + dx * t, oy + dy * t
            return x, y, np.hypot(x, y)

    maps, profiles = {}, {}
    for label, (s, w) in cases.items():
        u, v, radial = coordinates(s)
        counts, _, _ = np.histogram2d(u, v, bins=bins, range=[[-half, half]] * 2, weights=w)
        maps[label] = counts / ray_count / pixel * scale
        ring_counts, _ = np.histogram(radial, edges, weights=w)
        profiles[label] = ring_counts / ray_count / ring * scale
    figure, axes = plt.subplots(1, 3, figsize=(18, 5), constrained_layout=True)
    for axis, label in zip(axes[:2], maps):
        # each map gets its own scale: the optimized beam is far brighter than the bare LEDs,
        # so a shared scale would render the bare map black. The profile panel compares them on one scale.
        vmax = float(np.percentile(maps[label], 99.9))
        image = axis.imshow(maps[label].T, origin="lower", extent=[-half, half, -half, half],
                            vmin=0, vmax=vmax, cmap="inferno")
        axis.add_patch(Circle((0, 0), target, fill=False, ec="white", ls="--", lw=1.2))
        axis.set(title=f"{label} (color max {vmax:.3g})", xlabel=names[0], ylabel=names[1], aspect="equal")
        figure.colorbar(image, ax=axis, shrink=0.8, label=unit)
    centers = (edges[:-1] + edges[1:]) / 2
    for label, values in profiles.items():
        axes[2].plot(centers, values, color=COLORS[label], lw=2, label=label)
    if goal == "throw":
        # bare LEDs are normalized by their own on-axis intensity, so the bare curve must follow the datasheet pattern
        expected = np.interp(np.radians(centers), optics.PATTERN_ANGLE, optics.PATTERN_INTENSITY)
        axes[2].plot(centers, expected, "k:", lw=1.5, label="datasheet pattern")
        print(f"datasheet relative intensity: at 0 deg = {optics.PATTERN_INTENSITY[0]:.3f}, "
              f"max = {optics.PATTERN_INTENSITY.max():.3f} at {np.degrees(optics.PATTERN_ANGLE[optics.PATTERN_INTENSITY.argmax()]):.1f} deg")
    axes[2].axvline(target, color="k", ls="--", lw=0.8)
    axes[2].set(title="azimuthally averaged profile", xlabel=names[2], ylabel=unit)
    axes[2].legend()
    axes[2].grid(alpha=0.3)
    figure.savefig(path, dpi=130)
    plt.close(figure)


def plot_degree_sweep(folder, path):
    rows = sorted((json.loads(p.read_text()) for p in folder.glob("degree_*/summary.json")),
                  key=lambda row: row["degree"])
    if len(rows) < 2:
        return False
    figure, axis = plt.subplots(figsize=(6, 4))
    axis.plot([row["degree"] for row in rows], [row["joint_score"] for row in rows], "o-", color=COLORS["optimized"])
    axis.set(xlabel="polynomial degree", ylabel="optimizer score (training rays)")
    axis.grid(alpha=0.3)
    figure.tight_layout()
    figure.savefig(path, dpi=130)
    plt.close(figure)
    return True


# ---------------------------------------------------------------- entry points

def make_plots(wall, depth, goal, folder, device, ray_count=400_000):
    """all 3D figures for one wall; call this from optimize.py after the optimization if you prefer"""
    folder.mkdir(parents=True, exist_ok=True)
    plot_wall(wall, depth, folder / "wall3d.png", device)
    plot_rays(wall, depth, goal, folder / "rays3d.png", device)
    plot_distribution(wall, goal, folder / "distribution3d.png", device, ray_count)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("goal", choices=["throw", "spot"])
    parser.add_argument("--degree", type=int, default=None,
                        help="use output/<goal>/degree_<n>/summary.json from a sweep instead of output/<goal>/summary.json")
    parser.add_argument("--rays", type=int, default=400_000, help="rays for the far-field distribution")
    parser.add_argument("--device", default="auto", help="mps|cuda|cpu")
    args = parser.parse_args()

    device = optics.pick_device(args.device)
    goal_folder = Path(__file__).resolve().parents[2] / "output" / args.goal
    folder = goal_folder / f"degree_{args.degree}" if args.degree is not None else goal_folder
    summary = json.loads((folder / "summary.json").read_text())
    if "middle_coefficients" not in summary:
        raise SystemExit(f"{folder / 'summary.json'} has no 3D coefficients. "
                         "Re-run optimize.py for this goal, or pass --degree to use a sweep result.")

    wall = wall_from_summary(summary, device)
    make_plots(wall, summary["depth_mm"], args.goal, folder, device, args.rays)
    if args.degree is None and plot_degree_sweep(goal_folder, goal_folder / "degree_sweep3d.png"):
        print("wrote degree_sweep3d.png")
    print(f"wrote 3D figures to {folder}")


if __name__ == "__main__":
    main()
