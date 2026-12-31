"""Small statistics helpers every Part 3 table uses. Plain functions on plain numbers.

wilson_ci(k, n) -> (low, high) in percent: the Wilson 95% range of a sample rate k / n.
newcomb_diff_ci(k1, n1, k2, n2) -> (low, high) in percentage points: the 95% range of rate1 minus rate2
    (statsmodels confint_proportions_2indep, method "newcomb", compare "diff").
poisson_scale_range(n, scale) -> (low, high): the exact 95% Poisson range of a sample count, times the scale.
lift(rate_a, rate_b) -> rate_a / rate_b (nan when rate_b is 0).
smallest_detectable_lift(p, n1, n2) -> percentage points: the difference a two-group comparison could detect
    with 80% power at a two-sided 5% level (normal approximation around the held-back rate p).
smallest_detectable_difference(p1, n1, p2, n2) -> the same with each group's own rate (the two-proportion formula).
z_for_power(power) -> the normal quantile for a power (0.80 gives Z80).
pct(k, n) -> 100 * k / n (nan when n is 0).
"""
import math

from scipy import stats as sp_stats

Z95 = 1.959963984540054
Z80 = 0.8416212335729143


def pct(k, n) -> float:
    return float("nan") if not n else 100.0 * float(k) / float(n)


def wilson_ci(k, n, z: float = Z95) -> tuple:
    """Wilson score interval for k successes in n trials, in percent."""
    if not n:
        return float("nan"), float("nan")
    k, n = float(k), float(n)
    p = k / n
    denominator = 1.0 + z * z / n
    centre = (p + z * z / (2.0 * n)) / denominator
    half = z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n)) / denominator
    low = 0.0 if k == 0 else 100.0 * max(0.0, centre - half)
    high = 100.0 if k == n else 100.0 * min(1.0, centre + half)
    return low, high


def newcomb_diff_ci(k1, n1, k2, n2) -> tuple:
    """95% range of (k1/n1 - k2/n2) in percentage points, Newcombe's hybrid score method."""
    if not n1 or not n2:
        return float("nan"), float("nan")
    from statsmodels.stats.proportion import confint_proportions_2indep

    low, high = confint_proportions_2indep(int(k1), int(n1), int(k2), int(n2), method="newcomb", compare="diff")
    return 100.0 * float(low), 100.0 * float(high)


def poisson_scale_range(n, scale) -> tuple:
    """Exact 95% Poisson range of a sample count `n`, multiplied by `scale`."""
    n = int(n)
    low = 0.0 if n == 0 else sp_stats.chi2.ppf(0.025, 2 * n) / 2.0
    high = sp_stats.chi2.ppf(0.975, 2 * (n + 1)) / 2.0
    return float(low) * scale, float(high) * scale


def lift(rate_a, rate_b) -> float:
    try:
        return float(rate_a) / float(rate_b) if float(rate_b) else float("nan")
    except (TypeError, ValueError):
        return float("nan")


def smallest_detectable_lift(p, n1, n2, power_z: float = Z80) -> float:
    """Percentage points: (z_0.975 + z_0.80) * sqrt(p(1-p)(1/n1 + 1/n2)), with p the held-back rate (0 to 1)."""
    if not n1 or not n2:
        return float("nan")
    p = float(p)
    if p != p:
        return float("nan")
    p = min(1.0, max(0.0, p))  # a rate just outside 0 to 1 from rounding gives a nonsense square root, never a crash
    return 100.0 * (Z95 + power_z) * math.sqrt(p * (1.0 - p) * (1.0 / float(n1) + 1.0 / float(n2)))


def smallest_detectable_difference(p1, n1, p2, n2, power_z: float = Z80) -> float:
    """Percentage points: the two-proportion formula with each group's own rate, (z_0.975 + z_0.80) * sqrt(p1(1-p1)/n1 + p2(1-p2)/n2)."""
    if not n1 or not n2:
        return float("nan")
    p1, p2 = float(p1), float(p2)
    if p1 != p1 or p2 != p2:
        return float("nan")
    p1, p2 = min(1.0, max(0.0, p1)), min(1.0, max(0.0, p2))
    return 100.0 * (Z95 + power_z) * math.sqrt(p1 * (1.0 - p1) / float(n1) + p2 * (1.0 - p2) / float(n2))


def z_for_power(power: float) -> float:
    """The normal quantile of `power` (0.80 gives Z80)."""
    return float(sp_stats.norm.ppf(float(power)))
