# Commercial-reflector modeling notes

Details and caveats behind the traced commercial rows in the README table. Wall reflectance follows the manufacturer's coating note (`MATERIAL_REFLECTANCE` in `core/optics.py`): 0.85 for aluminium (anodized or gloss) and 0.88 for metallized polymer (vacuum-metallized PC, Khatod's coated APEC). No cover Fresnel loss is modeled, and the section shown in the drawing is assumed to be the optical surface. The published efficiency of these parts (LEDiL 73-93%, mostly 85-92%) is consistent with that reflectance range. Profiles are digitized from the drawings (see `profiles/README.md`); the PDFs are gitignored, and `reflector fetch-datasheets` downloads and hash-checks them.

## KCLP1859CR: two walls

This is the 61.85 mm CR assembly, not the 63.6 mm CRVR. `parts/khatod.py` extracts the primary and suspended secondary from section B-B of the CR drawing. It revolves the unobstructed left-side curves, including the primary's shoulder and neck. The secondary starts 16 mm above the mounting base, so rays can pass underneath it to the primary; it is not an entrance aperture.

`parts/assembly.py` chooses the nearest intersection across all finite surfaces at every bounce, including reflections back toward the PCB. The primary and secondary optical faces reflect 88% (coated APEC); the secondary has finite thickness with absorbing back and end edges. Reflecting its backside instead leaves throw unchanged but raises modeled flux to 0.818. Support ribs and the optional cover are omitted, so this is an axisymmetric approximation, not a full CAD trace.

```bash
uv run reflector khatod
```

Outputs are in `output/kclp1859cr/`: `summary.json`, three surface CSVs, `distribution3d.png`, and a drawing overlay. The script checks the PDF hash and extracted curve/line coordinates before tracing. Default curves use 256 segments; doubling that changed soft throw by less than 0.01% and hard throw by 0.15% at 400k rays.

## LEDiL ALISE-70-S and BARBARA: front-view walls

The ALISE and BARBARA mechanical drawings publish no optical section, but each draws the reflector wall as a single line in a 1:1 front view between dimensioned apertures. `parts/ledil.py` checks the PDF hash, extracts that wall as a revolved profile, and overlays it on the drawing. ALISE's anodized aluminium wall is a 20-segment spline; the two metallized PC BARBARA walls are straight runs with a small base fillet. A constant-thickness shell shares the surface normals of its outer wall, so the drawn line fixes the reflected directions and the unknown wall thickness only shifts where rays land.

Placement comes from the drawings: the ALISE lower edge sits 2.6 mm above the emitter plane, the BARBARA-S lower edge is taken at PCB level because no PCB datum is dimensioned, and the BARBARA-S-PF body sits 0.66 mm above its feet plane. Table values use those defaults.

Two approximations bound the results. Treating the drawn line as the wall's outer edge and adding 1 mm of wall thickness gives 16.11 / 5.77 / 6.44 soft throw for ALISE / BARBARA-S / BARBARA-S-PF; adding 2 mm gives 13.96 / 5.07 / 6.04. Lifting the reflector 1 mm off the drawing datum gives 15.94 / 6.00 / 6.71. Modeled FWHM is 11.7 / 23.3 / 25.1 deg against the manufacturers' 15 (18 measured) / 18 / 15 deg, so the beam widths agree in magnitude but not closely: the model emits from nine domes rather than one COB, and a smooth revolved wall cannot reproduce molded facets. Treat the BARBARA numbers as a smooth-wall baseline rather than the measured performance.

```bash
uv run reflector ledil            # all parts
uv run reflector ledil alise70    # one part
```

Outputs are in `output/alise70/`, `output/barbara_s/` and `output/barbara_pf/`: `summary.json` with the two sweeps, `profile.csv`, `distribution3d.png`, and `profile_check.png`.

## KCLP1858CR: two walls from a vector section

`parts/khatod1858.py` reads the section A-A on page 5 of the KCLP1858CR test report (vector PDF). It revolves the unobstructed left-side wall curves: a primary band from a Ø72 rim down to a Ø26.5 bottom edge, and a suspended secondary cone (Ø21.98 top, Ø16.93 bottom) with an absorbing back. The base plate is opaque outside the Ø16.93 hole aligned with the secondary, so only rays launched inside r 8.47 mm count; the emitter sits at the base-bottom plane. Support ribs and the optional cover are omitted.

```bash
uv run reflector khatod1858
```

