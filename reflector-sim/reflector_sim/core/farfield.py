"""Far-field maps, azimuthally averaged profiles, and central-beam throw scores.

Each reflector's own script renders itself with `plot({label: (state, weight)}, path, title)`;
`compare_reflectors.py` passes every modeled reflector at once.
"""
import math

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from . import optics

HALF_DEG, BINS, TARGET_DEG = 30.0, 60, optics.THROW_CONE_DEG


def maps(states):
    """(angle map, radial profile, edges) per label; map = intensity relative to bare LEDs"""
    edges = np.linspace(0, HALF_DEG, 31)
    pixel = math.radians(2 * HALF_DEG / BINS) ** 2
    ring = 2 * np.pi * (np.cos(np.radians(edges[:-1])) - np.cos(np.radians(edges[1:])))
    scale = 1 / optics.bare_on_axis_intensity()
    angular, radial = {}, {}
    for label, (state, weight) in states.items():
        dx, dy, dz = (component.cpu().numpy() for component in state[3:6])
        weights = weight.cpu().numpy()
        u, v = np.degrees(np.arctan2(dx, dz)), np.degrees(np.arctan2(dy, dz))
        counts, _, _ = np.histogram2d(u, v, bins=BINS, range=[[-HALF_DEG, HALF_DEG]] * 2,
                                      weights=weights)
        angular[label] = counts / len(weights) / pixel * scale
        angle = np.degrees(np.arccos(np.clip(dz, -1, 1)))
        counts, _ = np.histogram(angle, edges, weights=weights)
        radial[label] = counts / len(weights) / ring * scale
    return angular, radial, edges


def plot(states, path, title):
    angular, radial, edges = maps(states)
    labels = list(states)
    summary_start = 2 * math.ceil(len(labels) / 2)
    cells = summary_start + 4
    columns = 4 if len(labels) >= 3 else 2
    rows = math.ceil(cells / columns)
    figure = plt.figure(figsize=(4.6 * columns, 4.4 * rows), constrained_layout=True)
    grid = figure.add_gridspec(rows, columns)
    colors = plt.rcParams["axes.prop_cycle"].by_key()["color"]
    for index, label in enumerate(labels):
        row, column = divmod(index, columns)
        panel = figure.add_subplot(grid[row, column])
        scale_max = max(float(np.percentile(angular[label], 99.9)), 1e-12)
        image = panel.imshow(angular[label].T, origin="lower",
                             extent=[-HALF_DEG, HALF_DEG] * 2, vmin=0, vmax=scale_max,
                             cmap="inferno", aspect="equal")
        panel.add_patch(plt.Circle((0, 0), TARGET_DEG, fill=False, ec="white", ls="--", lw=1.2))
        panel.set(title=label, xlabel="x angle (deg)", ylabel="y angle (deg)")
        figure.colorbar(image, ax=panel, shrink=0.85, label="intensity / bare on-axis")
    row, column = divmod(summary_start, columns)
    profile = figure.add_subplot(grid[row, column:column + 2])
    centers = (edges[:-1] + edges[1:]) / 2
    for index, label in enumerate(labels):
        profile.plot(centers, radial[label], lw=1.8, color=colors[index % len(colors)], label=label)
    profile.axvline(TARGET_DEG, color="k", ls="--", lw=0.8)
    profile.set(xlabel="angle from axis (deg)", ylabel="intensity / bare on-axis",
                title="azimuthally averaged")
    profile.set_ylim(0, 1.5 * max(max(values) for values in radial.values()))
    profile.grid(alpha=0.3)
    profile.legend(fontsize=7, ncol=3, loc="upper right", frameon=False)
    row, column = divmod(summary_start + 2, columns)
    bars = figure.add_subplot(grid[row, column:column + 2])
    scores = {label: optics.metrics(*states[label]) for label in labels}
    ranked = sorted(labels, key=lambda label: scores[label]["soft_throw_gain"], reverse=True)
    values = [scores[label]["soft_throw_gain"] for label in ranked]
    bars.barh(ranked, values)
    for index, label in enumerate(ranked):
        bars.text(values[index] + max(values) * 0.015, index,
                  f"{values[index]:.2f} / {scores[label]['throw_gain']:.2f}",
                  va="center", fontsize=8)
    bars.invert_yaxis()
    bars.set(xlabel="gain relative to bare on-axis", xlim=(0, max(values) * 1.35),
             title=f"central throw: Gaussian σ = {TARGET_DEG:g}°\n"
                   f"bars: soft, labels: soft / hard ±{TARGET_DEG:g}°")
    bars.tick_params(axis="y", labelsize=8)
    bars.set_axisbelow(True)
    bars.grid(axis="x", alpha=0.3)
    if title:
        figure.suptitle(title)
    figure.savefig(path, dpi=130)
    plt.close(figure)
