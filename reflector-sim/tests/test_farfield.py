"""Check summary panel spans, ordering, and raw-ray throw scores."""
from unittest.mock import patch

import matplotlib.pyplot as plt
import numpy as np
import torch

from reflector_sim.core import farfield
from reflector_sim.core import optics

device = optics.pick_device()
rays = optics.sample_rays(4096, 101, device)

for count in (1, 2, 3, 4, 5, 12, 13):
    states = {f"design {index}": (rays, torch.full_like(rays[0], (index + 1) / count))
              for index in range(count)}
    with patch("matplotlib.figure.Figure.savefig"), patch.object(farfield.plt, "close"):
        farfield.plot(states, "unused.png", "layout check")
        figure = plt.gcf()
    wide = count >= 6
    bars = next(axis for axis in figure.axes if axis.get_xlabel().startswith("gain"))
    ansi = next(axis for axis in figure.axes if axis.get_xlabel().startswith("ANSI"))
    profile = next(axis for axis in figure.axes
                   if axis.lines and axis.get_ylabel().startswith("intensity"))
    assert profile.get_subplotspec().colspan.stop - profile.get_subplotspec().colspan.start == 2
    assert bars.get_subplotspec().colspan.stop - bars.get_subplotspec().colspan.start == (3 if wide else 2)
    occupied = set()
    for panel in [axis for axis in figure.axes if axis.images] + [profile, bars]:
        span = panel.get_subplotspec()
        cells = {(row, column) for row in span.rowspan for column in span.colspan}
        assert not occupied.intersection(cells), count
        occupied.update(cells)
    ranked = sorted(states.values(), key=lambda item: float(optics.soft_throw_gain(*item)), reverse=True)
    metrics = [optics.metrics(state, weight) for state, weight in ranked]
    assert np.allclose([bar.get_width() for bar in bars.patches],
                       [float(optics.soft_throw_gain(state, weight)) for state, weight in ranked]
                       + [m["throw_gain"] for m in metrics])
    assert np.allclose([bar.get_width() for bar in ansi.patches],
                       [farfield.ansi_throw_meters(m["throw_gain"]) for m in metrics])
    assert bars.get_xlim()[0] == 0
    assert len(bars.texts) == 2 * count and len(ansi.texts) == count
    assert bars.get_yticklabels()[0].get_text() == f"design {count - 1}"
    plt.close(figure)

print("all far-field checks passed")
