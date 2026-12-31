"""Who leaves (step E): monthly churn, mix against rate, drivers, time-honest tenure.

monthly_churn(customers, plans, months, label) -> one row per month: plan_group, month, at_risk, left, rate_pct,
    low_pct, high_pct, days_in_month, rate_per_30_days_pct, basis, source, note. The client's definition: left
    in the month divided by customers who had not left before the month began; a customer counts from
    join_month_est; plan_type is the latest value.
churn_mix_rate(customers, cfg) -> blended postpaid plus prepaid churn, February against May: rows for each
    group and the total with the change split into within-group and mix parts.
churn_drivers(customers, notes) -> postpaid, in-sample association: driver, level, customers, leavers, rate_pct,
    low_pct, high_pct, share_of_leavers_pct, share_of_customers_pct, basis, note.
tenure_time_honest(customers, cfg) -> cohort active and joined before 1 Jan 2026, tenure at 1 Jan in bands,
    churn Jan to Jun; rows for all plans and postpaid: plan_group, tenure_band, customers, leavers, rate_pct,
    low_pct, high_pct, basis.
"""
import calendar

import pandas as pd

from formosa.analysis.common import IN_SAMPLE, KNOWN, mask, r2, r4, rate_fields
from formosa.cleaning import rules
from formosa.cleaning.asof import tenure_at
from formosa.cleaning.tieouts import CHURN_MONTHS

MONTHLY_COLUMNS = ["plan_group", "month", "at_risk", "left", "rate_pct", "low_pct", "high_pct", "days_in_month",
                   "rate_per_30_days_pct", "basis", "source", "note"]
MIX_COLUMNS = ["row", "month_from", "month_to", "at_risk_from", "rate_from_pct", "share_from_pct", "at_risk_to",
               "rate_to_pct", "share_to_pct", "change_points", "within_group_points", "mix_points", "basis", "note"]
DRIVER_COLUMNS = ["driver", "level", "customers", "leavers", "rate_pct", "low_pct", "high_pct", "share_of_customers_pct",
                  "share_of_leavers_pct", "basis", "note"]
TENURE_COLUMNS = ["plan_group", "tenure_band", "customers", "leavers", "rate_pct", "low_pct", "high_pct", "basis", "note"]
PLAN_GROUPS = {"postpaid": ["postpaid_basic", "postpaid_premium"], "prepaid": ["prepaid"]}


def monthly_churn(customers: pd.DataFrame, plans, months=CHURN_MONTHS, label: str = "postpaid") -> pd.DataFrame:
    sel = customers[customers["plan_type"].isin(list(plans))]
    churn_month = sel["churn_date"].fillna("").astype(str).str[:7]
    churn_date = sel["churn_date"].fillna("").astype(str)
    joined = sel["join_month_est"].fillna("").astype(str)
    rows = []
    for month in months:
        first_day = month + "-01"
        at_risk = (joined != "") & (joined <= month) & ((churn_date == "") | (churn_date >= first_day))
        left = churn_month == month
        n, k = int(at_risk.sum()), int((left & at_risk).sum())
        year, mon = int(month[:4]), int(month[5:7])
        days = calendar.monthrange(year, mon)[1]
        rf = rate_fields(k, n)
        rate = 100.0 * k / n if n else float("nan")
        rows.append({"plan_group": label, "month": month, "at_risk": n, "left": k, "rate_pct": r4(rate),
                     "low_pct": rf["low_pct"], "high_pct": rf["high_pct"], "days_in_month": days,
                     "rate_per_30_days_pct": r4(rate * 30.0 / days), "basis": IN_SAMPLE,
                     "source": rules.client_answer(1),
                     "note": "left in the month / customers who had not left before the month began; a customer counts "
                             "from the estimated join month; plan_type is the latest value"
                             + ("; February has 28 days, so its rate per 30 days is close to the other months" if mon == 2 else "")})
    return pd.DataFrame(rows, columns=MONTHLY_COLUMNS)


