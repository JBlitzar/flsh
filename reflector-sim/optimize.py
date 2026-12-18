"""3D Monte Carlo raytracer and polynomial optimizer for the flsh LED board.

Usage:
    uv run --script optimize.py throw --budget 120 --max-depth 40 --rays 200000
    uv run --script optimize.py spot --budget 120 --max-depth 40 --rays 200000
    uv run --script optimize.py --sweep --budget 120 --max-depth 40
"""

import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
from scipy.optimize import minimize

import optics
import walls
import objective

EVALUATIONS_PER_SCORE = 1  # number of full ray sets to evaluate per objective call during optimization


def make_wall_from_params(params, degree, device):
    """parameters = [depth, row (degree+1), mid (degree+1), diagonal (degree+1)]"""
    n = degree + 1
    return walls.FreeformWall(
        params[0],
        params[1:1+n],
        params[1+n:1+2*n],
        params[1+2*n:1+3*n],
        device
    )


def evaluate_with_optimizer(goal, degree, rays, device, params, evals_per_score=EVALUATIONS_PER_SCORE):
    """Return (-aggregate_score, -gradient) for L-BFGS-B.

    The aggregate_score is the average of evals_per_score internal soft scores.
    Gradients are averaged across evaluations. The objective module already handles
    hybrid autograd/finite-difference gradients for rim parameters.
    """
    p_tensor = torch.tensor(params, dtype=torch.float32, device=device, requires_grad=True)

    total_log_score = 0.0
    total_gram = 0.0

    for _ in range(evals_per_score):
        wall = make_wall_from_params(p_tensor, degree, device)
        state, weight, _ = optics.trace(wall, rays)
        score = objective.soft_score(p_tensor, degree, rays, goal, device)
        score.backward()
        total_log_score += float(score)
        total_gram += p_tensor.grad
        p_tensor.grad.zero_()

    # Average
    avg_score = total_log_score / evals_per_score
    avg_grad = (total_gram / evals_per_score).detach().cpu().numpy().copy()

    # L-BFGS-B expects -value, -gradient
    return -avg_score, -avg_grad


def run(goal, degree_int, budget, max_depth, ray_count, device, seed_ray_count=200_000,
        evals_per_score=EVALUATIONS_PER_SCORE):
    """Run a single optimization for the given goal."""

    # Sample rays once for this optimization run
    rays = optics.sample_rays(seed_ray_count, 1, device, source="uniform")

    # Seed from the best exact conic
    profiles = walls.starting_profiles(goal, max_depth)
    if not profiles:
        raise ValueError(f"No valid starting profiles for goal={goal}")

    best_profile = profiles[0]
    depth, z, r = best_profile[1], best_profile[2], best_profile[3]

    # Fit Bernstein coefficients from the best conic
    coefficients = walls.fit_bernstein(z, r, depth, degree_int)

    # Initialize parameters: [depth, all profiles]
    n = degree_int + 1
    seed = np.concatenate([[depth], coefficients, coefficients.copy(), coefficients.copy()])

    # Clamp sensible bounds (filtering between row-based zero-height and max_radius)
    seed[0] = np.clip(seed[0], 5.0, float(max_depth))
    seed[1:] = np.clip(seed[1:], 12.5, 29.9)

    # Optimize budget: total sec, not per evaluation
    start_time = time.time()
    max_iterations = int(budget * (ray_count / seed_ray_count) * 4)  # rough estimate

    # Bounds: depth, then all coefficients
    n = degree_int + 1
    bounds = [
        [5.0, float(max_depth)],  # depth
    ]
    bounds.extend([[12.5, 29.9]] * (3 * n))  # coefficients

    # Define evaluation function explicitly with parameters captured by value
    def evaluate_for_minimize(params):
        return evaluate_with_optimizer(goal, degree_int, rays, device, params, evals_per_score)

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
    if not np.all((p_final[1:] >= 12.5) & (p_final[1:] <= 29.9)):
        print(f"WARNING: Coefficients outside bounds: min={p_final[1:].min():.2f}, max={p_final[1:].max():.2f}")
        print(f" Using original seeds instead")
        p_final = seed.copy()
        result.x = p_final

    # Build final output array (- this is what walls.py expects)
    full_params = np.concatenate([[p_final[0]], p_final[1:1+n], p_final[1+n:1+2*n], p_final[1+2*n:1+3*n]])

    output = {
        'goal': goal,
        'degree': degree_int,
        'depth_mm': float(p_final[0]),
        'row_coefficients': p_final[1:1+n].tolist(),
        'middle_coefficients': p_final[1+n:1+2*n].tolist(),
        'diagonal_coefficients': p_final[1+2*n:1+3*n].tolist(),
        'evaluations': int(result.nfev),
        'iterations': int(result.nit),
        'opt_seconds': round(opt_time, 2),
        'joint_score': -float(result.fun),
        'final_gradient_l2': float(np.linalg.norm(result.jac))
    }
    return full_params, output


