"""What was known when. Helpers later parts use to back-test at a past cutoff with only what was known then.

join_month_est(customers) -> Series "YYYY-MM": the month of last_day minus tenure_months (month precision).
tenure_at(customers, cutoff) -> Int64 months from join_month_est to the cutoff's month; <NA> when not yet
    joined. Never use tenure_months at a cutoff: it counts to the customer's last day.
active_at(customers, cutoff) -> boolean: joined by the cutoff and no churn_date before it.
notes_known_at(notes, cutoff) -> boolean: date_known and date before the cutoff. Undated notes are never known.
`cutoff` is a date, a Timestamp or ISO text. A customer joined "by the cutoff" when their estimated join
month is the cutoff's month or earlier.
"""
import pandas as pd


def _cutoff(cutoff) -> pd.Timestamp:
    return pd.Timestamp(cutoff)


def join_month_est(customers: pd.DataFrame) -> pd.Series:
    last_day = pd.to_datetime(customers["last_day"], format="%Y-%m-%d")
    tenure = customers["tenure_months"]
    months = last_day.dt.to_period("M") - tenure.fillna(0).astype(int).to_numpy()
    return months.astype(str).where(tenure.notna(), "")


def tenure_at(customers: pd.DataFrame, cutoff) -> pd.Series:
    cut = _cutoff(cutoff)
    joined = customers["join_month_est"].astype(str)
    has = joined != ""
    months = pd.Series(pd.NA, index=customers.index, dtype="Int64")
    text = joined[has]
    joined_n = text.str[:4].astype(int) * 12 + text.str[5:7].astype(int)  # "YYYY-MM" as a month number
    diff = (cut.year * 12 + cut.month) - joined_n
    months[has] = diff.astype("Int64")
    return months.where(months >= 0, pd.NA)


def active_at(customers: pd.DataFrame, cutoff) -> pd.Series:
    cut = _cutoff(cutoff)
    joined = tenure_at(customers, cut).notna()
    churn = customers["churn_date"].fillna("")
    left_before = (churn != "") & (churn < cut.strftime("%Y-%m-%d"))
    return (joined & ~left_before).astype("boolean")


def notes_known_at(notes: pd.DataFrame, cutoff) -> pd.Series:
    cut = _cutoff(cutoff).strftime("%Y-%m-%d")
    known = notes["date_known"].fillna(False).astype(bool)
    return (known & (notes["date"] < cut)).astype("boolean")
