"""Shared vocabulary for the Part 3 tables: basis labels, rate rows, scaling, date helpers.

Basis values (the `basis` column every rate table carries):
  KNOWN      "known at the time"               dated data before the outcome window
  IN_SAMPLE  "in-sample association"           latest values or same-window data
  TODAY      "today's audience (1 Jul 2026)"   the audience as of the data pull
  CAUSED     "caused (held-back groups)"       treated against a random held-back group
  CREDITED   "credited (campaign tool)"        the campaign tool's attribution, no control group
  ESTIMATE   "estimate (team assumption)"      arithmetic on a stated assumption
rate_fields(k, n) -> dict rate_pct, low_pct, high_pct (Wilson 95%).
scale_fields(n, ratio) -> dict at_scale, scale_low, scale_high (exact Poisson 95% range times the ratio).
to_dt(series) -> datetime Series from ISO text ('' becomes NaT).
mask(series) -> plain bool numpy-backed Series from a nullable boolean column.
"""
import pandas as pd

from formosa.analysis.stats import poisson_scale_range, wilson_ci

KNOWN = "known at the time"
IN_SAMPLE = "in-sample association"
TODAY = "today's audience (1 Jul 2026)"
CAUSED = "caused (held-back groups)"
CREDITED = "credited (campaign tool)"
ESTIMATE = "estimate (team assumption)"
PENDING = "pending AI labels"
READY = "ready"
CHURN_PERIOD = "2026-01-01 to 2026-06-30"
NOTES_PERIOD = "2025-10-01 to 2026-06-30"
CAMPAIGN_PERIOD = "2024-07 to 2026-06"
HOLDOUT_PERIOD = "2025-07 to 2026-06"


def mask(series: pd.Series) -> pd.Series:
    return series.fillna(False).astype(bool)


def to_dt(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series.replace("", pd.NA), format="%Y-%m-%d", errors="coerce")


def rate_fields(k, n, prefix: str = "") -> dict:
    low, high = wilson_ci(k, n)
    rate = 100.0 * float(k) / float(n) if n else float("nan")
    return {prefix + "rate_pct": round(rate, 2), prefix + "low_pct": round(low, 2), prefix + "high_pct": round(high, 2)}


def scale_fields(n, ratio: int, prefix: str = "") -> dict:
    low, high = poisson_scale_range(int(n), ratio)
    return {prefix + "at_scale": int(n) * ratio, prefix + "scale_low": int(round(low)), prefix + "scale_high": int(round(high))}


def r2(value) -> float:
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return float("nan")


def r4(value) -> float:
    try:
        return round(float(value), 4)
    except (TypeError, ValueError):
        return float("nan")