Outputs are in `output/kclp1858cr/`: `summary.json`, four surface CSVs, `distribution3d.png`, and a drawing overlay. The script checks the PDF hash and three straight drawing edges before tracing.

## LEDiL ADELIA-110/70, ALISE-110, LENA: rasterized drawing views

The newer LEDiL datasheets (ADELIA-110/70, ALISE-110, LENA) embed the mechanical drawing as one high-resolution raster image instead of vector paths, so `parts/ledil_image.py` digitizes them from pixels: it crops the committed view, calibrates px/mm from the dimensioned outer diameter, cross-checks the dimensioned height, scans the cavity boundary below the lip line, and rejects jumps off the wall curve. Row constants are committed per part and tied to the PDF hash. ADELIA-70's section shows a Ø69.7 top flange over a Ø62.13 aperture; LENA's Ø111 rim overhangs the cone, which springs from the Ø94.43 aperture inside it; ALISE-110's optimal LES plane is 2.6 mm below the wall bottom (per its 5:3 detail). No optical datum is dimensioned for the ADELIA twist-lock mounts or the LENA screw base, so their wall bottoms are taken at PCB level.

```bash
uv run reflector ledil-image         # all parts
uv run reflector ledil-image lena    # one part
```

Outputs are in `output/<part>/`: `summary.json`, `profile.csv`, `distribution3d.png`, and `profile_check.png` (extraction overlay on the drawing view).

## MIRELLA-G2-S

`uv run reflector mirella [drawing.pdf]` re-checks the extracted profile against the mechanical drawing and writes `output/mirella/summary.json`, `profile.csv`, `profile_check.png` and a MIRELLA-only `distribution3d.png`; without a PDF path it reads `datasheets/mirella_mechanical.pdf`. The comparison against the optimized walls lives in `compare_reflectors.py` (`uv run reflector compare`), which traces MIRELLA with the other commercial parts.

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
| Khatod | KCLP1858CR | 72 x 49.5 | 16.93 base hole | 12-24 deg | APEC + reflector coating | [Khatod test report](https://www.khatod.com/downloads/documents/kclp1858cr_technical_datail.pdf) |
| LEDiL | C16423_ADELIA-70-S | 69.7 x 42.8 | 27.71 | 8-24 deg variants | anodized aluminium | [LEDiL datasheet](https://www.ledil.com/data/prod/Adelia/16423/16423-ds.pdf) |
| LEDiL | C18319_ADELIA-110-S | 109.8 x 57.9 | 36.4 | 8-24 deg variants | anodized aluminium | [LEDiL datasheet](https://www.ledil.com/data/prod/Adelia/18319/18319-ds.pdf) |
| LEDiL | C16899_ALISE-110-S | 110 x 64 | 28 | 15-33 deg variants | anodized aluminium | [LEDiL datasheet](https://www.ledil.com/data/prod/Alise/16899/16899-ds.pdf) |
| LEDiL | C11979_LENA-S | 111 x 80 | 35.63 | 5-30 deg variants | metallized PC | [LEDiL datasheet](https://www.ledil.com/data/prod/Lena/11979/11979-ds.pdf) |
| LEDiL | F13700_BARBARA-S-PF | 70 x 41.7 | for LES <= 19 | 15 deg (12-22 deg) | metallized PC | DigiKey 711-2470-ND, $5.70 at 18, 6 weeks |
| LEDiL | C16903_ALISE-70-S | 70 x 42 | for LES <= 19 | 15 deg nominal (18 deg measured) | anodized aluminium | RS 201-7685 |
| LEDiL | C11552_BARBARA-S | 70 x 44.7 | for LES <= 19 | 18 deg (14-19 deg) | metallized PC | Octopart, 7 distributors |
| LEDiL | F15558_MIRELLA-G2-S | 49.9 x 22.58 | 17.6 | ~15 deg | metallized PC | [LEDiL family sheet](https://www.ledil.com/data/prod/Mirella/Mirella-G2-sfds.pdf), [mechanical drawing](https://www.ledil.com/data/prod/Mirella/15558/F15558_MIRELLA-G2-S_001_MechanicalDrawing_002.pdf) |

Wider 70-82 mm parts exist (BARBARA-G2-WW, LENINA-XW, ANGELINA-XW) whose 40-87 deg beams are not useful for throw; the ADELIA-70/75 S-variants are covered above.

Regenerate the table check after a model change:

```bash
uv run reflector throw --aperture-sweep 40,60,70,80
uv run reflector parts
uv run reflector compare
```
