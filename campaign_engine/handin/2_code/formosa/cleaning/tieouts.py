"""Tie-outs: raw to clean to fact sheet, each with an expected value, the actual value and a tolerance.

run_tieouts(raw, tables, cleaning_log, cfg) -> DataFrame: check, expected, actual, tolerance, pass, source, note.
postpaid_monthly_churn(customers, cfg) -> ({month: rate in percent}, mean percent), by the client's definition:
the customers who left that month divided by the postpaid customers who had not left before the month began;
a customer counts from their estimated join month. plan_type is the latest value and February has 28 days.
"""
import pandas as pd

from formosa.cleaning import rules

TIEOUT_COLUMNS = ["check", "expected", "actual", "tolerance", "pass", "source", "note"]
CHURN_MONTHS = ["2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06"]  # facts.churn_window_start to facts.data_through; churn_months(cfg) checks it


def churn_months(cfg: dict) -> list:
    """The months of the churn window (facts.churn_window_start to facts.data_through), as YYYY-MM."""
    start, end = cfg["facts"]["churn_window_start"]["value"], cfg["facts"]["data_through"]["value"]
    months, year, month = [], start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append("%04d-%02d" % (year, month))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def postpaid_monthly_churn(customers: pd.DataFrame, cfg: dict) -> tuple:
    if churn_months(cfg) != CHURN_MONTHS:
        raise ValueError("CHURN_MONTHS does not match the churn window in settings.toml")
    postpaid = customers[customers["is_postpaid"].fillna(False).astype(bool)]
    churn_month = postpaid["churn_date"].str[:7]
    joined = postpaid["join_month_est"]
    rates = {}
    for month in CHURN_MONTHS:
        first_day = month + "-01"
        at_risk = (joined != "") & (joined <= month) & ((postpaid["churn_date"] == "") | (postpaid["churn_date"] >= first_day))
        left = churn_month == month
        rates[month] = 100.0 * float(left.sum()) / float(at_risk.sum()) if at_risk.sum() else float("nan")
    mean = sum(rates.values()) / len(rates)
    return rates, mean


def _row(check, expected, actual, tolerance, source, note=""):
    try:
        ok = abs(float(actual) - float(expected)) <= float(tolerance)
    except (TypeError, ValueError):
        ok = str(actual) == str(expected)
    return {"check": check, "expected": expected, "actual": actual, "tolerance": tolerance, "pass": bool(ok),
            "source": source, "note": note}


def run_tieouts(raw: dict, tables: dict, cleaning_log, cfg: dict, facts: dict) -> pd.DataFrame:
    rows = []
    log = cleaning_log.to_frame()
    clean_names = {"subscribers": "customers", "support_tickets": "notes", "campaigns": "campaigns",
                   "campaign_copy": "copy", "campaign_contacts": "contacts"}
    for raw_name, clean_name in clean_names.items():
        removed = int(log.loc[(log["table"] == raw_name) & (log["action"] == "drop"), "rows_removed"].sum())
        clean_rows = int((tables[clean_name]["source"] == "case_pack").sum()) if clean_name == "notes" else len(tables[clean_name])
        rows.append(_row("rows: %s raw minus logged removals equals clean" % raw_name, len(raw[raw_name]) - removed,
                         clean_rows, 0, rules.CHECK_WE_RAN, "raw %d, removed %d" % (len(raw[raw_name]), removed)))

    ratio = int(cfg["facts"]["sample_ratio"]["value"])
    customers = tables["customers"]
    active = customers["active_on_2026_07_01"].fillna(False).astype(bool)
    postpaid = customers["is_postpaid"].fillna(False).astype(bool)
    rows.append(_row("scale: clean customers x %d equals the customers served" % ratio, int(cfg["facts"]["served_jan_jun"]["value"]),
                     len(customers) * ratio, 0, rules.fact_sheet("About 6.5 million customers were served from 1 January to 30 June 2026")))
    rows.append(_row("scale: active customers x %d (the base we size on)" % ratio, int(active.sum()) * ratio, int(active.sum()) * ratio,
                     0, rules.TEAM_ASSUMPTION, "%d active in the sample; no outside figure to tie to" % int(active.sum())))
    rows.append(_row("scale: active postpaid customers x %d" % ratio, int((active & postpaid).sum()) * ratio,
                     int((active & postpaid).sum()) * ratio, 0, rules.TEAM_ASSUMPTION,
                     "%d active postpaid in the sample; no outside figure to tie to" % int((active & postpaid).sum())))

    means = customers[active].groupby("plan_type")["monthly_arpu_twd"].mean()
    for plan, expected in cfg["facts"]["avg_bill_twd"]["value"].items():
        actual = round(float(means.get(plan, float("nan"))), 1)
        rows.append(_row("bill: mean active monthly bill, %s" % plan, int(expected), actual, 0.5,
                         rules.fact_sheet("Average monthly bill of active customers, from the customer file"),
                         "rounded to whole NT$ it equals the fact sheet"))

    rates, mean = postpaid_monthly_churn(customers, cfg)
    tol = float(cfg["assumptions"]["churn_tieout_tolerance_points"])
    claim = 100.0 * float(cfg["facts"]["client_postpaid_churn_claim"]["value"])
    rows.append(_row("churn: mean postpaid monthly churn Jan to Jun 2026, percent", claim, round(mean, 4), tol,
                     rules.client_answer(1), "monthly: " + "; ".join("%s %.2f" % (m, r) for m, r in rates.items())
                     + ". plan_type is the latest value; February has 28 days"))

    camps = tables["campaigns"]
    raw_spend = pd.to_numeric(raw["campaigns"]["spend_twd"].str.strip(), errors="coerce")
    raw_paid = raw["campaigns"]["channel_type"].str.strip() == "paid"
    rows.append(_row("totals: campaign spend_twd unchanged by cleaning", int(raw_spend.sum()), int(camps["spend_twd"].sum()), 0,
                     rules.CHECK_WE_RAN))
    rows.append(_row("totals: paid spend_twd unchanged by cleaning", int(raw_spend[raw_paid].sum()),
                     int(camps.loc[camps["channel_type"] == "paid", "spend_twd"].sum()), 0, rules.CHECK_WE_RAN))
    raw_groups = pd.Series([v.strip() for v in raw["campaign_contacts"]["group"].to_numpy(dtype=object)])
    dupes_by_group = facts.get("contacts.duplicates_by_group", {})
    for group in rules.GROUPS:
        raw_n = int((raw_groups == group).sum())
        removed = int(dupes_by_group.get(group, 0))
        rows.append(_row("totals: contacts in group %s after duplicate removal" % group, raw_n - removed,
                         int((tables["contacts"]["group"] == group).sum()), 0, rules.CHECK_WE_RAN,
                         "raw %d, exact duplicates %d" % (raw_n, removed)))
    return pd.DataFrame(rows, columns=TIEOUT_COLUMNS)
