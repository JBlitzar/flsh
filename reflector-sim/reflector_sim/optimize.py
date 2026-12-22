"""3D Monte Carlo raytracer and polynomial optimizer for the flsh LED board.

Usage:
    uv run reflector throw --max-aperture 80 --rays 200000
    uv run reflector spot --max-aperture 80 --rays 200000
    uv run reflector optimize --sweep --max-aperture 80

Depth is an optimizer variable: it is bounded by the deepest exact conic that fits the aperture.
"""

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np
import torch
from scipy.optimize import minimize

from .core import optics
from .core import walls
from .core import objective

EVALUATIONS_PER_SCORE = 1  # number of full ray sets to evaluate per objective call during optimization


def summary_json(metadata):
    """summary without wall-clock timing, so rerunning the same command writes the same file"""
    return {key: value for key, value in metadata.items() if key != "opt_seconds"}


def make_wall_from_params(params, degree, device, freeform=True):
    """parameters = [depth, coefficients] for revolution, or [depth, row, middle, diagonal] for freeform"""
    return walls.wall_from_parameters(params, degree, device, freeform)


def evaluate_with_optimizer(goal, degree, rays, device, params, freeform, evals_per_score=EVALUATIONS_PER_SCORE):
    """Return (-aggregate_score, -gradient) for L-BFGS-B.

    The aggregate_score is the average of evals_per_score internal soft scores.
    Gradients come from autograd and are averaged across evaluations.
    """
    p_tensor = torch.tensor(params, dtype=torch.float32, device=device, requires_grad=True)

    total_log_score = 0.0
    total_gram = 0.0

    for _ in range(evals_per_score):
        score = objective.soft_score(p_tensor, degree, rays, goal, device, freeform)
        score.backward()
        total_log_score += float(score.detach())
        total_gram += p_tensor.grad
        p_tensor.grad.zero_()

    # Average
    avg_score = total_log_score / evals_per_score
    avg_grad = (total_gram / evals_per_score).detach().cpu().numpy().copy()

    # L-BFGS-B expects -value, -gradient
    return -avg_score, -avg_grad


def choose_seed(profiles, degree, max_radius, depth_cap, rays, goal, device, freeform):
    """fit every candidate conic and keep the one that scores best on the optimizer rays"""
    best = None
    for name, depth, z, r in profiles:
        coefficients = walls.fit_bernstein(z, r, depth, degree, max_radius)
        copies = [coefficients.copy(), coefficients.copy()] if freeform else []
        seed = np.concatenate([[depth], coefficients, *copies])
        seed[0] = np.clip(seed[0], 5.0, depth_cap)
        seed[1:] = np.clip(seed[1:], walls.MIN_RADIUS, max_radius)
        with torch.no_grad():
            score = float(objective.soft_score(torch.tensor(seed, dtype=torch.float32, device=device),
                                               degree, rays, goal, device, freeform))
        if best is None or score > best[0]:
            best = (score, name, seed)
    return best


