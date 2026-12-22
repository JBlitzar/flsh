"""Small end-to-end checks of the scipy objective and seed selection."""
import numpy as np

from reflector_sim import optimize
from reflector_sim.core import optics, walls

device = optics.pick_device()
for goal in ("throw", "spot"):
    for freeform in (False, True):
        params, metadata = optimize.run(goal, 2, 0, 40, 256, device, freeform, seed_ray_count=256)
        assert len(params) == 1 + 3 * (3 if freeform else 1)
        assert np.all(np.isfinite(params))
        assert 5 <= params[0] <= walls.depth_limit(20)
        assert np.all((params[1:] >= walls.MIN_RADIUS) & (params[1:] <= 20))
        assert metadata["evaluations"] > 0 and np.isfinite(metadata["joint_score"])
        rays = optics.sample_rays(256, 1, device)
        value, gradient = optimize.evaluate_with_optimizer(goal, 2, rays, device, params, freeform)
        assert np.isclose(value, -metadata["joint_score"], rtol=1e-5)
        assert gradient.shape == params.shape and np.all(np.isfinite(gradient))

try:
    optimize.choose_seed([], 2, 20, 40, (), "throw", device, False)
except ValueError:
    pass
else:
    raise AssertionError("empty seed candidates must be rejected")

print("all optimizer checks passed, device", device)
