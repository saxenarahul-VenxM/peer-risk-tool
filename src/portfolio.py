"""Portfolio risk, and how much of it diversification removes."""
import numpy as np


def normalise(weights):
    """Scale the weights so that they add up to 1."""
    weights = np.asarray(weights, dtype=float)
    if (weights < 0).any() or weights.sum() <= 0:
        raise ValueError("Weights must be zero or more, and at least one must be above zero")
    return weights / weights.sum()


def portfolio_std(weights, covariance):
    """Square root of w' Σ w, where Σ is the covariance matrix."""
    weights = np.asarray(weights, dtype=float)
    return float(np.sqrt(weights @ np.asarray(covariance) @ weights))


def portfolio_risk(weights, covariance):
    """Portfolio risk, the average of the separate risks, and the gap between them."""
    weights = normalise(weights)
    separate = np.sqrt(np.diag(np.asarray(covariance)))
    combined = portfolio_std(weights, covariance)
    average = float(weights @ separate)
    return {"portfolio_std": combined, "average_std": average, "benefit": average - combined}
