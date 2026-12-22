"""Re-run the commercial-reflector table.

Run the throw optimizer first so output/throw/summary.json exists. Use --check to
assert the commercial rows against the values quoted in README.md.
"""
import argparse
import json
import sys
from pathlib import Path

import torch

from .core import farfield
from .parts import khatod
from .parts import ledil
from .parts import mirella
from .core import optics
from .core import walls
from .parts.reflector import ProfileWall, load_profile, trace

EXPECTED = {
    "br075": (18.39, 20.45, 0.878),
    "br062": (6.00, 6.02, 0.893),
    "hg085": (6.70, 6.88, 0.919),
    "mirella": (5.68, 5.97, 0.869),
    "alise70": (17.02, 21.67, 0.858),
    "barbara_s": (6.10, 6.13, 0.903),
    "barbara_pf": (6.65, 6.83, 0.906),
    "kclp1859cr": (19.25, 20.15, 0.718),
}
NAMES = {"br075": "Optosource BR07515-C1C", "br062": "Optosource BR06215-C1C",
         "hg085": "Optosource HG08515-C1C", "mirella": "LEDiL MIRELLA-G2-S",
         "alise70": "LEDiL ALISE-70-S", "barbara_s": "LEDiL BARBARA-S",
         "barbara_pf": "LEDiL BARBARA-S-PF", "kclp1859cr": "Khatod KCLP1859CR"}
SHORT = {"Optosource BR07515-C1C": "BR07515", "Optosource BR06215-C1C": "BR06215",
         "Optosource HG08515-C1C": "HG08515", "LEDiL MIRELLA-G2-S": "MIRELLA-G2-S",
         "LEDiL ALISE-70-S": "ALISE-70-S", "LEDiL BARBARA-S": "BARBARA-S",
         "LEDiL BARBARA-S-PF": "BARBARA-S-PF", "Khatod KCLP1859CR": "KCLP1859CR"}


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
    parser.add_argument("--check", action="store_true", help="compare against README values")
    args = parser.parse_args()

    device = optics.pick_device(args.device)
    root = Path(__file__).resolve().parents[1]
    runs = sorted((root / "output" / "throw").glob("aperture_*"),
                  key=lambda path: float(path.name.split("_")[1]))
    if not runs:
        print("run `uv run reflector throw --aperture-sweep 40,60,80` first",
              file=sys.stderr)
        return 1
    rays = optics.sample_rays(args.rays, args.seed, device)
    rows, states = [], {"bare LEDs": (rays, torch.ones_like(rays[0]))}

    def add(name, profile, trace_fn=optics.trace):
        state, weight, _ = trace_fn(profile, rays)
        result = optics.metrics(state, weight)
        rows.append((name, result["soft_throw_gain"], result["throw_gain"], result["flux_out"]))
        states[SHORT.get(name, name)] = (state, weight)

    for run in runs:
        summary = json.loads((run / "summary.json").read_text())
        add(f"custom {summary['max_aperture_mm']:g} mm wall", custom_wall(summary, device))
    for key in EXPECTED:
        if key == "mirella":
            profile = mirella.MirellaWall(args.base_height, device)
            trace_fn = mirella.trace
        elif key in ledil.PARTS:
            profile = ledil.wall(key, device=device)
            trace_fn = ledil.trace
        elif key == "kclp1859cr":
            profile = khatod.KhatodWall(args.base_height, device)
            trace_fn = khatod.trace
        else:
            z, r = load_profile(root / "profiles" / f"{key}.csv")
            profile = ProfileWall(z + args.base_height, r, name=key, device=device)
            trace_fn = trace
        add(NAMES[key], profile, trace_fn)

    folder = root / "output" / "comparison"
    folder.mkdir(parents=True, exist_ok=True)
    farfield.plot(states, folder / "distribution3d.png",
                  f"flsh emitters behind each reflector, {args.rays // 1000}k rays")

    print(f"{'reflector':30s} {'soft':>7s} {'hard':>7s} {'flux':>6s}")
    for name, soft, hard, flux in rows:
        print(f"{name:30s} {soft:7.2f} {hard:7.2f} {flux:6.3f}")

    if not args.check:
        return 0
    if args.base_height != 0.0:
        print("--check is defined for base height 0", file=sys.stderr)
        return 1
    failed = False
    keys = {label: key for key, label in NAMES.items()}
    for name, soft, hard, flux in rows:
        if name not in keys:
            continue
        for label, got, want in zip(("soft", "hard", "flux"), (soft, hard, flux), EXPECTED[keys[name]]):
            if abs(got - want) > 0.02 * abs(want):
                print(f"{name}: {label} {got:.4f} != {want:.4f}", file=sys.stderr)
                failed = True
    print("checks passed" if not failed else "checks failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
