# reflector-sim

3D Monte Carlo raytracer and optimizer for reflectors over the flsh 3x3 LED board (9 OSRAM GW PUSTA1.PM, 3.6 mm dome each, 5 mm pitch on a 40 mm diameter board): optimized custom walls, plus commercial reflectors traced from manufacturer drawings.

## The comparison

Held-out far-field intensity at 400k rays, all reflectors traced with the same model. Each map has its own color scale, clipped at its 99.9th percentile. Bar labels show soft / hard throw.

![Far-field comparison](output/comparison/distribution3d.png)

| reflector | soft throw | hard ±1.5° | flux out |
|---|---|---|---|
| custom 40 mm wall | 9.03 | 11.29 | 0.895 |
| custom 60 mm wall | 17.86 | 23.60 | 0.857 |
| custom 70 mm wall | 21.78 | 29.71 | 0.846 |
| custom 80 mm wall | 25.97 | 34.39 | 0.834 |
| Optosource BR07515-C1C (75 mm) | 19.00 | 21.14 | 0.902 |
| Optosource BR06215-C1C (62 mm) | 6.18 | 6.19 | 0.914 |
| Optosource HG08515-C1C (85 mm) | 6.90 | 7.09 | 0.935 |
| LEDiL MIRELLA-G2-S | 5.85 | 6.15 | 0.885 |
| LEDiL ALISE-70-S | 17.02 | 21.67 | 0.858 |
| LEDiL ADELIA-70-S | 3.80 | 3.91 | 0.641 |
| LEDiL ADELIA-110-S | 1.99 | 2.15 | 0.509 |
| LEDiL ALISE-110-S | 4.90 | 5.09 | 0.561 |
| LEDiL LENA-S | 3.55 | 3.66 | 0.890 |
| LEDiL BARBARA-S | 6.28 | 6.31 | 0.922 |
| LEDiL BARBARA-S-PF | 6.85 | 7.03 | 0.924 |
| Khatod KCLP1858CR | 9.00 | 9.82 | 0.690 |
| Khatod KCLP1859CR, two walls | 19.89 | 20.82 | 0.745 |

`soft_throw_gain` is mean intensity within ±1.5° relative to bare on-axis intensity (a Gaussian-windowed version is the optimization metric); `hard` is the strict ±1.5° cone. ANSI FL1 throw scales with the square root of peak candela. `flux out` is the fraction of emitted light leaving the reflector.

## Takeaways

- Aperture is the biggest lever. 40 → 60 → 80 mm gives 9 → 18 → 26 soft throw, roughly linear in diameter. Beam quality follows.
- Commercial parts land between the 60 and 70 mm custom walls. The best off-the-shelf part (BR07515, 75 mm across and 65 mm deep) edges past the 60 mm custom wall on soft throw (19.0 against 17.9) but not on hard throw (21.1 against 23.6). The narrow-beam BARBARA, MIRELLA, and 62/85 mm cones are not competitive for throw.
- The bigger LEDiL parts look better on paper than they trace. ADELIA-110/70, ALISE-110, and LENA are plain straight cones on the inside (their sections confirm it), and a straight cone is a poor collimator for a source at its base — only ALISE-70's drawn curve happens to sit on the ideal collimation slope. Their rated 8-30° beams rely on facet and prism detail a smooth revolved wall cannot reproduce, so treat those rows as lower bounds, like the BARBARA caveat below.
- So a custom wall is only worth it at 80 mm — and 80 mm × ~100 mm deep is a big, bulky can. If that is too bulky for the build, the Khatod [KCLP1859CR](https://www.digikey.com/en/products/detail/khatod-north-america-llc/KCLP1859CR/5805785) is about $7 on DigiKey: slightly more soft throw than BR075, at the cost of flux (0.745, its suspended secondary wall absorbs more light).
  - [ALISE-70-S](https://octopart.com/search?currency=USD&specs=0&full_query=C16903_ALISE-70-S+&q=C16903_ALISE-70-S&nq=C16903_ALISE-70-S&s=1&inference=1&query_type=MPN) is also a top contender comparable to kclp available for cindividual purchase. It's only $2.

## How it works

Needs [uv](https://docs.astral.sh/uv/). Run from this folder.

Reproduce the comparison figure and table from scratch (downloads the gitignored manufacturer drawings, optimizes the four custom walls, then traces everything at 400k rays):

```bash
uv run reflector fetch-datasheets
uv run reflector throw --aperture-sweep 40,60,70,80
uv run reflector parts
uv run reflector compare
```

Run the tests:

```bash
uv run reflector test
```

Everything else: `uv run reflector --help` lists every command (`spot`, `mesh`, `plots`, `trace`, `parts`, `khatod`, `khatod1858`, `ledil`, `ledil-image`, `mirella`, ...) with its flags.

The code lives in `reflector_sim/core/` (tracer, wall models, optimizer objective, figures), `reflector_sim/parts/` (commercial reflectors traced from manufacturer drawings), and `reflector_sim/optimize.py` / `compare_reflectors.py` / `mesh.py` (workflows).

- Model: each LED is an R1.8 mm silicone dome emitting the datasheet pattern (`datasheet/radiation_pattern.json`). Wall reflectance is 0.85 for aluminium (foil, anodized or gloss) and 0.88 for metallized polymer (metallized PC, Khatod's coated APEC), from the manufacturers' coating notes; light sent back toward the board is lost; rays drop after 4 bounces. The tracer is vectorized PyTorch (26 ms per 200k-ray evaluation on MPS), with a fused Metal kernel hit search for the freeform wall.
- Optimization: the wall is a degree-6 Bernstein profile `r(z)` revolved about the axis (optionally three profiles blended with cos 4φ/cos 8φ for `--freeform`), optimized with L-BFGS-B from exact conic seeds (paraboloid for throw, ellipsoid/edge-ray for spot). Depth is an optimizer variable; `--max-aperture` is the only size constraint the user sets. Fixed Sobol seeds make every run reproducible; validation uses fresh rays.
  - It was found that freeform produced basically radial profiles anyways, so it's not really that useful.
- Commercial parts: `khatod.py` / `khatod1858.py` (vector sections), `ledil.py` / `ledil_image.py` (vector and rasterized LEDiL drawings), `mirella.py` and `reflector.py` extract wall profiles from manufacturer drawings and trace them with the same model. Digitization method and its limits are in `profiles/README.md` and `docs/commercial-notes.md`. The drawings themselves are gitignored; `fetch_datasheets.py` downloads and hash-checks them.
- Results: each run writes `output/<goal>/summary.json`, `validation.json`, and figures; `mesh.py` turns a summary into a printable STL. Current best at 80 mm: throw 25.80 soft / 34.44 hard / 0.834 flux at 98 mm deep; spot 36.4% within ±10 mm at 75 mm / 37.65 mm deep.

Modeling caveats for the commercial traces (two-wall KCLP assembly, front-view-only LEDiL walls, placement assumptions) are in [`docs/commercial-notes.md`](docs/commercial-notes.md).
