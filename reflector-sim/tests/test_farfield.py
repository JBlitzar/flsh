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
    profile, bars = figure.axes[-2:]
    for panel in (profile, bars):
        span = panel.get_subplotspec()
        assert span.colspan.stop - span.colspan.start == 2
    occupied = set()
    for panel in [axis for axis in figure.axes if axis.images] + [profile, bars]:
        span = panel.get_subplotspec()
        cells = {(row, column) for row in span.rowspan for column in span.colspan}
        assert not occupied.intersection(cells), count
        occupied.update(cells)
    expected = sorted((float(optics.soft_throw_gain(state, weight))
                       for state, weight in states.values()), reverse=True)
    assert np.allclose([bar.get_width() for bar in bars.patches], expected)
    assert bars.get_xlim()[0] == 0
    assert len(bars.texts) == count
    assert bars.get_yticklabels()[0].get_text() == f"design {count - 1}"
    plt.close(figure)

print("all far-field checks passed")
