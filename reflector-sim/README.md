# reflector-sim

2D (planar slice) raytracer and polynomial optimizer for a foil-lined reflector over the flsh LED board (3x3 GW PUSTA1.PM, 5 mm pitch).

## Getting started

Needs [uv](https://docs.astral.sh/uv/). Run from this folder:

```bash
uv run --script test_optics2d.py      # physics checks
uv run --script optimize2d.py throw   # straight beam, ~2 min
uv run --script optimize2d.py spot    # focus at 75 mm, ~2 min
```

Results go to `output/<goal>/`: `summary.json`, `profile_row.csv`, `profile_diagonal.csv`, `rays.png`, `distribution.png`.

Options: `--degree 6`, `--budget 120` (optimizer seconds), `--max-depth 40` (mm), `--rays 100000`, `--device auto|mps|cuda|cpu`, `--sweep` (degrees 2-10, `--budget` each).

## Model

- Two planar slices through the board center: a row (LEDs at x = -5, 0, 5 mm) and a diagonal (LEDs at about -7.1, 0, 7.1 mm). They are the two cuts a 4-fold freeform reflector blends between.
- Each LED is a 3.6 mm dome emitting with the intensity-vs-angle curve digitized from page 12 of the OSRAM datasheet (`datasheet/`, from h-bot's flsh-reflector sim). In a slice, the in-plane ray density follows I(theta) directly.
- Foil reflects 85%. Light sent back toward the board is lost. Rays are dropped after 4 bounces.
- Walls are mirrored: half-width w(z) is a Bernstein polynomial on 0 <= z <= depth, so keeping its coefficients within 12.5-30 mm keeps the wall clear of the 1206 caps and inside the 60 mm opening. Both slices share one depth; each picks its own widths.
- Optimization starts from the best exact conic (parabola for `throw`, ellipse for `spot`) and runs SciPy Powell on a fixed ray set with a smoothed score. Reported scores come from fresh rays.

## Scores

- `throw`: peak intensity within +-2 deg of the axis relative to bare LEDs (`throw_gain`). Flashlight throw scales with its square root.
- `spot`: fraction of emitted light landing within +-10 mm at 75 mm (`spot_fraction`).

2D gains are much lower than 3D gains because a slice concentrates light in one direction only. For the same paraboloid, h-bot's 3D sim gives 12.8x and this 2D slice gives 2.8x.

## Performance

The tracer is vectorized in PyTorch and defaults to the GPU (Apple MPS or CUDA). `uv run --script bench.py` times one optimizer evaluation per device; on an M-series Mac, MPS was about 4x faster than CPU.
