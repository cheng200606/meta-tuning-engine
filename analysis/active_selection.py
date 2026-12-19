"""Binary acquisition for a shared label. See docs/paper/active-order-plan.md.

Independent NumPy implementation. Only votes and observed prefix counts are
accepted here. Different agent executions do not share a label.
"""
from functools import lru_cache

import numpy as np
from scipy.special import betainc, betaln, entr

EPSILONS = (46, 35, 41, 45, 49)
TOL_BITS = 1e-12


def binary_table(votes):
    votes = np.asarray(votes)
    if votes.ndim != 2 or not len(votes) or votes.shape[1] < 2 or not np.isin(votes, [0, 1]).all():
        raise ValueError('A complete binary table with at least two columns is required')
    return votes.astype(int)


def entropy(prob):
    return np.sum(entr(prob), axis=-1) / np.log(2.0)


def selector_cost(patterns, successes, epsilon):
    """Okanovic et al., Algorithm 1. Conditional entropy averaged over both classes."""
    if not 0.0 < epsilon < 0.5:
        raise ValueError('Expected 0 < epsilon < 1/2')
    n = np.asarray(successes)
    if n.shape != (patterns.shape[1],) or np.any(n < 0):
        raise ValueError('Invalid observed scores')
    log_odds = np.log((1.0 - epsilon) / epsilon)
    scores = (n + (patterns[:, None, :] == np.arange(2)[None, :, None])) * log_odds
    weight = np.exp(scores - np.max(scores, axis=-1, keepdims=True))
    return entropy(weight / weight.sum(axis=-1, keepdims=True)).mean(axis=1)


def consensus_prior(votes, code):
    """H x true class x prediction, one-hot predictions, class zero wins ties."""
    h = votes.shape[1]
    majority = (2 * votes.sum(axis=1) > h).astype(int)
    counts = np.zeros((h, 2, 2), dtype=float)
    for y in (0, 1):
        data = votes[majority == y]
        counts[:, y, 1] = data.sum(axis=0)
        counts[:, y, 0] = len(data) - counts[:, y, 1]
        if code and len(data):
            counts[:, y] /= len(data)
    return 2.0 * (1.0 + 0.1 * counts)


def class_weights(theta, votes, code):
    """Code uses predicted columns of counts, Eq. (10) uses rows of the mean."""
    h = np.arange(votes.shape[1])
    if code:
        weight = theta.transpose(0, 2, 1)[h, votes].sum(axis=1)
    else:
        means = theta / theta.sum(axis=-1, keepdims=True)
        weight = means[h, votes].sum(axis=1)
    return weight / weight.sum(axis=-1, keepdims=True)


def beta_grid(theta, step, points, code):
    """Density and CDF for each class/hypothesis with each possible update.

    Shape (3, 2, H, points). First axis means no update, wrong, correct.
    Class-specific quantities can be reused across possible next rows.
    """
    x = np.linspace(1e-6, 1 - 1e-6, points)
    diag = np.diagonal(theta, axis1=1, axis2=2).T
    off = theta.sum(axis=2).T - diag
    a = np.stack([diag, diag, diag + step])[..., None]
    b = np.stack([off, off + step, off])[..., None]
    density = np.exp((a-1) * np.log(x) + (b-1) * np.log1p(-x) - betaln(a, b))
    if code:
        cdf = np.zeros_like(density)
        cdf[..., 1:] = np.cumsum((density[..., :-1] + density[..., 1:]) * (np.diff(x)/2), axis=-1)
    else:
        cdf = betainc(a, b, x)
    return density, cdf, x


def best_probability(pdf, cdf, x, code):
    """Probability each independent continuous variate is the largest."""
    if code:
        logcdf = np.log(np.maximum(cdf, 1e-30))
        product = np.exp(np.clip(logcdf.sum(axis=-2, keepdims=True) - logcdf, -80, 80))
    else:
        # Avoid dividing by near-zero CDFs in the lower tail.
        product = np.ones_like(cdf)
        product[..., 1:, :] = np.cumprod(cdf[..., :-1, :], axis=-2)
        product[..., :-1, :] *= np.cumprod(cdf[..., :0:-1, :], axis=-2)[..., ::-1, :]
    estimates = np.trapezoid(pdf * product, x=x, axis=-1)
    if not np.isfinite(estimates).all() or (estimates <= 0).any():
        raise ValueError('Invalid integration')
    return estimates / estimates.sum(axis=-1, keepdims=True)


def coda_cost(patterns, votes, theta, code, points):
    """Kay et al., two interpretations of Eqs. (5)-(18) with binary votes."""
    if points < 32 or np.any(theta <= 0) or theta.shape != (patterns.shape[1], 2, 2):
        raise ValueError('Invalid prior or integration grid')
    pi = class_weights(theta, votes, code).mean(axis=0)
    conditional = class_weights(theta, patterns, code)
    pdf, cdf, x = beta_grid(theta, 1.0 if code else 0.01, points, code)
    h = np.arange(patterns.shape[1])
    expected = np.zeros(len(patterns))
    if code:
        old = best_probability(pdf[0], cdf[0], x, True)
    for y in (0, 1):
        # A hypothetical update changes only the row of the posited class.
        index = 1 + (patterns == y)
        density, dist = pdf[index, y, h], cdf[index, y, h]
        if code:
            updated = best_probability(density, dist, x, True)
            post = pi[y] * updated + pi[1-y] * old[1-y]
        else:
            density = pi[y] * density + pi[1-y] * pdf[0, 1-y]
            dist = pi[y] * dist + pi[1-y] * cdf[0, 1-y]
            post = best_probability(density, dist, x, False)
        expected += conditional[:, y] * entropy(post)
    return expected


def acquisition(votes, method, *, grid_multiplier=1):
    """Return a prefix-only cost function that never receives withheld labels."""
    votes = binary_table(votes)
    patterns, index = np.unique(votes, axis=0, return_inverse=True)
    h = votes.shape[1]
    if method in ('coda_code', 'coda_eq'):
        code = method == 'coda_code'
        points = grid_multiplier * (256 if code else 512)
        prior = consensus_prior(votes, code)

        @lru_cache(maxsize=4096)
        def costs(counts):
            theta = prior + .01 * np.asarray(counts).reshape(h, 2, 2)
            return coda_cost(patterns, votes, theta, code, points)[index]

        return costs

    if method not in [f'ms_{e}' for e in EPSILONS]:
        raise ValueError('Unknown acquisition rule')
    epsilon = int(method[3:]) / 100

    @lru_cache(maxsize=4096)
    def costs(counts):
        table = np.asarray(counts).reshape(h, 2, 2)
        return selector_cost(patterns, table[:, 0, 0] + table[:, 1, 1], epsilon)[index]

    return costs
