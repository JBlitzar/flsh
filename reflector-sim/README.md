# reflector-sim

3D Monte Carlo raytracer and polynomial optimizer for a foil-lined reflector over the flsh 3x3 LED board (9 OSRAM GW PUSTA1.PM, 3.6 mm dome each, 5 mm pitch on a 40 mm diameter board). Also keeps the 2D planar-slice version for rapid iteration.

## Getting started

Needs [uv](https://docs.astral.sh/uv/). Run from this folder:

```bash
uv run --script test_optics.py      # physics checks
uv run --script optimize2d.py throw   # straight beam, ~2 min (2D slice)
uv run --script optimize2d.py spot    # focus at 75 mm, ~2 min (2D slice)
uv run --script optimize.py throw     # 3D throw optimization, ~5 min
uv run --script optimize.py spot      # 3D spot optimization, ~5 min
uv run --script plots3d.py throw
uv run --script plots3d.py spot
```

Results go to `output/<goal>/`: `summary.json`, `profile_row.csv`, `profile_diagonal.csv`, `rays.png`, `distribution.png`.

Options: `--degree 6`, `--budget 120` (optimizer seconds), `--max-depth 40` (mm), `--rays 200000`, `--device auto|mps|cuda|cpu`, `--sweep` (degrees 2-10, `--budget` each).

## Model

- Three main reflector shapes are supported:
  - **Round paraboloid**: focus at `(0, FOCUS_HEIGHT)`. Collimates a point source at the focus for a straight beam.
  - **Round ellipsoid**: foci at `(0, FOCUS_HEIGHT)` and `(0, SPOT_DISTANCE)`. Focuses light to a spot on the axis.
  - **Freeform 3D wall**: half-width `R(z, φ) = a0(z) + a4(z) cos 4φ + a8(z) cos 8φ`. The three Bernstein profiles `a0, a4, a8` are degree-6 on `0 ≤ z ≤ depth`. Row and diagonal profiles are independently optimized, then blended via `cos 4φ` and `cos 8φ` to create a square-ish shape that follows the 3×3 LED grid. `depth` is shared; each slice picks its own half-width bounds.
- Each LED is a `R1.8 mm` silicone dome centered `0.35 mm` above the board (top at `2.15 mm`). Emission follows the datasheet p12 pattern (`datasheet/radiation_pattern.json`). The in-plane ray density per angle follows `I(θ)` directly (no extra sin θ factor in a slice).
- Foil reflects `85%`. Light sent back toward the board is lost. Rays are dropped after 4 bounces.
- Optimization starts from the best exact conic (parabola for `throw`, ellipse for `spot`) and runs SciPy Powell (or L-BFGS-B with hybrid torch+finite-diff gradients) on a fixed ray set with a smoothed score. Reported scores come from fresh validation rays.

## Scores

- `throw`: peak intensity within +2° of the axis relative to bare LEDs (`throw_gain`). Flashlight throw scales with its square root: `ANSI FL1 throw = 2·√(peak candela)`.
- `spot`: fraction of emitted light landing within ±10 mm at 75 mm distance (`spot_fraction`). Compares against bare LEDs' 1.7% baseline.

2D gains are much lower than 3D gains because a planar slice concentrates light in one direction only. h-bot's 3D sim gives 12.8× with perfect foil; our 3D 2D and 3D results are reported separately. For reference: best 3D paraboloid ≈ 11–13× peak gain (depending on foil reflectance); best 3D ellipsoid ≈ 45–50% in the ±10 mm spot at 75 mm (vs 1.7% bare). The 2D row-slice best so far: 2.86× throw gain (≈90% of the brightness-bound ceiling); ±10 mm spot ≈ 49% of emitted light (vs 13% bare). These 2D figures are ~√(3D gain).

## Performance

The tracer is vectorized in PyTorch and defaults to the GPU (Apple MPS or CUDA). Benchmarks on an M‑series Mac:

```
MPS: 31 ms per 200k‑ray evaluation
CPU: 145 ms per 200k‑ray evaluation
Metal kernel: 20 ms per 200k‑ray hit search
```

## Directory layout

```
reflector-sim/
├─ pyproject.toml          # project metadata, deps
├─ .venv/                  # virtual environment
├─ datasheet/              # radiation_pattern.json, p12-12.png, digitize.py
├─ optics.py               # 3D torch tracer, core optics
├─ optics2d.py             # 2D planar-slice torch tracer
├─ walls.py                # Bernstein / freeform wall definitions
├─ seeds.py                # exact conic starting profiles
├─ optimize.py             # 3D optimizer with hybrid gradients
├─ optimize2d.py           # 2D optimizer (Powell / L-BFGS-B)
├─ objective.py            # differentiable score + hybrid gradients
├─ gradients.py            # hybrid gradient check (autograd + rim FD)
├─ compare_mirella.py      # MIRELLA vs optimized reflector
├─ mirella.py              # MIRELLA profile extraction + wall
├─ test_optics.py          # 3D physics checks
├─ test_optics2d.py        # 2D physics checks
├─ test_mirella.py         # MIRELLA profile checks
├─ bench.py                # timing script
├─ output/                 # per-goal dirs: throw/, spot/
├─ plots.py                # rays(), distribution(), degree_sweep()
└─ README.md
```