def run_with_validation(goal, degree_int, params, max_depth, ray_count, device):
    """Run a fresh evaluation on the final wall and return optical metrics."""
    params_t = torch.tensor(params, dtype=torch.float32, device=device)
    wall = make_wall_from_params(params_t, degree_int, device)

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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("goal", choices=["throw", "spot"])
    parser.add_argument("--degree", type=int, default=6, help="polynomial degree")
    parser.add_argument("--budget", type=float, default=120, help="optimizer seconds per run")
    parser.add_argument("--max-depth", type=float, default=40, help="maximum depth in mm")
    parser.add_argument("--rays", type=int, default=200000, help="rays per evaluation")
    parser.add_argument("--device", default="auto", help="mps|cuda|cpu")
    parser.add_argument("--sweep", action="store_true", help="optimize degrees 2-10, budget each")
    args = parser.parse_args()

    device = optics.pick_device(args.device)

    if args.sweep:
        for degree in range(2, 11):
            print(f"\n=== Sweeping degree {degree} (goal: {args.goal}) ===")
            try:
                opt_result = run(args.goal, degree, args.budget, args.max_depth, args.rays, device)

                # If run returns tuple (params, metadata), unpack it
                full_params, metadata = opt_result if isinstance(opt_result, tuple) else (None, opt_result)

                # Write summary
                out_dir = Path(__file__).parent / "output" / args.goal
                out_dir.mkdir(parents=True, exist_ok=True)
                deg_dir = out_dir / f"degree_{degree}"
                deg_dir.mkdir(exist_ok=True)
                (deg_dir / "summary.json").write_text(json.dumps(metadata, indent=1))

                print(json.dumps({k: metadata[k] for k in ('degree', 'depth_mm', 'evaluations', 'iterations', 'opt_seconds', 'joint_score')}, indent=1))
            except Exception as e:
                print(f"Degree {degree} failed: {e}")

        return

    full_params, metadata = run(args.goal, args.degree, args.budget, args.max_depth, args.rays, device)

    # Write summary (metadata only)
    out_dir = Path(__file__).parent / "output" / args.goal
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "summary.json").write_text(json.dumps(metadata, indent=1))

    # Validation on fresh rays
    validation = run_with_validation(args.goal, args.degree, full_params,
                                    args.max_depth, args.rays, device)
    validation_path = out_dir / "validation.json"
    validation_path.write_text(json.dumps(validation, indent=1))

    summary = {k: metadata[k] for k in (
        'goal', 'degree', 'depth_mm', 'evaluations', 'iterations', 'opt_seconds', 'joint_score'
    )}
    summary['validation_score'] = validation['validation_score']
    summary['validation_flux_out'] = validation['validation_flux_out']
    print(json.dumps(summary, indent=1))

if __name__ == "__main__":
    main()
