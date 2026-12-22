"""checks the generic revolved profile loader and wall interpolation"""
import tempfile
from pathlib import Path
from unittest.mock import patch

import torch

from reflector_sim.parts.reflector import ProfileWall, load_profile
from reflector_sim.parts import reflector

wall = ProfileWall([0.0, 10.0], [10.0, 20.0], device="cpu")
assert wall.lip_height == 0.0 and wall.depth == 10.0
z = torch.tensor([0.0, 5.0, 10.0])
assert torch.allclose(wall.radius(z), torch.tensor([10.0, 15.0, 20.0]))
assert torch.allclose(wall.slope(z), torch.ones(3))

with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "profile.csv"
    path.write_text("z_mm,r_mm\n0,10\n10,20\n")
    z_in, r_in = load_profile(path)
    assert list(z_in) == [0.0, 10.0] and list(r_in) == [10.0, 20.0]
    with patch("sys.argv", ["reflector", str(path), "--rays", "256", "--device", "cpu"]), \
            patch.object(reflector.farfield, "plot") as plot, patch.object(Path, "mkdir"):
        reflector.main()
        plot.assert_called_once()

print("all checks passed")
