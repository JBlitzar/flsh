# Reflector profiles

Revolved `r(z)` sections for commercial COB reflectors, used by `reflector.py` and `compare_reflectors.py`.

| file | reflector | source | method |
|---|---|---|---|
| `br075.csv` | Optosource BR07515-C1C | datasheet p4 | digitized 29 points along the outer section |
| `br062.csv` | Optosource BR06215-C1C | datasheet p4 | straight cone between the 62 mm rim and 19.2 mm opening |
| `hg085.csv` | Optosource HG08515-C1C | datasheet p4 | straight cone between the 85 mm rim and 32 mm opening |

The PDFs are not committed. Fetch them into the gitignored `datasheets/` folder:

```bash
uv run --script fetch_datasheets.py
```

The script verifies SHA-256 hashes, so an upstream drawing change is reported instead of silently changing the comparison.

Regenerate the commercial table and check it against `README.md`:

```bash
uv run --script optimize.py throw --aperture-sweep 40,60,80
uv run --script compare_reflectors.py --check
```

Limits:

- The Optosource sections are read from raster drawings. The BR075 profile has about 1 pixel (~0.23 mm) of reading error.
- `khatod.py` separately models KCLP1859CR's primary and suspended secondary from the unobstructed left side of section B-B. Its drawing overlay and surface CSVs are in `output/kclp1859cr/`. Support ribs and the optional cover are omitted; the secondary backside absorbs by default.
- Other unmodeled reflectors have optical surfaces that the 2D drawing does not define. They are not simulated from a guessed section.
- The model uses 85% reflectance and no clear-cover Fresnel loss. The real assemblies have a polycarbonate cover, so expect a few percent less flux.
- The base height matters. A holder that lifts the lip 1 mm drops BR075 from 18.39 to 17.65 soft throw.
