# reflector-sim

3D Monte Carlo raytracer and polynomial optimizer for a foil-lined reflector over the flsh 3x3 LED board (9 OSRAM GW PUSTA1.PM, 3.6 mm dome each, 5 mm pitch on a 40 mm diameter board).

## Getting started

Needs [uv](https://docs.astral.sh/uv/). Run from this folder:

```bash
uv run --script test_optics.py
uv run --script optimize.py throw --max-aperture 80
uv run --script optimize.py spot --max-aperture 80
uv run --script optimize.py throw --max-aperture 80 --freeform
uv run --script mesh.py both
uv run --script compare_mirella.py
```

By default the wall is a surface of revolution. Add `--freeform` to optimize the optional three-profile basis.

Each run writes `output/<goal>/summary.json`, `validation.json`, `wall3d.png`, `rays3d.png` and `distribution3d.png`. To regenerate figures from a saved summary, run `uv run --script plots3d.py throw` (add `--degree N` to read a sweep result).

`mesh.py` turns a saved summary into a printable STL; see [Meshes](#meshes).

Options:

- `--max-aperture 80`: maximum reflector opening diameter in mm. This is the only user-set size constraint. The optimizer chooses the wall depth, bounded by `walls.depth_limit(max_radius)`: the deeper of the f_min parabola and the spot ellipsoid apex.
- `--degree 6`: Bernstein polynomial degree.
- `--freeform`: optimize three Bernstein profiles (row, 22.5 deg, diagonal) instead of one revolved profile.
- `--budget 30`: iteration budget, not wall-clock seconds. It becomes `budget * rays / seed_rays * 4` L-BFGS-B iterations; converged runs stop on `ftol`/`gtol` long before the cap (typically 6-9 iterations, 3-5 s at 200k rays on MPS).
- `--rays 200000`: rays per evaluation.
- `--device auto|mps|cuda|cpu`.
- `--sweep`: optimize degrees 2-10, `--budget` each.

The aperture is a diameter; the wall radius bound is half of it. `MIN_RADIUS = 7.5` mm is a 15 mm minimum opening diameter; it clears the outer package corners (~7 mm radius). The 1206 pads are DNP.

## Model

- **Revolved wall (default)**: one Bernstein profile `r(z)` of degree 6 on $0 \le z \le \text{depth}$, rotated about the axis. Both goals (on-axis throw and a circular $\pm 10$ mm spot) are rotationally symmetric even though the LED grid is only 4-fold symmetric, so this is the simpler production mode.
- **Freeform wall (`--freeform`)**: $R(z, \phi) = a_0(z) + a_4(z) \cos 4\phi + a_8(z) \cos 8\phi$, with three degree-6 Bernstein profiles at $\phi = 0^\circ$ (row), $22.5^\circ$, and $45^\circ$ (diagonal). The basis can represent a square-ish aperture, but the optimizer uses only small azimuthal terms. At the current 7.5 mm throat the freeform gain is within run-to-run noise for throw and about +0.3 points for spot, so revolution remains the default.
- **Starting shapes**:
  - **Round paraboloid**: focus at `(0, FOCUS_HEIGHT)`. Collimates a point source at the focus into a straight beam.
  - **Round ellipsoid**: foci at `(0, FOCUS_HEIGHT)` and `(0, SPOT_DISTANCE = 75 mm)`. Focuses light to a spot on the axis.
  - **Edge-ray (CEC) wall**: an ellipse with foci at a source edge and a target edge, through the wall base. Used as a spot seed.
- Each starting shape is cut where its radius reaches the aperture, so its depth follows from the aperture.
- In freeform mode the three profiles are capped individually at `max_aperture / 2`; `summary.json` reports the achieved `aperture_mm` after the $\cos 4\phi$/$\cos 8\phi$ blend. In revolution mode the same field reports the rim radius.
- Depth is an optimizer variable, bounded by `walls.depth_limit(max_radius)` (the f_min parabola, or the spot ellipse apex, whichever is deeper).
- Every candidate seed is fitted and scored on the optimization rays; the best-scoring seed is passed to L-BFGS-B.
- Each LED is an `R1.8 mm` silicone dome centered `0.35 mm` above the board (top at `2.15 mm`). Emission follows the datasheet p12 pattern (`datasheet/radiation_pattern.json`). Rays start on the dome as a uniform-luminance disc.
- Foil reflects `85%`. Light sent back toward the board is lost. Rays are dropped after 4 bounces.
- The optimizer sees a fixed ray set and a smoothed score. `summary.json` reports training scores; `validation.json` reports fresh rays (Sobol seeds 101 and 102).
- All ray sets come from fixed Sobol seeds (optimizer 1, validation 101/102, figures 2/3, comparisons 2 and 101), so rerunning a command with the same `--rays` reproduces the same rays, scores and figures. Saved summaries omit wall-clock timing for the same reason.

## Scores

- `throw_gain`: mean intensity within $\pm 1.5^\circ$ relative to bare LEDs, used as a stable proxy for the peak candela that sets flashlight throw. Flashlight throw scales with its square root: `ANSI FL1 throw = 2 * sqrt(peak candela)`. `soft_throw_gain` is the Gaussian-window version used for optimization and validation.
- `spot_fraction`: fraction of emitted light landing within $\pm 10$ mm at 75 mm distance. Bare LEDs give 1.7%.

Current results at 80 mm aperture, degree 6 (revolved wall, held-out rays):

| goal | validation score | other metrics | depth |
|---|---|---|---|
| throw | `soft_throw_gain` 25.80 | `throw_gain` 34.44, `flux_out` 0.834 | 98.14 mm |
| spot | `soft_spot_fraction` 36.36% | `spot_fraction` 36.75%, `flux_out` 0.914 | 37.65 mm |

`validation_score` uses Sobol seed 102; the other metrics use seed 101. Both runs start from an exact conic and improve on it (training seed scores: throw 25.28, spot 36.23%). The 80 mm input produces an 80.0 mm wall for throw and a 66.8 mm wall for spot; `summary.json` reports the achieved `aperture_mm`.

`--freeform` is within about 1 point of revolution: throw 25.97 soft / 35.36 hard / 0.837 flux at 98.08 mm deep; spot 36.67% / 37.20% / 0.914 at 37.55 mm deep (about +0.3 points for spot).

For a larger build, `--max-aperture 100` gives 36.36 soft throw, 48.52 hard throw and 0.875 flux at 102.9 mm deep. The 80 mm default is about 45% above the earlier 60 mm wall (17.88 soft) and stays under 100 mm deep; 100 mm adds another 40% but becomes a 100 mm can.

For reference, the same 3D model gives the LEDiL MIRELLA-G2-S (base ring on the board, 85% metallization) 6.02x hard throw gain, 7.5% spot fraction and 0.869 flux at 75 mm.

### Why not a square aperture?

A 60 mm circle has area 2827 mm$^2$. A 60 mm square has 3600 mm$^2$ (+27%), and the square inscribed in the circle has 1800 mm$^2$ (-36%). A square cannot be a parabola at every azimuth with one depth and a planar rim: its diagonal radius is $\sqrt{2}$ times its row radius, so the diagonal slope differs and corner-collected rays leave off-axis.

A one-off square-constrained run (degree 6, 200k rays, with the older 12.5 mm throat bound) seeded the optimized round row profile scaled to a 60 mm square boundary (row radius 30 mm, diagonal 42.4 mm), then optimized depth and all three profiles with those per-azimuth bounds. It converged to 27.53 mm deep, row 30.0 mm and diagonal 40.8 mm, and scored 5.96 soft throw, 6.7-6.9 hard throw and 0.936 flux on held-out rays. The 60 mm round wall scores 17.86 / 23.60 / 0.858 even though the square has 27% more area.

## Meshes

`uv run --script mesh.py both` writes `output/throw/wall.stl` and `output/spot/wall.stl` from the current summaries. Pass `throw` or `spot` for one goal; `--thickness` (default 1.5 mm), `--rows` and `--segments` control the solid.

- The inner face is the simulated reflector surface, sampled from `R(z, phi)`, so the cavity keeps the optimized dimensions. The back is that surface offset outward along its normal by `--thickness`, with annular caps at the lip and rim.
- Units are mm and z = 0 is the board top. The normal offset puts the back slightly below z = 0 near the lip (about 0.9 mm below at 1.5 mm thickness for throw), so trim it if the part must sit flat on the board. The mesh has no mounting flange; add one in CAD if the part is printed or machined.
- `uv run --script test_mesh.py` checks that a test shell is watertight, outward-oriented and has the expected offset volume.

## Commercial reflectors

The 80 mm custom wall is not the only option. These are round, narrow-beam COB reflectors with a 60-110 mm opening and a bottom aperture of at least 15 mm, so they clear the LED packages. Dimensions are from the drawings; beam angles are the manufacturers' FWHM figures.

| maker | part | OD x height (mm) | bottom opening (mm) | FWHM | material | source |
|---|---|---|---|---|---|---|
| Optosource | BR07515-C1C | 75 x 65.38 | 19.3 | 20 deg (datasheet +/-10; 16 deg nominal) | metallized PC, clear cover | Lumotrix, ~EUR 7 (2015 list) |
| Optosource | QR07515-C1C | 75 x 63.6 | 19 | 16 deg | metallized PC, clear cover | Lumotrix |
| Optosource | BR06215-C1C | 62 x 44.53 | 19.2 | 24 deg (datasheet +/-12; 15 deg nominal) | metallized PC, clear cover | Lumotrix |
| Optosource | QR06215-C1C | 62 x 42.6 | 18.1 | 16 deg | metallized PC, clear cover | Lumotrix |
| Optosource | OP07520-C1C | 75 x 63.6 | 30 | 20 deg | metallized PC, clear cover + lens | Lumotrix |
| Optosource | HG08515-C1C | 85 x 44.9 | 32 | 16 deg (datasheet +/-8) | metallized PC, clear cover + lens | Lumotrix |
| Optosource | BR08520-C1C | 85 x 44.3 | 22 | 20 deg | metallized PC, clear cover + lens | Lumotrix |
| Khatod | KCLP1858CRVR | 72 x 53.65 | 18.64 | 12 deg | metallized PC | Khatod |
| Khatod | KCLP1858MEVR | 72 x 58.15 | 18.64 | 30 deg | metallized PC | Khatod |
| Khatod | KCLP1859CRVR | 109.8 x 63.6 | 49.37 | 12 deg | metallized PC | Khatod |
| LEDiL | F13700_BARBARA-S-PF | 70 x 41.7 | for LES <= 19 | 15 deg (12-22 deg) | metallized PC | DigiKey 711-2470-ND, $5.70 at 18, 6 weeks |
| LEDiL | C16903_ALISE-70-S | 70 x 42 | for LES <= 19 | 15 deg nominal (18 deg measured) | anodized aluminium | RS 201-7685 |
| LEDiL | C11552_BARBARA-S | 70 x 44.7 | for LES <= 19 | 18 deg (14-19 deg) | metallized PC | Octopart, 7 distributors |

Wider 70-82 mm parts exist (BARBARA-G2-WW, LENINA-XW, ANGELINA-XW, ADELIA-70/75), but their 40-87 deg beams are not useful for throw.

The drawings are not committed. Download and hash-check them into the gitignored `datasheets/` folder, then regenerate the table:

```bash
uv run --script fetch_datasheets.py
uv run --script optimize.py throw --max-aperture 80
uv run --script compare_reflectors.py --check
```

`compare_reflectors.py` re-traces the three checked-in profiles at 400k rays and fails if a result drifts more than 2% from the table below. See `profiles/README.md` for the digitization method and its limits.

`reflector.py` can trace any revolved profile in a CSV:

```bash
uv run --script reflector.py profiles/br075.csv --name BR07515 --rays 400000
```

Profiles for the three Optosource cones are in `profiles/`. The traces use 85% reflectance, no cover Fresnel loss, and assume the section shown in the drawing is the optical surface. The Khatod and LEDiL parts are faceted or have a compound profile that the published 2D drawing does not fully define, so only the Optosource cones are simulated here.

Held-out results (400k rays, base at PCB level):

| reflector | soft throw | hard +/-1.5 deg | flux out |
|---|---|---|---|
| custom 80 mm revolved wall | 25.97 | 34.39 | 0.834 |
| Optosource BR07515-C1C | 18.39 | 20.45 | 0.878 |
| Optosource BR06215-C1C | 6.00 | 6.02 | 0.893 |
| Optosource HG08515-C1C | 6.70 | 6.88 | 0.919 |

Of the simulated commercial parts, the 75 mm BR075 is still the closest, but at the production 80 mm it is clearly behind: 18.39 soft / 20.45 hard / 0.878 flux versus 25.97 / 34.39 / 0.834 for the custom wall. It is 75 mm across and 65 mm deep, versus 80 mm and 98 mm. It does have higher modeled flux before its clear cover is counted; the deeper custom wall loses more light over its longer path. Raising it 1 mm off the PCB for a holder drops it to 17.65 soft / 20.00 hard / 0.850 flux. The 62 mm and 85 mm cones are not competitive.

## MIRELLA comparison

`uv run --script compare_mirella.py [--base-height 0] [--rays 400000]` traces the MIRELLA-G2-S profile as a surface of revolution and compares it with bare LEDs, the optimized throw wall and the optimized spot wall. It reads the current `output/<goal>/summary.json`, so run the optimizers first. It sweeps base height and metallization reflectance, and writes `output/mirella/summary.json`, `profile.csv`, `rays.png`, `distribution.png`, `distribution_spot.png`, `distribution3d.png` and `distribution3d_spot.png`.

`uv run --script mirella.py [drawing.pdf]` re-checks the extracted profile against the mechanical drawing and writes `output/mirella/profile_check.png`; without a PDF path it reads `/tmp/mirella/mech2.pdf`.

## Performance

Measured on an M-series Mac with 200k rays:

```
MPS: 26 ms per evaluation
CPU: 0.61 s per evaluation
```

The tracer is vectorized in PyTorch. For the optimized `FreeformWall`, the MPS hit search runs in a fused Metal kernel, with the torch implementation as the reference and fallback.
