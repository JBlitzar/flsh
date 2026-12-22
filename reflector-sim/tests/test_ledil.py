"""checks the LEDiL wall extraction against the dimensioned drawing and a short trace"""
import numpy as np
from typing import TypedDict

from reflector_sim.parts import ledil
from reflector_sim.core import optics

class ExpectedProfile(TypedDict):
    lip: tuple[float, float]
    rim: tuple[float, float]
    aperture: float


EXPECTED: dict[str, ExpectedProfile] = {
    "alise70": {"lip": (13.04, 2.6), "rim": (31.97, 43.2), "aperture": 25.0},
    "barbara_s": {"lip": (10.28, 0.0), "rim": (33.43, 43.45), "aperture": 19.22},
    "barbara_pf": {"lip": (12.20, 0.66), "rim": (33.43, 40.36), "aperture": 22.16},
}

for part, expected in EXPECTED.items():
    z, r = ledil.profile(part)
    assert np.all(np.diff(z) > 0) and np.all(r > 0), part
    assert np.ptp(r) > 15, part
    lip, rim = expected["lip"], expected["rim"]
    assert abs(z[0] - lip[1]) < 0.02 and abs(r[0] - lip[0]) < 0.02, (part, z[0], r[0])
    assert abs(z[-1] - rim[1]) < 0.02 and abs(r[-1] - rim[0]) < 0.02, (part, z[-1], r[-1])
    # the drawn lip is the wall's outer edge: it must enclose the dimensioned aperture
    assert expected["aperture"] / 2 <= r[0] <= expected["aperture"] / 2 + 1.5, part
    reference = ledil.wall(part)
    assert abs(reference.lip_height - z[0]) < 1e-5 and abs(reference.depth - (z[-1] - z[0])) < 1e-4
    assert np.allclose(ledil.wall(part, offset=0.5).r, reference.r - 0.5)

device = optics.pick_device()
rays = optics.sample_rays(20000, 101, device)
for part in EXPECTED:
    state, weight, _ = ledil.trace(ledil.wall(part, device=device), rays)
    metrics = optics.metrics(state, weight)
    assert 0.4 < metrics["flux_out"] < 0.95, (part, metrics["flux_out"])
    assert metrics["soft_throw_gain"] > 2, (part, metrics["soft_throw_gain"])
    assert 5 < ledil.fwhm_deg(state, weight) < 45, part

print("all LEDiL checks passed")
