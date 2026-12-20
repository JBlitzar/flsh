# reflector-sim

3D Monte Carlo raytracer and polynomial optimizer for a foil-lined reflector over the flsh 3x3 LED board (9 OSRAM GW PUSTA1.PM, 3.6 mm dome each, 5 mm pitch on a 40 mm diameter board).

## Getting started

Needs [uv](https://docs.astral.sh/uv/). Run from this folder:

```bash
uv run --script test_optics.py
uv run --script optimize.py throw --max-aperture 60
uv run --script optimize.py spot --max-aperture 60
uv run --script compare_mirella.py
```

Each run writes `output/<goal>/summary.json`, `validation.json`, `wall3d.png`, `rays3d.png` and `distribution3d.png`. To regenerate figures from a saved summary, run `uv run --script plots3d.py throw` (add `--degree N` to read a sweep result).

Options:

- `--max-aperture 60`: maximum reflector opening diameter in mm. This is the only user-set size constraint. The optimizer chooses the wall depth, bounded only by the deepest exact conic that fits the aperture.
- `--degree 6`: Bernstein polynomial degree.
- `--budget 30`: iteration budget, not wall-clock seconds. It becomes `budget × rays / seed_rays × 4` L-BFGS-B iterations; converged runs stop on `ftol`/`gtol` long before the cap (typically 7-8 iterations, 4-7 s at 200k rays on MPS).
- `--rays 200000`: rays per evaluation.
- `--device auto|mps|cuda|cpu`.
- `--sweep`: optimize degrees 2-10, `--budget` each.

The aperture is a diameter; the wall radius bound is half of it. `MIN_RADIUS = 12.5` mm is the footprint of the 1206 LED caps.

## Model

- Three starting shapes:
  - **Round paraboloid**: focus at `(0, FOCUS_HEIGHT)`. Collimates a point source at the focus into a straight beam.
  - **Round ellipsoid**: foci at `(0, FOCUS_HEIGHT)` and `(0, SPOT_DISTANCE = 75 mm)`. Focuses light to a spot on the axis.
  - **Edge-ray (CEC) wall**: an ellipse with foci at a source edge and a target edge, through the wall base. Used as a spot seed.
- Each starting shape is cut where its radius reaches the aperture, so its depth follows from the aperture.
- **Freeform 3D wall**: half-width `R(z, φ) = a0(z) + a4(z) cos 4φ + a8(z) cos 8φ`. The three Bernstein profiles `a0, a4, a8` are degree-6 on `0 ≤ z ≤ depth`. Row and diagonal profiles are independently optimized, then blended via `cos 4φ` and `cos 8φ` to create a square-ish shape that follows the 3×3 LED grid.
- The three Bernstein profiles are capped at `max_aperture / 2`. `summary.json` reports the achieved `aperture_mm` after the `cos 4φ`/`cos 8φ` blend, which can differ slightly from the cap between azimuths. Depth is an optimizer variable, bounded by `walls.depth_limit(max_radius)` (the f_min parabola, or the spot ellipse apex, whichever is deeper).
- Every candidate seed is fitted and scored on the optimization rays; the best-scoring seed is passed to L-BFGS-B.
- Each LED is an `R1.8 mm` silicone dome centered `0.35 mm` above the board (top at `2.15 mm`). Emission follows the datasheet p12 pattern (`datasheet/radiation_pattern.json`). Rays start on the dome as a uniform-luminance disc.
- Foil reflects `85%`. Light sent back toward the board is lost. Rays are dropped after 4 bounces.
- The optimizer sees a fixed ray set and a smoothed score. `summary.json` reports training scores; `validation.json` reports fresh rays (Sobol seeds 101 and 102).

## Scores

- `throw_gain`: on-axis intensity within ±2° relative to bare LEDs. Flashlight throw scales with its square root: `ANSI FL1 throw = 2·√(peak candela)`. `soft_throw_gain` is the Gaussian-window version used for optimization and validation.
- `spot_fraction`: fraction of emitted light landing within ±10 mm at 75 mm distance. Bare LEDs give 1.7%.

Current results at 60 mm aperture, degree 6 (held-out rays):

| goal | validation score | other metrics |
|---|---|---|
| throw | `soft_throw_gain` 12.94 | `throw_gain` 16.24, `flux_out` 0.926 |
| spot | `soft_spot_fraction` 35.31% | `spot_fraction` 35.66%, `flux_out` 0.905 |

Both runs start from an exact conic and improve on it. The 60 mm input produces a 60.0 mm wall for throw and a 58.6 mm wall for spot; `summary.json` reports the achieved `aperture_mm`. Allow more aperture (for example `--max-aperture 100`) to trade a larger reflector for a deeper, higher-gain wall.

For reference, the same 3D model gives the LEDiL MIRELLA-G2-S (base ring on the board, 85% metallization) 5.9× throw gain and 7.5% spot fraction at 75 mm.

## MIRELLA comparison

`uv run --script compare_mirella.py [--base-height 0] [--rays 400000]` traces the MIRELLA-G2-S profile as a surface of revolution and compares it with bare LEDs, the optimized throw wall and the optimized spot wall. It reads the current `output/<goal>/summary.json`, so run the optimizers first. It sweeps base height and metallization reflectance, and writes `output/mirella/summary.json`, `profile.csv`, `rays.png`, `distribution.png`, `distribution_spot.png`, `distribution3d.png` and `distribution3d_spot.png`.

`uv run --script mirella.py [drawing.pdf]` re-checks the extracted profile against the mechanical drawing and writes `output/mirella/profile_check.png`; without a PDF path it reads `/tmp/mirella/mech2.pdf`.

## Performance

Measured on an M-series Mac with 200k rays:

```
MPS: 26 ms per evaluation
CPU: 0.61 s per evaluation
```

The tracer is vectorized in PyTorch. For freeform walls on MPS it uses a fused Metal hit-search kernel, with the torch implementation as the reference and fallback.
