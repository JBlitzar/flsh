# Commercial-reflector modeling notes

Details and caveats behind the traced commercial rows in the README table. All traces use 85% reflectance, no cover Fresnel loss, and assume the section shown in the drawing is the optical surface. Profiles are digitized from the drawings (see `profiles/README.md`); the PDFs are gitignored, and `reflector fetch-datasheets` downloads and hash-checks them.

## KCLP1859CR: two walls

This is the 61.85 mm CR assembly, not the 63.6 mm CRVR. `parts/khatod.py` extracts the primary and suspended secondary from section B-B of the CR drawing. It revolves the unobstructed left-side curves, including the primary's shoulder and neck. The secondary starts 16 mm above the mounting base, so rays can pass underneath it to the primary; it is not an entrance aperture.

`parts/assembly.py` chooses the nearest intersection across all finite surfaces at every bounce, including reflections back toward the PCB. The primary and secondary optical faces reflect 85%; the secondary has finite thickness with absorbing back and end edges. Reflecting its backside instead leaves throw unchanged but raises modeled flux to 0.784. Support ribs and the optional cover are omitted, so this is an axisymmetric approximation, not a full CAD trace.

```bash
uv run reflector khatod
```

Outputs are in `output/kclp1859cr/`: `summary.json`, three surface CSVs, `distribution3d.png`, and a drawing overlay. The script checks the PDF hash and extracted curve/line coordinates before tracing. Default curves use 256 segments; doubling that changed soft throw by less than 0.01% and hard throw by 0.15% at 400k rays.

## LEDiL ALISE-70-S and BARBARA: front-view walls

The ALISE and BARBARA mechanical drawings publish no optical section, but each draws the reflector wall as a single line in a 1:1 front view between dimensioned apertures. `parts/ledil.py` checks the PDF hash, extracts that wall as a revolved profile, and overlays it on the drawing. ALISE's anodized aluminium wall is a 20-segment spline; the two metallized PC BARBARA walls are straight runs with a small base fillet. A constant-thickness shell shares the surface normals of its outer wall, so the drawn line fixes the reflected directions and the unknown wall thickness only shifts where rays land.

Placement comes from the drawings: the ALISE lower edge sits 2.6 mm above the emitter plane, the BARBARA-S lower edge is taken at PCB level because no PCB datum is dimensioned, and the BARBARA-S-PF body sits 0.66 mm above its feet plane. Table values use those defaults.

Two approximations bound the results. Treating the drawn line as the wall's outer edge and adding 1 mm of wall thickness gives 16.11 / 5.60 / 6.26 soft throw for ALISE / BARBARA-S / BARBARA-S-PF; adding 2 mm gives 13.96 / 4.93 / 5.87. Lifting the reflector 1 mm off the drawing datum gives 15.94 / 5.83 / 6.51. Modeled FWHM is 11.7 / 23.8 / 25.9 deg against the manufacturers' 15 (18 measured) / 18 / 15 deg, so the beam widths agree in magnitude but not closely: the model emits from nine domes rather than one COB, and a smooth revolved wall cannot reproduce molded facets. Treat the BARBARA numbers as a smooth-wall baseline rather than the measured performance.

```bash
uv run reflector ledil            # all parts
uv run reflector ledil alise70    # one part
```

Outputs are in `output/alise70/`, `output/barbara_s/` and `output/barbara_pf/`: `summary.json` with the two sweeps, `profile.csv`, `distribution3d.png`, and `profile_check.png`.

## MIRELLA-G2-S

`uv run reflector mirella [drawing.pdf]` re-checks the extracted profile against the mechanical drawing and writes `output/mirella/profile_check.png` plus a MIRELLA-only `distribution3d.png`; without a PDF path it reads `/tmp/mirella/mech2.pdf`. The comparison against the optimized walls lives in `compare_reflectors.py` (`uv run reflector compare`), which traces MIRELLA with the other commercial parts.

## Commercial parts table

Dimensions are from the drawings; beam angles are the manufacturers' FWHM figures.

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

Regenerate the table check after a model change:

```bash
uv run reflector throw --aperture-sweep 40,60,80
uv run reflector compare --check
```
