"""Re-run the commercial-reflector table from the checked-in profiles.

Run the throw optimizer first so output/throw/summary.json exists. Use --check to
assert the three commercial rows against the values quoted in README.md.
"""
import argparse
import json
import sys
from pathlib import Path

import torch

import optics
import walls
from reflector import ProfileWall, load_profile, trace

EXPECTED = {
    "br075": (18.39, 20.45, 0.878),
    "br062": (6.00, 6.02, 0.893),
    "hg085": (6.70, 6.88, 0.919),
}
NAMES = {"br075": "Optosource BR07515-C1C", "br062": "Optosource BR06215-C1C",
         "hg085": "Optosource HG08515-C1C"}


def measure(wall, rays, seed, device, trace_fn=optics.trace):
    state, weight, _ = trace_fn(wall, optics.sample_rays(rays, seed, device))
    metrics = optics.metrics(state, weight)
    return metrics["soft_throw_gain"], metrics["throw_gain"], metrics["flux_out"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rays", type=int, default=400_000)
    parser.add_argument("--seed", type=int, default=101)
    parser.add_argument("--base-height", type=float, default=0.0)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--check", action="store_true", help="compare against README values")
    args = parser.parse_args()

    device = optics.pick_device(args.device)
    root = Path(__file__).parent
    summary_path = root / "output" / "throw" / "summary.json"
    if not summary_path.exists():
        print("run `uv run --script optimize.py throw --max-aperture 80` first", file=sys.stderr)
        return 1
    summary = json.loads(summary_path.read_text())
    params = [summary["depth_mm"], *summary["row_coefficients"]]
    if summary.get("mode") == "freeform":
        params += summary["middle_coefficients"] + summary["diagonal_coefficients"]
    wall = walls.wall_from_parameters(torch.tensor(params, dtype=torch.float32, device=device),
                                      summary["degree"], device, summary.get("mode") == "freeform")
    custom = f"custom {summary['aperture_mm']:g} mm revolved wall"
    rows = [(custom, *measure(wall, args.rays, args.seed, device))]

    for key in EXPECTED:
        z, r = load_profile(root / "profiles" / f"{key}.csv")
        profile = ProfileWall(z + args.base_height, r, name=key, device=device)
        rows.append((NAMES[key], *measure(profile, args.rays, args.seed, device, trace)))

    print(f"{'reflector':30s} {'soft':>7s} {'hard':>7s} {'flux':>6s}")
    for name, soft, hard, flux in rows:
        print(f"{name:30s} {soft:7.2f} {hard:7.2f} {flux:6.3f}")

    if not args.check:
        return 0
    if args.base_height != 0.0:
        print("--check is defined for base height 0", file=sys.stderr)
        return 1
    failed = False
    for name, soft, hard, flux in rows[1:]:
        key = next(key for key, label in NAMES.items() if label == name)
        for label, got, want in zip(("soft", "hard", "flux"), (soft, hard, flux), EXPECTED[key]):
            if abs(got - want) > 0.02 * abs(want):
                print(f"{name}: {label} {got:.4f} != {want:.4f}", file=sys.stderr)
                failed = True
    print("checks passed" if not failed else "checks failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
