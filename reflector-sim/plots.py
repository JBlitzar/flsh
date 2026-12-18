"""figures for the 2D reflector optimization"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch

import optics2d as optics

COLORS = {"bare": "0.6", "conic": "tab:blue", "conic fit": "tab:cyan", "optimized": "tab:red"}


def rays(walls, ray_sets, goal, path, count=150):
    figure, axes = plt.subplots(1, 2, figsize=(12, 7))
    end = 75.0 if goal == "spot" else None
    for axis, (name, wall) in zip(axes, walls.items()):
        subset = tuple(r[:count] for r in ray_sets[name])
        state, weight, history = optics.trace(wall, subset, record=True)
        stop = end or wall.depth + 25
        final_x = optics.landing_x(state, stop).cpu().numpy()
        points = [(x.cpu().numpy(), z.cpu().numpy()) for x, z in history]
        for i in range(count):
            xs = [p[0][i] for p in points] + [final_x[i]]
            zs = [p[1][i] for p in points] + [stop]
            axis.plot(xs, zs, color="orange" if weight[i] > 0 else "0.8", lw=0.5, alpha=0.7)
        z = torch.linspace(0, wall.depth, 200, device=state[0].device)
        width = wall.half_width(z).cpu().numpy()
        axis.plot(width, z.cpu().numpy(), "k", lw=2)
        axis.plot(-width, z.cpu().numpy(), "k", lw=2)
        axis.plot(optics.SLICES[name], [optics.FOCUS_HEIGHT] * 3, "s", color="gold", ms=8)
        if goal == "spot":
            axis.plot([-10, 10], [75, 75], "g", lw=4)
        axis.set(title=f"{name} slice", xlabel="x (mm)", ylabel="z (mm)", aspect="equal", xlim=(-45, 45), ylim=(-2, stop))
    figure.tight_layout()
    figure.savefig(path, dpi=130)
    plt.close(figure)


def distribution(states, goal, path):
    figure, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    bins = np.linspace(-30, 30, 121) if goal == "throw" else np.linspace(-40, 40, 161)
    for axis, name in zip(axes, optics.SLICES):
        for label, by_slice in states.items():
            state, weight = by_slice[name]
            if goal == "throw":
                values = torch.rad2deg(torch.atan2(state[2], state[3]))
                scale = 1 / (np.radians(bins[1] - bins[0]) * optics.bare_on_axis_intensity())
            else:
                values, scale = optics.landing_x(state, 75.0), 1 / (bins[1] - bins[0])
            counts, _ = np.histogram(values.cpu().numpy(), bins, weights=weight.cpu().numpy())
            axis.step(bins[:-1], counts / len(weight) * scale, where="post", color=COLORS[label], label=label)
        axis.set(title=f"{name} slice", xlabel="angle (deg)" if goal == "throw" else "x at 75 mm (mm)",
                 ylabel="intensity / bare on-axis" if goal == "throw" else "flux fraction per mm")
        axis.legend()
    figure.tight_layout()
    figure.savefig(path, dpi=130)
    plt.close(figure)


def degree_sweep(rows, path):
    figure, axis = plt.subplots(figsize=(6, 4))
    degrees = [row["degree"] for row in rows]
    for label in ("conic", "optimized"):
        axis.plot(degrees, [row["joint_score"][label] for row in rows], "o-", color=COLORS[label], label=label)
    axis.set(xlabel="polynomial degree", ylabel=rows[0]["score"] + " (mean of slices, fresh rays)")
    axis.legend()
    figure.tight_layout()
    figure.savefig(path, dpi=130)
    plt.close(figure)
