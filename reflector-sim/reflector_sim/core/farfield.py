"""Far-field maps, azimuthally averaged profiles, and central-beam throw scores.

Each part module writes its own figure by calling `plot({label: (state, weight)}, path, title)`;
`compare_reflectors.py` passes every modeled reflector at once.
"""
import math

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from . import optics

HALF_DEG, BINS, TARGET_DEG = 30.0, 60, optics.THROW_CONE_DEG
BOARD_LUMENS = 5000.0  # assumed flsh board output; ANSI FL1 throw = 2*sqrt(candela), scales as sqrt(lumens)


def ansi_throw_meters(throw_gain):
    """FL1 throw in meters from the hard +-1.5 deg cone as a peak-candela proxy"""
    candela = throw_gain * optics.bare_on_axis_intensity() * BOARD_LUMENS
    return 2 * math.sqrt(max(candela, 0.0))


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
    columns = 6 if len(labels) >= 6 else 2
    map_rows = math.ceil(len(labels) / columns)
    wide = columns >= 5  # profile and bars share a row only when there is room
    rows = map_rows + (1 if wide else 2)
    figure = plt.figure(figsize=(4.6 * columns, 5.6 * rows), constrained_layout=True)
    grid = figure.add_gridspec(rows, columns)
    colors = plt.rcParams["axes.prop_cycle"].by_key()["color"]
    for index, label in enumerate(labels):
        row, column = divmod(index, columns)
        panel = figure.add_subplot(grid[row, column])
        scale_max = max(float(np.percentile(angular[label], 99.9)), 1e-12)
        image = panel.imshow(angular[label].T, origin="lower",
                             extent=(-HALF_DEG, HALF_DEG, -HALF_DEG, HALF_DEG), vmin=0, vmax=scale_max,
                             cmap="inferno", aspect="equal")
        panel.add_patch(plt.Circle((0, 0), TARGET_DEG, fill=False, ec="white", ls="--", lw=1.2))
        panel.set(title=label, xlabel="x angle (deg)", ylabel="y angle (deg)")
        figure.colorbar(image, ax=panel, shrink=0.85, label="intensity / bare on-axis")
    summary_row = map_rows
    profile = figure.add_subplot(grid[summary_row, 0:2] if wide else grid[summary_row, :])
    centers = (edges[:-1] + edges[1:]) / 2
    for index, label in enumerate(labels):
        profile.plot(centers, radial[label], lw=1.8, color=colors[index % len(colors)], label=label)
    profile.axvline(TARGET_DEG, color="k", ls="--", lw=0.8)
    profile.set(xlabel="angle from axis (deg)", ylabel="intensity / bare on-axis",
                title="azimuthally averaged")
    profile.set_ylim(0, 1.5 * max(max(values) for values in radial.values()))
    profile.grid(alpha=0.3)
    profile.legend(fontsize=7, ncol=2, loc="upper right", frameon=False)
    bars = figure.add_subplot(grid[summary_row, 2:columns] if wide else grid[summary_row + 1, :])
    scores = {label: optics.metrics(*states[label]) for label in labels}
    ranked = sorted(labels, key=lambda label: scores[label]["soft_throw_gain"], reverse=True)
    series = [("soft", lambda s: s["soft_throw_gain"]),
              (f"hard ±{TARGET_DEG:g}°", lambda s: s["throw_gain"]),
              ("ANSI FL1 (m)", lambda s: ansi_throw_meters(s["throw_gain"]))]
    height, positions = 0.27, np.arange(len(ranked))
    series_colors = ["#9467bd", "#1f77b4", "#ff7f0e"]  # soft purple, hard blue, ANSI throw orange

    # offsets place ANSI FL1 (whose axis sits at the top) above the two gain rows
    def bar_row(axis, offset, values, label, color, alpha=None):
        kwargs = {} if alpha is None else {"alpha": alpha}
        axis.barh(positions + (offset - 1) * height, values, height=height, label=label,
                  color=color, **kwargs)
        span = limit if axis is bars else ansi_limit
        unit = " m" if axis is not bars else ""
        for index, value in enumerate(values):
            axis.text(value + span * 0.01, positions[index] + (offset - 1) * height,
                      f"{value:.1f}{unit}", va="center", fontsize=7)

    limit = 1.3 * max(pick(scores[label]) for name, pick in series[:2] for label in ranked)
    for offset, (name, pick) in enumerate(series[:2]):
        bar_row(bars, offset + 1, [pick(scores[label]) for label in ranked], name,
                series_colors[offset])
    ansi = bars.twiny()
    # the twiny axis composites above and its bars would cover the gain labels
    bars.set_zorder(ansi.get_zorder() + 1)
    bars.patch.set_visible(False)
    meters = [ansi_throw_meters(scores[label]["throw_gain"]) for label in ranked]
    ansi_limit = 1.3 * max(meters)
    bar_row(ansi, 0, meters, series[2][0], series_colors[2], alpha=1)
    bars.set_yticks(positions, ranked, fontsize=8)
    bars.invert_yaxis()
    bars.set_xlim(0, limit)
    ansi.set_xlim(0, ansi_limit)
    bars.set_xlabel("gain relative to bare on-axis")
    ansi.set_xlabel(f"ANSI FL1 throw at {BOARD_LUMENS:.0f} lm board output (m)", fontsize=9)
    bars.set_title("central throw")
    handles, labels_ = bars.get_legend_handles_labels()
    handles += ansi.get_legend_handles_labels()[0]
    labels_ += ansi.get_legend_handles_labels()[1]
    bars.legend(handles, labels_, fontsize=8, loc="lower right", frameon=False)
    bars.set_axisbelow(True)
    bars.grid(axis="x", alpha=0.3)
    if title:
        figure.suptitle(title)
    figure.savefig(path, dpi=130)
    plt.close(figure)