def run(goal, degree_int, budget, max_aperture, ray_count, device, freeform=False, seed_ray_count=200_000,
        evals_per_score=EVALUATIONS_PER_SCORE):
    """Run a single optimization for the given goal and maximum opening diameter."""

    max_radius = max_aperture / 2.0
    depth_cap = walls.depth_limit(max_radius)

    # Sample rays once for this optimization run
    rays = optics.sample_rays(seed_ray_count, 1, device, source="uniform")

    profiles = walls.starting_profiles(goal, max_radius)
    if not profiles:
        raise ValueError(f"No valid starting profiles for goal={goal}, aperture={max_aperture} mm")

    seed_score, seed_name, seed = choose_seed(profiles, degree_int, max_radius, depth_cap, rays, goal,
                                              device, freeform)

    # Iteration budget, not wall-clock time: converged runs stop well before this cap
    start_time = time.time()
    max_iterations = int(budget * (ray_count / seed_ray_count) * 4)  # rough estimate

    # Bounds: depth, then all coefficients
    n = degree_int + 1
    bounds = [
        [5.0, depth_cap],  # depth
    ]
    bounds.extend([[walls.MIN_RADIUS, max_radius]] * (3 * n if freeform else n))  # coefficients

    # Define evaluation function explicitly with parameters captured by value
    def evaluate_for_minimize(params):
        return evaluate_with_optimizer(goal, degree_int, rays, device, params, freeform, evals_per_score)

    result = minimize(
        evaluate_for_minimize,
        seed,
        method='L-BFGS-B',
        jac=True,
        bounds=bounds,
        options={
            'maxiter': max_iterations,
            'ftol': 1e-8,
            'gtol': 1e-8,
        }
    )
    opt_time = time.time() - start_time

    # Extract coefficients from result.x (which was optimized)
    n = degree_int + 1
    p_final = result.x

    # Debug: check if optimized params are reasonable
    if not np.all((p_final[1:] >= walls.MIN_RADIUS) & (p_final[1:] <= max_radius)):
        print(f"WARNING: Coefficients outside bounds: min={p_final[1:].min():.2f}, max={p_final[1:].max():.2f}")
        print(f" Using original seeds instead")
        p_final = seed.copy()
        result.x = p_final

    # Build final output array (- this is what walls.py expects)
    full_params = np.asarray(p_final).copy()
    row = p_final[1:1 + n]
    middle = p_final[1 + n:1 + 2 * n] if freeform else row
    diagonal = p_final[1 + 2 * n:1 + 3 * n] if freeform else row

    with torch.no_grad():
        final_wall = make_wall_from_params(torch.tensor(p_final, dtype=torch.float32, device=device),
                                           degree_int, device, freeform)
        z_grid = torch.linspace(0, float(p_final[0]), 201, device=device)
        phi_grid = torch.linspace(0, math.pi / 4, 181, device=device)
        zz, pp = torch.meshgrid(z_grid, phi_grid, indexing="ij")
        aperture = 2 * float(final_wall.radius_at(zz, pp).max())

    output = {
        'goal': goal,
        'mode': 'freeform' if freeform else 'revolution',
        'degree': degree_int,
        'max_aperture_mm': float(max_aperture),
        'aperture_mm': aperture,
        'seed_profile': seed_name,
        'seed_score': float(seed_score),
        'depth_mm': float(p_final[0]),
        'row_coefficients': row.tolist(),
        'middle_coefficients': middle.tolist(),
        'diagonal_coefficients': diagonal.tolist(),
        'evaluations': int(result.nfev),
        'iterations': int(result.nit),
        'opt_seconds': round(opt_time, 2),
        'joint_score': -float(result.fun),
        'final_gradient_l2': float(np.linalg.norm(result.jac))
    }
    return full_params, output


