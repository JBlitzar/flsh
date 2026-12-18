# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "scipy", "torch", "matplotlib"]
# ///
"""Optimize mirrored degree-n Bernstein reflector walls for the row and diagonal slices (shared depth).

goal "throw": peak on-axis intensity (+-2 deg), "spot": light landing within +-10 mm at 75 mm.
The optimizer sees a fixed ray set and a smoothed score; results are re-scored on fresh rays.
usage: uv run --script optimize2d.py throw|spot [--degree 6] [--budget 120] [--max-depth 40] [--sweep]
"""
import argparse
import json
import time
from pathlib import Path

import numpy as np
from scipy.optimize import minimize

import optics2d as optics
import plots
from seeds import conic_candidates, fit_bernstein

SOFT_SCORE = {"throw": "soft_throw_gain", "spot": "soft_spot_fraction"}
SCORE = {"throw": "throw_gain", "spot": "spot_fraction"}


def slice_walls(parameters, degree, device):
    depth, row, diagonal = parameters[0], parameters[1:degree + 2], parameters[degree + 2:]
    return {"row": optics.BernsteinWall(depth, row, device), "diagonal": optics.BernsteinWall(depth, diagonal, device)}


def evaluate(walls, ray_sets, goal, keep_states=False):
    metrics, states = {}, {}
    for name, rays in ray_sets.items():
        state, weight, _ = optics.trace(walls[name], rays)
        metrics[name] = (optics.throw_metrics if goal == "throw" else optics.spot_metrics)(state, weight)
        states[name] = (state, weight)
    return (metrics, states) if keep_states else metrics


def joint(metrics, key):
    return float(np.mean([m[key] for m in metrics.values()]))


def optimize(goal, degree, budget, max_depth, ray_count, device):
    rays = {name: optics.sample_rays(x, ray_count, 1, device) for name, x in optics.SLICES.items()}
    conics = conic_candidates(goal, max_depth)
    conic = max(conics, key=lambda w: joint(evaluate({"row": w, "diagonal": w}, rays, goal), SOFT_SCORE[goal]))
    seed = np.concatenate([[conic.depth], np.tile(fit_bernstein(conic, degree), 2)])
    bounds = [(5.0, max_depth)] + [(optics.MIN_HALF_WIDTH, optics.MAX_HALF_WIDTH)] * (2 * degree + 2)
    objective = lambda p: -joint(evaluate(slice_walls(p, degree, device), rays, goal), SOFT_SCORE[goal])
    start = time.perf_counter()
    for _ in range(3):
        objective(seed)
    evaluation_seconds = (time.perf_counter() - start) / 3
    result = minimize(objective, seed, method="Powell", bounds=bounds,
                      options=dict(maxfev=max(20, int(budget / evaluation_seconds)), xtol=1e-3, ftol=1e-5))
    return conic, seed, result, time.perf_counter() - start


def validate(goal, walls_by_label, device, ray_count=400_000):
    rays = {name: optics.sample_rays(x, ray_count, 2, device) for name, x in optics.SLICES.items()}
    report, states = {"bare": {n: optics.bare_metrics(r) for n, r in rays.items()}}, {}
    states["bare"] = {n: (r, r[0] * 0 + 1) for n, r in rays.items()}
    for label, walls in walls_by_label.items():
        report[label], states[label] = evaluate(walls, rays, goal, keep_states=True)
    summary = {label: joint(metrics, SCORE[goal]) for label, metrics in report.items()}
    return report, summary, states, rays


def write_profiles(walls, depth, folder):
    z = np.linspace(0, depth, 81)
    for name, wall in walls.items():
        width = wall.half_width(optics.torch.tensor(z, dtype=optics.torch.float32, device=wall.coefficients[0].device))
        rows = "\n".join(f"{a:.3f},{b:.3f}" for a, b in zip(z, width.cpu().numpy()))
        (folder / f"profile_{name}.csv").write_text(
            f"# {name} slice, mirrored wall half-width vs height. z=0 is the led board top. mm\nz_mm,half_width_mm\n{rows}\n")


def run(goal, degree, budget, max_depth, ray_count, device, folder, make_plots=True):
    conic, seed, result, seconds = optimize(goal, degree, budget, max_depth, ray_count, device)
    walls = {"conic": {"row": conic, "diagonal": conic}, "conic fit": slice_walls(seed, degree, device),
             "optimized": slice_walls(result.x, degree, device)}
    report, summary, states, rays = validate(goal, walls, device)
    output = dict(goal=goal, degree=degree, conic=conic.name, depth_mm=float(result.x[0]),
                  row_coefficients=result.x[1:degree + 2].tolist(), diagonal_coefficients=result.x[degree + 2:].tolist(),
                  evaluations=int(result.nfev), seconds=seconds, score=SCORE[goal], joint_score=summary, by_slice=report)
    if make_plots:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "summary.json").write_text(json.dumps(output, indent=1))
        write_profiles(walls["optimized"], result.x[0], folder)
        plots.rays(walls["optimized"], rays, goal, folder / "rays.png")
        plots.distribution(states, goal, folder / "distribution.png")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("goal", choices=["throw", "spot"])
    parser.add_argument("--degree", type=int, default=6)
    parser.add_argument("--budget", type=float, default=120, help="optimizer seconds per run")
    parser.add_argument("--max-depth", type=float, default=40)
    parser.add_argument("--rays", type=int, default=100_000, help="rays per slice seen by the optimizer")
    parser.add_argument("--device", default="auto")
    parser.add_argument("--sweep", action="store_true", help="optimize degrees 2-10, budget each")
    args = parser.parse_args()
    device = optics.pick_device(args.device)
    folder = Path(__file__).parent / "output" / args.goal
    if args.sweep:
        rows = [run(args.goal, n, args.budget, args.max_depth, args.rays, device, folder, False) for n in range(2, 11)]
        for row in rows:
            print(f"degree {row['degree']:2d}: {row['joint_score']}")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "degree_sweep.json").write_text(json.dumps(rows, indent=1))
        plots.degree_sweep(rows, folder / "degree_sweep.png")
    else:
        output = run(args.goal, args.degree, args.budget, args.max_depth, args.rays, device, folder)
        print(json.dumps({k: output[k] for k in ("conic", "depth_mm", "evaluations", "seconds", "joint_score")}, indent=1))
