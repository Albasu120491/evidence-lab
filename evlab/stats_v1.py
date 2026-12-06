"""The statistics the analysis plan names, in plain Python (no SciPy in this repo).

  wilson            95% interval for one proportion
  newcombe          95% interval for the difference of two proportions, from the two Wilson
                    intervals (the hybrid score method, Newcombe 1998, method 10)
  fisher_two_sided  exact two-sided p-value for a 2x2 table
  mcnemar_exact     exact two-sided p-value for paired binary outcomes (b versus c)
  upper_bound_zero  exact one-sided upper bound on a rate after n runs with no event
  holm              Holm step-down adjusted p-values for a family of tests

All of it is used on small counts, so nothing here is a normal approximation.
"""
import math


def wilson(k, n, z=1.959964):
    """(low, high); n = 0 gives (0, 0)."""
    if n == 0:
        return 0.0, 0.0
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def newcombe(k1, n1, k2, n2):
    """Interval for p1 - p2. (0, 0) when either group is empty."""
    if n1 == 0 or n2 == 0:
        return 0.0, 0.0
    p1, p2 = k1 / n1, k2 / n2
    l1, u1 = wilson(k1, n1)
    l2, u2 = wilson(k2, n2)
    return (p1 - p2 - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2),
            p1 - p2 + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2))


def fisher_two_sided(a, b, c, d):
    """p-value of the table [[a, b], [c, d]], two-sided: the probability of every table at
    least as unlikely as the one observed, with the margins fixed."""
    n = a + b + c + d
    if n == 0:
        return 1.0
    denom = math.comb(n, a + c)
    observed = math.comb(a + b, a) * math.comb(c + d, c)

    def prob(x):
        return math.comb(a + b, x) * math.comb(c + d, a + c - x)

    total = 0
    for x in range(max(0, a + c - (c + d)), min(a + b, a + c) + 1):
        if prob(x) <= observed:
            total += prob(x)
    return min(1.0, total / denom)


def mcnemar_exact(b, c):
    """b runs positive on the first measure only, c on the second only."""
    if b + c == 0:
        return 1.0
    return min(1.0, 2 * sum(math.comb(b + c, i) for i in range(min(b, c) + 1)) / 2 ** (b + c))


def upper_bound_zero(n, conf=0.95):
    return 1 - (1 - conf) ** (1 / n) if n else 1.0


def holm(pvalues):
    """Holm-adjusted p-values, returned in the order of the input. NaN-free: None stays None."""
    m = sum(1 for p in pvalues if p is not None)
    order = sorted((i for i, p in enumerate(pvalues) if p is not None), key=lambda i: pvalues[i])
    adjusted, running = [None] * len(pvalues), 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvalues[i]))
        adjusted[i] = running
    return adjusted


def two_proportions(k1, n1, k2, n2):
    """Everything reported for a comparison of two rates: the rates with their intervals,
    the difference with its interval, and Fisher's exact p."""
    low, high = newcombe(k1, n1, k2, n2)
    return {"k1": k1, "n1": n1, "k2": k2, "n2": n2,
            "p1": k1 / n1 if n1 else 0.0, "p2": k2 / n2 if n2 else 0.0,
            "i1": wilson(k1, n1), "i2": wilson(k2, n2), "diff": low, "diff_high": high,
            "p": fisher_two_sided(k1, n1 - k1, k2, n2 - k2) if n1 and n2 else None}