def run_with_validation(goal, degree_int, params, ray_count, device, freeform=False):
    """Run a fresh evaluation on the final wall and return optical metrics."""
    params_t = torch.tensor(params, dtype=torch.float32, device=device)
    wall = make_wall_from_params(params_t, degree_int, device, freeform)

    with torch.no_grad():
        # Seeds differ from the optimization rays (seed 1) so this is a real held-out check
        rays = optics.sample_rays(ray_count, 101, device, source="uniform")
        state, weight, _ = optics.trace(wall, rays)
        metrics = optics.metrics(state, weight)

        validation_rays = optics.sample_rays(ray_count // 2, 102, device, source="uniform")
        val_state, val_weight, _ = optics.trace(wall, validation_rays)
        val_metrics = optics.metrics(val_state, val_weight)

    merged = metrics.copy()
    merged.update({
        'validation_score': val_metrics['soft_spot_fraction'] if goal == 'spot' else val_metrics['soft_throw_gain'],
        'validation_flux_out': val_metrics['flux_out'],
    })
    return merged


def write_plots(goal, degree, params, folder, device, ray_count, freeform=False):
    """3D wall, ray and far-field figures next to summary.json"""
    import plots3d
    wall = make_wall_from_params(torch.tensor(params, dtype=torch.float32, device=device), degree, device, freeform)
    plots3d.make_plots(wall, float(params[0]), goal, folder, device, ray_count)


def report_run(goal, params, metadata, folder, ray_count, device, freeform, plots=True):
    """write summary.json, validation.json and optional figures for one finished run"""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "summary.json").write_text(json.dumps(summary_json(metadata), indent=1))
    validation = run_with_validation(goal, metadata["degree"], params, ray_count, device, freeform)
    (folder / "validation.json").write_text(json.dumps(validation, indent=1))
    if plots:
        write_plots(goal, metadata["degree"], params, folder, device, ray_count, freeform)
    return validation


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("goal", choices=["throw", "spot"])
    parser.add_argument("--degree", type=int, default=6, help="polynomial degree")
    parser.add_argument("--budget", type=float, default=30,
                        help="iteration budget (L-BFGS-B max iterations = budget * rays / seed rays * 4)")
    parser.add_argument("--max-aperture", type=float, default=80.0,
                        help="maximum reflector opening diameter in mm")
    parser.add_argument("--freeform", action="store_true",
                        help="optimize the optional 3-profile freeform basis instead of one revolved profile")
    parser.add_argument("--rays", type=int, default=200000, help="rays per evaluation")
    parser.add_argument("--device", default="auto", help="mps|cuda|cpu")
    parser.add_argument("--sweep", action="store_true", help="optimize degrees 2-10, budget each")
    parser.add_argument("--aperture-sweep", metavar="MM",
                        help="comma separated max apertures, e.g. 20,40,60,80; "
                             "writes output/<goal>/aperture_<mm>/")
    args = parser.parse_args()
    if args.max_aperture <= 2 * walls.MIN_RADIUS:
        parser.error(f"--max-aperture must exceed the board footprint ({2 * walls.MIN_RADIUS:g} mm)")

    device = optics.pick_device(args.device)

    if args.aperture_sweep:
        apertures = [float(value) for value in args.aperture_sweep.split(",")]
        for aperture in apertures:
            if aperture <= 2 * walls.MIN_RADIUS:
                parser.error(f"{aperture:g} mm does not clear the board footprint")
            print(f"\n=== Sweeping max aperture {aperture:g} mm (goal: {args.goal}) ===")
            full_params, metadata = run(args.goal, args.degree, args.budget, aperture, args.rays,
                                        device, args.freeform)
            folder = Path(__file__).resolve().parents[1] / "output" / args.goal / f"aperture_{aperture:g}"
            report_run(args.goal, full_params, metadata, folder, args.rays, device, args.freeform,
                       plots=False)
            print(json.dumps({key: metadata[key] for key in
                              ('max_aperture_mm', 'aperture_mm', 'depth_mm', 'evaluations', 'iterations')},
                             indent=1))
        return

    if args.sweep:
        for degree in range(2, 11):
            print(f"\n=== Sweeping degree {degree} (goal: {args.goal}) ===")
            try:
                opt_result = run(args.goal, degree, args.budget, args.max_aperture, args.rays, device, args.freeform)

                # If run returns tuple (params, metadata), unpack it
                full_params, metadata = opt_result if isinstance(opt_result, tuple) else (None, opt_result)

                # Write summary
                out_dir = Path(__file__).resolve().parents[1] / "output" / args.goal
                out_dir.mkdir(parents=True, exist_ok=True)
                deg_dir = out_dir / f"degree_{degree}"
                deg_dir.mkdir(exist_ok=True)
                (deg_dir / "summary.json").write_text(json.dumps(summary_json(metadata), indent=1))

                print(json.dumps({k: metadata[k] for k in ('mode', 'degree', 'depth_mm', 'evaluations', 'iterations', 'opt_seconds', 'joint_score')}, indent=1))
            except Exception as e:
                print(f"Degree {degree} failed: {e}")

        return

    full_params, metadata = run(args.goal, args.degree, args.budget, args.max_aperture, args.rays, device, args.freeform)

    out_dir = Path(__file__).resolve().parents[1] / "output" / args.goal
    validation = report_run(args.goal, full_params, metadata, out_dir, args.rays, device, args.freeform)

    summary = {k: metadata[k] for k in (
        'goal', 'mode', 'degree', 'max_aperture_mm', 'aperture_mm', 'depth_mm', 'seed_profile', 'evaluations',
        'iterations', 'opt_seconds', 'joint_score'
    )}
    summary['validation_score'] = validation['validation_score']
    summary['validation_flux_out'] = validation['validation_flux_out']
    print(json.dumps(summary, indent=1))

    print(f"wrote 3D figures to {out_dir}")

if __name__ == "__main__":
    main()
