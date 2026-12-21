# reflector-sim

3D Monte Carlo raytracer and polynomial optimizer for a foil-lined reflector over the flsh 3x3 LED board (9 OSRAM GW PUSTA1.PM, 3.6 mm dome each, 5 mm pitch on a 40 mm diameter board).

## Getting started

Needs [uv](https://docs.astral.sh/uv/). Run from this folder:

```bash
uv run --script test_optics.py
uv run --script optimize.py throw --max-aperture 80
uv run --script optimize.py spot --max-aperture 80
uv run --script optimize.py throw --max-aperture 80 --freeform
uv run --script optimize.py throw --aperture-sweep 40,60,80
uv run --script mesh.py both
uv run --script compare_mirella.py
uv run --script compare_reflectors.py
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
- `--aperture-sweep 40,60,80`: separate runs at each opening, written to `output/<goal>/aperture_<mm>/`. `compare_reflectors.py` reads those folders for its custom rows.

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

- `throw_gain`: mean intensity within $\pm 1.5^\circ$ relative to bare on-axis intensity, used as a stable proxy for the peak candela that sets flashlight throw. Flashlight throw scales with its square root: `ANSI FL1 throw = 2 * sqrt(peak candela)`. `soft_throw_gain` uses a Gaussian window with $\sigma = 1.5^\circ$ (in $\sin\theta$), normalized by its solid angle. It is the optimization and comparison metric, not a literal peak or a hard cutoff.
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

The 80 mm custom wall is not the only option. These are round, narrow-beam COB reflectors. The larger alternatives have a 60-110 mm outer diameter and a bottom aperture of at least 15 mm, so they clear the LED packages; MIRELLA-G2-S is included as the smaller modeled reference. Dimensions are from the drawings; beam angles are the manufacturers' FWHM figures.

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
| Khatod | KCLP1859CR | 109.8 x 61.85 | 26.5 primary neck; 51.0 secondary inlet | 12 deg | coated APEC | [Khatod](https://www.khatod.com/en/product/kclp1859cr/) |
| LEDiL | F13700_BARBARA-S-PF | 70 x 41.7 | for LES <= 19 | 15 deg (12-22 deg) | metallized PC | DigiKey 711-2470-ND, $5.70 at 18, 6 weeks |
| LEDiL | C16903_ALISE-70-S | 70 x 42 | for LES <= 19 | 15 deg nominal (18 deg measured) | anodized aluminium | RS 201-7685 |
| LEDiL | C11552_BARBARA-S | 70 x 44.7 | for LES <= 19 | 18 deg (14-19 deg) | metallized PC | Octopart, 7 distributors |
| LEDiL | F15558_MIRELLA-G2-S | 49.9 x 22.58 | 17.6 | ~15 deg | metallized PC | [LEDiL family sheet](https://www.ledil.com/data/prod/Mirella/Mirella-G2-sfds.pdf), [mechanical drawing](https://www.ledil.com/data/prod/Mirella/15558/F15558_MIRELLA-G2-S_001_MechanicalDrawing_002.pdf) |

Wider 70-82 mm parts exist (BARBARA-G2-WW, LENINA-XW, ANGELINA-XW, ADELIA-70/75), but their 40-87 deg beams are not useful for throw.

The drawings are not committed. Download and hash-check them into the gitignored `datasheets/` folder, then regenerate the table:

```bash
uv run --script fetch_datasheets.py
uv run --script optimize.py throw --aperture-sweep 40,60,80
uv run --script compare_reflectors.py --check
```

`compare_reflectors.py` re-traces the modeled commercial reflectors at 400k rays, and fails if a result drifts more than 2% from the table below. See `profiles/README.md` for the digitization method and its limits.

It also reads the custom aperture runs and writes `output/comparison/distribution3d.png`. `farfield.py` renders one angular map per design, a two-column azimuthally averaged profile, and a two-column bar chart ranked by soft throw. Bar labels show soft / hard throw. Scores use the traced rays directly, not histogram peaks, which depend on bin size and ray noise. Each map has its own color scale, clipped at its 99.9th percentile for visibility.

![Far-field comparison](output/comparison/distribution3d.png)

`reflector.py` can trace any revolved profile in a CSV:

```bash
uv run --script reflector.py profiles/br075.csv --name BR07515 --rays 400000
```

Profiles for the three Optosource cones are in `profiles/`. The traces use 85% reflectance, no cover Fresnel loss, and assume the section shown in the drawing is the optical surface. KCLP1859CR uses two separate walls taken from a section, and the LEDiL parts use the wall drawn in their 1:1 front view, as described below.

Each commercial script writes its own `output/<part>/distribution3d.png` using the same layout. For CSV profiles, `<part>` is the CSV filename without its extension.

Held-out results (400k rays, seed 101, at the drawing's default placement):

| reflector | soft throw | hard +/-1.5 deg | flux out |
|---|---|---|---|
| custom 40 mm wall | 9.03 | 11.29 | 0.895 |
| custom 60 mm wall | 17.86 | 23.60 | 0.857 |
| custom 80 mm wall | 25.97 | 34.39 | 0.834 |
| Optosource BR07515-C1C | 18.39 | 20.45 | 0.878 |
| Optosource BR06215-C1C | 6.00 | 6.02 | 0.893 |
| Optosource HG08515-C1C | 6.70 | 6.88 | 0.919 |
| LEDiL MIRELLA-G2-S | 5.68 | 5.97 | 0.869 |
| LEDiL ALISE-70-S | 17.02 | 21.67 | 0.858 |
| LEDiL BARBARA-S | 6.10 | 6.13 | 0.903 |
| LEDiL BARBARA-S-PF | 6.65 | 6.83 | 0.906 |
| Khatod KCLP1859CR, two walls | 19.25 | 20.15 | 0.718 |

Sizing the custom wall is the biggest single lever: 40 mm gives 9.03 soft / 11.29 hard / 0.895 flux, 60 mm gives 17.86 / 23.60 / 0.857 and 80 mm gives 25.97 / 34.39 / 0.834. The 75 mm BR075 matches the 60 mm custom wall on soft throw (18.39) while standing 75 mm across and 65 mm deep, so it buys commercial convenience rather than reach. Raising it 1 mm off the PCB for a holder drops it to 17.65 soft / 20.00 hard / 0.850 flux. The aluminium ALISE-70-S lands just behind BR075 on soft throw (17.02) with more hard throw (21.67) and less flux (0.858). The 109.8 mm KCLP1859CR gives slightly more soft throw than BR075 but similar hard throw and much lower flux. MIRELLA, both 70 mm BARBARA walls and the 62 mm and 85 mm cones are not competitive for throw.

### KCLP1859CR: two walls

This is the 61.85 mm CR assembly, not the 63.6 mm CRVR. `khatod.py` extracts the primary and suspended secondary from section B-B of the CR drawing. It revolves the unobstructed left-side curves, including the primary's shoulder and neck. The secondary starts 16 mm above the mounting base, so rays can pass underneath it to the primary; it is not an entrance aperture.

`assembly.py` chooses the nearest intersection across all finite surfaces at every bounce, including reflections back toward the PCB. The primary and secondary optical faces reflect 85%; the secondary has finite thickness with absorbing back and end edges. Reflecting its backside instead leaves throw unchanged but raises modeled flux to 0.784. Support ribs and the optional cover are omitted, so this is an axisymmetric approximation, not a full CAD trace.

```bash
uv run --script khatod.py
uv run --script test_assembly.py
```

Outputs are in `output/kclp1859cr/`: `summary.json`, three surface CSVs, `distribution3d.png`, and the drawing overlay below. The script checks the PDF hash and extracted curve/line coordinates before tracing. Default curves use 256 segments; doubling that changed soft throw by less than 0.01% and hard throw by 0.15% at 400k rays.

![KCLP1859CR profile check](output/kclp1859cr/profile_check.png)

### LEDiL ALISE-70-S and BARBARA: front-view walls

The ALISE and BARBARA mechanical drawings publish no optical section, but each draws the reflector wall as a single line in a 1:1 front view between dimensioned apertures. `ledil.py` checks the PDF hash, extracts that wall as a revolved profile, and overlays it on the drawing. ALISE's anodized aluminium wall is a 20-segment spline; the two metallized PC BARBARA walls are straight runs with a small base fillet. A constant-thickness shell shares the surface normals of its outer wall, so the drawn line fixes the reflected directions and the unknown wall thickness only shifts where rays land.

Placement comes from the drawings: the ALISE lower edge sits 2.6 mm above the emitter plane (LEDiL dimensions the optical center 2.6 mm below it), the BARBARA-S lower edge is taken at PCB level because no PCB datum is dimensioned, and the BARBARA-S-PF body sits 0.66 mm above its feet plane. Table values use those defaults.

Two approximations bound the results. Treating the drawn line as the wall's outer edge and adding 1 mm of wall thickness gives 16.11 / 5.60 / 6.26 soft throw for ALISE / BARBARA-S / BARBARA-S-PF; adding 2 mm gives 13.96 / 4.93 / 5.87. Lifting the reflector 1 mm off the drawing datum gives 15.94 / 5.83 / 6.51. Modeled FWHM is 11.7 / 23.8 / 25.9 deg against the manufacturers' 15 (18 measured) / 18 / 15 deg, so the beam widths agree in magnitude but not closely: the model emits from nine domes rather than one COB, and a smooth revolved wall cannot reproduce molded facets. Treat the BARBARA numbers as a smooth-wall baseline rather than the measured performance.

```bash
uv run --script ledil.py
uv run --script test_ledil.py
```

Outputs are in `output/alise70/`, `output/barbara_s/` and `output/barbara_pf/`: `summary.json` with the two sweeps, `profile.csv`, `distribution3d.png`, and `profile_check.png`.

![ALISE-70-S profile check](output/alise70/profile_check.png)

![BARBARA-S profile check](output/barbara_s/profile_check.png)

![BARBARA-S-PF profile check](output/barbara_pf/profile_check.png)

## MIRELLA comparison

`uv run --script compare_mirella.py [--base-height 0] [--rays 400000]` traces the MIRELLA-G2-S profile as a surface of revolution and compares it with bare LEDs, the optimized throw wall and the optimized spot wall. It reads the current `output/<goal>/summary.json`, so run the optimizers first. It sweeps base height and metallization reflectance, and writes `output/mirella/summary.json`, `profile.csv`, `rays.png`, `distribution.png` and `distribution_spot.png`. The all-reflector far-field figure lives in `output/comparison/`, not here.

`uv run --script mirella.py [drawing.pdf]` re-checks the extracted profile against the mechanical drawing and writes `output/mirella/profile_check.png` plus a MIRELLA-only `distribution3d.png`; without a PDF path it reads `/tmp/mirella/mech2.pdf`.

## Performance

Measured on an M-series Mac with 200k rays:

```
MPS: 26 ms per evaluation
CPU: 0.61 s per evaluation
```

The tracer is vectorized in PyTorch. For the optimized `FreeformWall`, the MPS hit search runs in a fused Metal kernel, with the torch implementation as the reference and fallback.
