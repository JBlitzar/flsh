"""differentiable score of a freeform wall, with hybrid gradients for scipy"""
import numpy as np
import torch

from . import optics
from .walls import wall_from_parameters

SOFT_SCORE = {"throw": optics.soft_throw_gain, "spot": optics.soft_spot_fraction}


def soft_score(parameters, degree, rays, goal, device, freeform=True):
    state, weight, _ = optics.trace(wall_from_parameters(parameters, degree, device, freeform), rays)
    return SOFT_SCORE[goal](state, weight)


def rim_indices(degree):
    """depth and the top coefficient of each profile: they move the rim"""
    n = degree + 1
    return [0, n, 2 * n, 3 * n]


def value_and_gradient(goal, degree, rays, device, rim_step=0.05):
    """f(p) -> (-score, -gradient) as scipy's jac=True expects.

    Rays clearing vs hitting the rim are a visibility jump the per-hit implicit gradient cannot see,
    so the rim entries use central finite differences; all other entries come from autograd.
    """
    def score_of(p):
        with torch.no_grad():
            return float(soft_score(torch.tensor(p, dtype=torch.float32, device=device), degree, rays, goal, device))

    def evaluate(p):
        p = np.asarray(p, dtype=np.float64)
        parameters = torch.tensor(p, dtype=torch.float32, device=device, requires_grad=True)
        score = soft_score(parameters, degree, rays, goal, device)
        score.backward()
        assert parameters.grad is not None
        gradient = parameters.grad.cpu().double().numpy()
        for i in rim_indices(degree):
            step = np.zeros_like(p)
            step[i] = rim_step
            gradient[i] = (score_of(p + step) - score_of(p - step)) / (2 * rim_step)
        return -score.item(), -gradient
    return evaluate, score_of
