"""Re-run the commercial-reflector table.

Run the throw optimizer first so output/throw/aperture_*/summary.json exists.
"""
import argparse
import json
import sys

import torch

from . import ROOT
from .core import farfield
from .parts import khatod
from .parts import khatod1858
from .parts import ledil
from .parts import ledil_image
from .parts import mirella
from .core import optics
from .core import walls
from .parts.reflector import ProfileWall, load_profile, trace

PART_KEYS = ("br075", "br062", "hg085", "mirella", "alise70", "adelia70", "adelia110",
             "alise110", "lena", "barbara_s", "barbara_pf", "kclp1858cr", "kclp1859cr")
# profiles/*.csv cones; the part modules carry their own material
CONE_MATERIALS = {"br075": "metallized polymer", "br062": "metallized polymer",
                  "hg085": "metallized polymer"}
NAMES = {"br075": "Optosource BR07515-C1C", "br062": "Optosource BR06215-C1C",
         "hg085": "Optosource HG08515-C1C", "mirella": "LEDiL MIRELLA-G2-S",
         "alise70": "LEDiL ALISE-70-S", "adelia70": "LEDiL ADELIA-70-S",
         "adelia110": "LEDiL ADELIA-110-S", "alise110": "LEDiL ALISE-110-S",
         "lena": "LEDiL LENA-S",
         "barbara_s": "LEDiL BARBARA-S", "barbara_pf": "LEDiL BARBARA-S-PF",
         "kclp1858cr": "Khatod KCLP1858CR", "kclp1859cr": "Khatod KCLP1859CR"}
SHORT = {"Optosource BR07515-C1C": "BR07515", "Optosource BR06215-C1C": "BR06215",
         "Optosource HG08515-C1C": "HG08515", "LEDiL MIRELLA-G2-S": "MIRELLA-G2-S",
         "LEDiL ALISE-70-S": "ALISE-70-S", "LEDiL ADELIA-70-S": "ADELIA-70-S",
         "LEDiL ADELIA-110-S": "ADELIA-110-S", "LEDiL ALISE-110-S": "ALISE-110-S",
         "LEDiL LENA-S": "LENA-S",
         "LEDiL BARBARA-S": "BARBARA-S", "LEDiL BARBARA-S-PF": "BARBARA-S-PF",
         "Khatod KCLP1858CR": "KCLP1858CR", "Khatod KCLP1859CR": "KCLP1859CR"}


def custom_wall(summary, device):
    params = [summary["depth_mm"], *summary["row_coefficients"]]
    if summary.get("mode") == "freeform":
        params += summary["middle_coefficients"] + summary["diagonal_coefficients"]
    return walls.wall_from_parameters(torch.tensor(params, dtype=torch.float32, device=device),
                                      summary["degree"], device, summary.get("mode") == "freeform")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rays", type=int, default=400_000)
    parser.add_argument("--seed", type=int, default=101)
    parser.add_argument("--base-height", type=float, default=0.0,
                        help="lip height above the board for the CSV cones and MIRELLA; "
                             "the LEDiL front-view parts keep their drawing placement")
    parser.add_argument("--device", default="auto")
    args = parser.parse_args()

    device = optics.pick_device(args.device)
    root = ROOT
    runs = sorted((root / "output" / "throw").glob("aperture_*"),
                  key=lambda path: float(path.name.split("_")[1]))
    if not runs:
        print("run `uv run reflector throw --aperture-sweep 40,60,80` first",
              file=sys.stderr)
        return 1
    rays = optics.sample_rays(args.rays, args.seed, device)
    rows, states = [], {"bare LEDs": (rays, torch.ones_like(rays[0]))}

    def add(name: str, profile, trace_fn=optics.trace, reflectance=None):
        extra = {} if reflectance is None else {"reflectance": reflectance}
        state, weight, _ = trace_fn(profile, rays, **extra)
        result = optics.metrics(state, weight)
        rows.append((name, result["soft_throw_gain"], result["throw_gain"], result["flux_out"]))
        states[SHORT.get(name, name)] = (state, weight)

    for run in runs:
        summary = json.loads((run / "summary.json").read_text())
        add(f"custom {summary['max_aperture_mm']:g} mm wall", custom_wall(summary, device))
    for key in PART_KEYS:
        if key == "mirella":
            profile = mirella.MirellaWall(args.base_height, device)
            trace_fn, reflectance = mirella.trace, mirella.REFLECTANCE
        elif key in ledil.PARTS:
            profile = ledil.wall(key, device=device)
            trace_fn = ledil.trace
            reflectance = optics.material_reflectance(ledil.PARTS[key]["material"])
        elif key in ledil_image.PARTS:
            profile = ledil_image.wall(key, device=device)
            trace_fn = ledil_image.trace
            reflectance = optics.material_reflectance(ledil_image.PARTS[key]["material"])
        elif key == "kclp1858cr":
            profile = khatod1858.Khatod1858Wall(args.base_height, device)
            trace_fn, reflectance = khatod1858.trace, khatod1858.REFLECTANCE
        elif key == "kclp1859cr":
            profile = khatod.KhatodWall(args.base_height, device)
            trace_fn, reflectance = khatod.trace, khatod.REFLECTANCE
        else:
            z, r = load_profile(root / "profiles" / f"{key}.csv")
            profile = ProfileWall(z + args.base_height, r, name=key, device=device)
            trace_fn = trace
            reflectance = optics.material_reflectance(CONE_MATERIALS[key])
        add(NAMES[key], profile, trace_fn, reflectance)

    folder = root / "output" / "comparison"
    folder.mkdir(parents=True, exist_ok=True)
    farfield.plot(states, folder / "distribution3d.png",
                  f"flsh emitters behind each reflector, {args.rays // 1000}k rays")

    print(f"{'reflector':30s} {'soft':>7s} {'hard':>7s} {'flux':>6s}")
    for name, soft, hard, flux in rows:
        print(f"{name:30s} {soft:7.2f} {hard:7.2f} {flux:6.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