def churn_mix_rate(customers: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    month_from, month_to = [str(m) for m in cfg["assumptions"]["churn_mix_months"]]
    groups = {}
    for name, plans in PLAN_GROUPS.items():
        table = monthly_churn(customers, plans, [month_from, month_to], name).set_index("month")
        groups[name] = table
    total_from = sum(int(groups[g].loc[month_from, "at_risk"]) for g in groups)
    total_to = sum(int(groups[g].loc[month_to, "at_risk"]) for g in groups)
    rows = []
    blended_from = blended_to = within = mix = 0.0
    for name, table in groups.items():
        n_from, n_to = int(table.loc[month_from, "at_risk"]), int(table.loc[month_to, "at_risk"])
        r_from = 100.0 * int(table.loc[month_from, "left"]) / n_from
        r_to = 100.0 * int(table.loc[month_to, "left"]) / n_to
        w_from, w_to = n_from / total_from, n_to / total_to
        w_part = w_from * (r_to - r_from)
        m_part = (w_to - w_from) * r_to
        blended_from += w_from * r_from
        blended_to += w_to * r_to
        within += w_part
        mix += m_part
        rows.append({"row": name, "month_from": month_from, "month_to": month_to, "at_risk_from": n_from,
                     "rate_from_pct": r4(r_from), "share_from_pct": r2(100 * w_from), "at_risk_to": n_to,
                     "rate_to_pct": r4(r_to), "share_to_pct": r2(100 * w_to), "change_points": r4(r_to - r_from),
                     "within_group_points": r4(w_part), "mix_points": r4(m_part), "basis": IN_SAMPLE,
                     "note": "within = share in %s x (rate change); mix = (share change) x rate in %s" % (month_from, month_to)})
    rows.append({"row": "postpaid plus prepaid", "month_from": month_from, "month_to": month_to, "at_risk_from": total_from,
                 "rate_from_pct": r4(blended_from), "share_from_pct": 100.0, "at_risk_to": total_to,
                 "rate_to_pct": r4(blended_to), "share_to_pct": 100.0, "change_points": r4(blended_to - blended_from),
                 "within_group_points": r4(within), "mix_points": r4(mix), "basis": IN_SAMPLE,
                 "note": "the two parts add up to the change in the blended rate (monthly churn by the client's definition)"})
    return pd.DataFrame(rows, columns=MIX_COLUMNS)


def _bands(values: pd.Series, bands) -> pd.Series:
    out = pd.Series("", index=values.index, dtype=object)
    for low, high in bands:
        label = "%d-%d months" % (low, high) if high < 999 else "%d+ months" % low
        out[(values >= low) & (values <= high)] = label
    return out


def _driver_rows(driver: str, levels: pd.Series, sel: pd.DataFrame, note: str, order=None) -> list:
    left = sel["churn_flag"].fillna(0).astype(int) == 1
    total_leavers = int(left.sum())
    rows = []
    keys = order if order is not None else sorted(levels.dropna().unique().tolist())
    for level in keys:
        m = levels == level
        n, k = int(m.sum()), int((m & left).sum())
        if n == 0:
            continue
        rf = rate_fields(k, n)
        rows.append({"driver": driver, "level": str(level), "customers": n, "leavers": k, **rf,
                     "share_of_customers_pct": r2(100.0 * n / len(sel)), "share_of_leavers_pct": r2(100.0 * k / total_leavers) if total_leavers else float("nan"),
                     "basis": IN_SAMPLE, "note": note})
    return rows


def churn_drivers(customers: pd.DataFrame, notes: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    post = customers[mask(customers["is_postpaid"])].copy()
    latest = "latest value on 1 Jul 2026 or the last day; all postpaid customers in the file"
    rows = []
    tiers = list(rules.DEVICE_TIERS) + [rules.UNKNOWN_LABEL]
    rows += _driver_rows("device_tier", post["device_tier"], post, latest, tiers)
    for plan in ("postpaid_basic", "postpaid_premium"):
        sub = post[post["plan_type"] == plan]
        rows += _driver_rows("device_tier within " + plan, sub["device_tier"], sub, latest, tiers)
    bands = cfg["assumptions"]["tenure_bands_months"]
    rows += _driver_rows("tenure band at the last day (biased)", _bands(post["tenure_months"].fillna(-1).astype(int), bands), post,
                         "tenure_months counts to the churn date for leavers, so short tenure looks riskier than it is",
                         [("%d-%d months" % (lo, hi)) if hi < 999 else "%d+ months" % lo for lo, hi in bands])
    rows += _driver_rows("region", post["region"], post, latest)
    bills = post["monthly_arpu_twd"].astype(float)
    quintile = pd.qcut(bills.rank(method="first"), 5, labels=["Q1 lowest", "Q2", "Q3", "Q4", "Q5 highest"]).astype(str)
    rows += _driver_rows("bill quintile", quintile, post, latest, ["Q1 lowest", "Q2", "Q3", "Q4", "Q5 highest"])
    unl = post["unlimited_data"].map({True: "unlimited", False: "allowance"}).fillna("unknown")
    rows += _driver_rows("data plan", unl, post, latest, ["allowance", "unlimited", "unknown"])
    dated = notes[notes["ticket_id"].notna()]
    with_note = post["sub_id"].isin(set(dated["sub_id"]))
    rows += _driver_rows("any support note (any date)", with_note.map({True: "has a note", False: "no note"}), post,
                         "notes Oct 2025 to Jun 2026, before or after leaving; association only", ["has a note", "no note"])
    cats = dated.groupby("sub_id")["category"].agg(lambda s: ";".join(sorted(set(v for v in s if v != ""))))
    for category in rules.TICKET_CATEGORIES:
        has = post["sub_id"].map(cats).fillna("").astype(str).map(lambda s: category in s.split(";"))
        sub = post[has]
        if len(sub):
            left = sub["churn_flag"].fillna(0).astype(int) == 1
            rf = rate_fields(int(left.sum()), len(sub))
            total_leavers = int((post["churn_flag"].fillna(0).astype(int) == 1).sum())
            rows.append({"driver": "agent category of any note", "level": category, "customers": len(sub), "leavers": int(left.sum()),
                         **rf, "share_of_customers_pct": r2(100.0 * len(sub) / len(post)),
                         "share_of_leavers_pct": r2(100.0 * int(left.sum()) / total_leavers), "basis": IN_SAMPLE,
                         "note": "customers with at least one note in this category (any date); a customer can appear in several categories"})
    return pd.DataFrame(rows, columns=DRIVER_COLUMNS)


def tenure_time_honest(customers: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    cutoff = cfg["assumptions"]["cutoffs"][0].isoformat()  # the first cutoff of the early-warning test
    tenure = tenure_at(customers, cutoff)
    churn = customers["churn_date"].fillna("").astype(str)
    cohort = tenure.notna() & (tenure >= 1) & ((churn == "") | (churn >= cutoff))
    bands = cfg["assumptions"]["tenure_bands_months"]
    labels = _bands(tenure.fillna(-1).astype(int), bands)
    rows = []
    for group, sel in (("all plans", cohort), ("postpaid", cohort & mask(customers["is_postpaid"]))):
        sub = customers[sel]
        sub_labels = labels[sel]
        left = sub["churn_flag"].fillna(0).astype(int) == 1
        for lo, hi in bands:
            label = ("%d-%d months" % (lo, hi)) if hi < 999 else "%d+ months" % lo
            m = sub_labels == label
            n, k = int(m.sum()), int((m & left).sum())
            rows.append({"plan_group": group, "tenure_band": label, "customers": n, "leavers": k, **rate_fields(k, n),
                         "basis": KNOWN, "note": "customers active and joined before %s; tenure at %s from the estimated join "
                                                 "month; churn Jan to Jun 2026" % (cutoff, cutoff)})
    return pd.DataFrame(rows, columns=TENURE_COLUMNS)
