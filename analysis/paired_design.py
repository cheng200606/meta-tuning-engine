"""Exact conditional paired binary planning, illustrative independent one-pair tasks only."""
import json
import numpy as np
from scipy.stats import binom


def power_curve(disagreement, effect, alpha=0.025, max_n=3000):
    if not 0 < disagreement <= 1 or abs(effect) > disagreement or not 0 < alpha < 1:
        raise ValueError('Invalid probabilities')
    d = np.arange(max_n + 1)
    # Conditional on d discordant tasks, include both tails of Binomial(d, 1/2).
    high = binom.isf(alpha/2, d, .5).astype(int) + 1
    # Correct for floating errors at exact boundaries.
    high -= (binom.sf(high-2, d, .5) <= alpha/2).astype(int)
    if not np.all((binom.sf(high-1, d, .5) <= alpha/2) & (binom.sf(high-2, d, .5) > alpha/2)):
        raise ValueError('Invalid rejection region')
    p = .5 + effect / (2 * disagreement)
    conditional = binom.sf(high-1, d, p) + binom.cdf(d-high, d, p)
    curve = np.empty(max_n+1)
    # Update the marginal distribution recursively, no Monte Carlo.
    masses = np.zeros(max_n+1)
    masses[0] = 1
    for n in range(max_n+1):
        curve[n] = masses[:n+1] @ conditional[:n+1]
        masses[1:n+2] = (1-disagreement)*masses[1:n+2] + disagreement*masses[:min(n+1, max_n)]
        masses[0] *= 1-disagreement
    return curve


if __name__ == '__main__':
    rows = []
    for q in (.1, .2, .3, .5):
        for delta in (.05, .10):
            power = power_curve(q, delta)
            first = np.flatnonzero(power >= .8)
            rows.append({'discordance': q, 'effect': delta, 'n_first_80': int(first[0]) if first.size else None,
                         'power': {n: round(float(power[n]), 9) for n in (24, 50, 100, 250, 500, 1000, 2000)}})
    print(json.dumps({'alpha_per_test': .025, 'model': 'one independent binary pair per task', 'rows': rows}, indent=2))
