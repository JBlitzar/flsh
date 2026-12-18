"""differentiable joint score for the row + diagonal walls (shared depth), for gradient-based optimizers"""
import numpy as np
import torch

import optics2d as optics

SOFT_SCORE = {"throw": optics.soft_throw_gain, "spot": optics.soft_spot_fraction}


def joint_soft_score(parameters, degree, ray_sets, goal, device):
    """parameters: tensor [depth, row coefficients (degree+1), diagonal coefficients (degree+1)]"""
    coefficients = {"row": parameters[1:degree + 2], "diagonal": parameters[degree + 2:]}
    scores = [SOFT_SCORE[goal](*optics.trace(optics.BernsteinWall(parameters[0], coefficients[name], device), rays)[:2])
              for name, rays in ray_sets.items()]
    return torch.stack(scores).mean()


def value_and_gradient(goal, degree, ray_sets, device, rim_step=0.05):
    """returns f(p) -> (-score, -gradient) in float64 numpy, as scipy's jac=True expects.

    Depth and the top coefficients move the rim; rays clearing vs hitting the rim are a visibility jump the
    per-hit gradient misses, so those three entries use central finite differences instead of autograd.
    """
    rim = [0, degree + 1, 2 * degree + 2]

    def score_of(p):
        with torch.no_grad():
            return float(joint_soft_score(torch.tensor(p, dtype=torch.float32, device=device), degree, ray_sets, goal, device))

    def evaluate(p):
        p = np.asarray(p, dtype=np.float64)
        parameters = torch.tensor(p, dtype=torch.float32, device=device, requires_grad=True)
        score = joint_soft_score(parameters, degree, ray_sets, goal, device)
        score.backward()
        gradient = parameters.grad.cpu().double().numpy()
        for i in rim:
            step = np.zeros_like(p)
            step[i] = rim_step
            gradient[i] = (score_of(p + step) - score_of(p - step)) / (2 * rim_step)
        return -score.item(), -gradient
    return evaluate
