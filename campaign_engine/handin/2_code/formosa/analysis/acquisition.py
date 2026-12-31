"""How acquisition performs (step I): paid channels, the trend, who the new lines are, win-back.

acquisition_channels(campaigns, cfg, caused_share_pct) -> per paid channel and total: channel, campaigns, spend_twd,
    new_lines, credited_revenue_twd, cost_per_line_twd, revenue_per_line_twd, roas, break_even_roas, profit_6m_twd,
    payback_months, campaigns_paying_back, basis, note; plus one text row with the owned caused-share hypothesis.
acquisition_trend(campaigns, cfg) -> per campaign month and channel (kind "month"): spend, lines, cost per line,
    ROAS, mature; and per year and channel (kind "year"): the median cost per line and ROAS per campaign.
new_line_mix(joined_contacts, cfg) -> paid new lines in the customer file by plan: lines, credited revenue per
    line (mean, median), the fact sheet average bill, six months of that bill at the margin.
winback(campaigns, lift_table) -> totals and by channel, plus the pooled Comeback offer lift.
"""
import pandas as pd

from formosa.analysis.common import CAMPAIGN_PERIOD, CAUSED, CREDITED, ESTIMATE, mask, r2, r4
from formosa.cleaning import rules

CHANNEL_COLUMNS = ["channel", "campaigns", "spend_twd", "new_lines", "credited_revenue_twd", "cost_per_line_twd",
                   "revenue_per_line_twd", "roas", "break_even_roas", "profit_6m_twd", "payback_months",
                   "campaigns_paying_back", "basis", "note"]
TREND_COLUMNS = ["kind", "period", "channel", "campaigns", "spend_twd", "new_lines", "cost_per_line_twd", "roas",
                 "mature", "basis", "note"]
MIX_COLUMNS = ["plan", "new_lines", "credited_revenue_per_line_mean_twd", "credited_revenue_per_line_median_twd",
               "fact_sheet_avg_bill_twd", "six_months_bill_at_margin_twd", "basis", "note"]
WINBACK_COLUMNS = ["channel", "campaigns", "spend_twd", "returns", "cost_per_return_twd", "credited_revenue_twd", "roas",
                   "lift_points", "range_low", "range_high", "basis", "note"]


def _paid(campaigns: pd.DataFrame) -> pd.DataFrame:
    return campaigns[campaigns["channel_type"] == "paid"].copy()


def acquisition_channels(campaigns: pd.DataFrame, cfg: dict, caused_share_pct: float) -> pd.DataFrame:
    margin = float(cfg["facts"]["margin"]["value"])
    months = int(cfg["facts"]["credit_months"]["value"])
    paid = _paid(campaigns)
    paid["pays_back"] = margin * paid["revenue_twd"].astype(float) >= paid["spend_twd"].astype(float)
    out = []
    for channel in list(rules.PAID_CHANNELS) + ["all paid"]:
        sub = paid if channel == "all paid" else paid[paid["channel"] == channel]
        spend = float(sub["spend_twd"].sum())
        lines = float(sub["conversions"].sum())
        revenue = float(sub["revenue_twd"].sum())
        cost_per_line = spend / lines if lines else float("nan")
        rev_per_line = revenue / lines if lines else float("nan")
        monthly_margin = rev_per_line / months * margin if lines else float("nan")
        out.append({"channel": channel, "campaigns": len(sub), "spend_twd": int(spend), "new_lines": int(lines),
                    "credited_revenue_twd": int(revenue), "cost_per_line_twd": r2(cost_per_line), "revenue_per_line_twd": r2(rev_per_line),
                    "roas": r4(revenue / spend) if spend else float("nan"), "break_even_roas": r4(1.0 / margin),
                    "profit_6m_twd": int(round(margin * revenue - spend)),
                    "payback_months": r2(cost_per_line / monthly_margin) if monthly_margin else float("nan"),
                    "campaigns_paying_back": int(sub["pays_back"].sum()), "basis": CREDITED + ", no control group",
                    "note": "campaigns %s; new lines = credited conversions; profit = margin x credited revenue minus spend; "
                            "payback = cost per line / (revenue per line / %d x margin)" % (CAMPAIGN_PERIOD, months)})
    out.append({"channel": "hypothesis", "campaigns": pd.NA, "spend_twd": pd.NA, "new_lines": pd.NA, "credited_revenue_twd": pd.NA,
                "cost_per_line_twd": float("nan"), "revenue_per_line_twd": float("nan"), "roas": float("nan"), "break_even_roas": float("nan"),
                "profit_6m_twd": pd.NA, "payback_months": float("nan"), "campaigns_paying_back": pd.NA, "basis": ESTIMATE,
                "note": "on the owned campaigns with held-back groups only about %.0f%% of credited conversions were caused, which suggests "
                        "credited acquisition overstates what paid campaigns caused; a hypothesis to test with a held-back region, not a "
                        "measurement" % caused_share_pct})
    return pd.DataFrame(out, columns=CHANNEL_COLUMNS)


def acquisition_trend(campaigns: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    immature_from = str(cfg["assumptions"]["immature_paid_from"])
    paid = _paid(campaigns)
    paid["cost_per_line"] = paid["spend_twd"].astype(float) / paid["conversions"].astype(float).replace(0, float("nan"))
    paid["roas"] = paid["revenue_twd"].astype(float) / paid["spend_twd"].astype(float)
    out = []
    for (month, channel), sub in paid.groupby(["month", "channel"], sort=True):
        spend, lines, revenue = float(sub["spend_twd"].sum()), float(sub["conversions"].sum()), float(sub["revenue_twd"].sum())
        mature = month < immature_from and not mask(sub["tracking_incomplete"]).any()
        out.append({"kind": "month", "period": month, "channel": channel, "campaigns": len(sub), "spend_twd": int(spend), "new_lines": int(lines),
                    "cost_per_line_twd": r2(spend / lines) if lines else float("nan"), "roas": r4(revenue / spend) if spend else float("nan"),
                    "mature": bool(mature), "basis": CREDITED, "note": "" if mature else "unfinished tracking window: cost per line is probably overstated"})
    for month, sub in paid.groupby("month", sort=True):
        spend, lines, revenue = float(sub["spend_twd"].sum()), float(sub["conversions"].sum()), float(sub["revenue_twd"].sum())
        mature = month < immature_from and not mask(sub["tracking_incomplete"]).any()
        out.append({"kind": "month", "period": month, "channel": "all paid", "campaigns": len(sub), "spend_twd": int(spend), "new_lines": int(lines),
                    "cost_per_line_twd": r2(spend / lines) if lines else float("nan"), "roas": r4(revenue / spend) if spend else float("nan"),
                    "mature": bool(mature), "basis": CREDITED, "note": "" if mature else "unfinished tracking window: cost per line is probably overstated"})
    # the 24 campaign months (facts.contacts_from to facts.data_through) as two twelve-month years, for the year-on-year rows
    years = {"Jul 2024 to Jun 2025": ("2024-07", "2025-06"), "Jul 2025 to Jun 2026": ("2025-07", "2026-06")}
    for label, (start, end) in years.items():
        part = paid[(paid["month"] >= start) & (paid["month"] <= end)]
        for channel in list(rules.PAID_CHANNELS) + ["all paid"]:
            sub = part if channel == "all paid" else part[part["channel"] == channel]
            out.append({"kind": "year", "period": label, "channel": channel, "campaigns": len(sub), "spend_twd": int(sub["spend_twd"].sum()),
                        "new_lines": int(sub["conversions"].sum()), "cost_per_line_twd": r2(sub["cost_per_line"].median()),
                        "roas": r4(sub["roas"].median()), "mature": bool(not mask(sub["tracking_incomplete"]).any()),
                        "basis": CREDITED, "note": "median per campaign (year on year)"})
    return pd.DataFrame(out, columns=TREND_COLUMNS)


def new_line_mix(joined: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """`joined`: contact rows already joined to the customers (plan_type present); paid rows are selected here."""
    margin = float(cfg["facts"]["margin"]["value"])
    months = int(cfg["facts"]["credit_months"]["value"])
    bills = cfg["facts"]["avg_bill_twd"]["value"]
    joined = joined[joined["channel_type"] == "paid"]
    out = []
    for plan in list(rules.PLAN_TYPES) + ["all in file", "not in the customer file"]:
        if plan == "all in file":
            sub = joined[mask(joined["in_customer_file"])]
        elif plan == "not in the customer file":
            sub = joined[~mask(joined["in_customer_file"])]
        else:
            sub = joined[joined["plan_type"] == plan]
        rev = sub["revenue_twd"].astype(float)
        bill = float(bills[plan]) if plan in bills else float("nan")
        out.append({"plan": plan, "new_lines": len(sub), "credited_revenue_per_line_mean_twd": r2(rev.mean()) if len(sub) else float("nan"),
                    "credited_revenue_per_line_median_twd": r2(rev.median()) if len(sub) else float("nan"),
                    "fact_sheet_avg_bill_twd": bill, "six_months_bill_at_margin_twd": r2(bill * months * margin) if bill == bill else float("nan"),
                    "basis": CREDITED + "; the bill column is " + ESTIMATE,
                    "note": "paid new lines in the sample (contact rows with attribution click_id or store_code); credited revenue per line "
                            "barely changes with the plan, while the fact sheet's bills differ four-fold"})
    return pd.DataFrame(out, columns=MIX_COLUMNS)


def winback(campaigns: pd.DataFrame, lift_table: pd.DataFrame) -> pd.DataFrame:
    wb = campaigns[campaigns["objective"] == "winback"]
    lift = lift_table[(lift_table["pool_kind"] == "offer") & (lift_table["pool"] == "comeback_offer")]
    lift_row = lift.iloc[0] if len(lift) else None
    out = []
    for channel in ["all win-back"] + sorted(wb["channel"].unique().tolist()):
        sub = wb if channel == "all win-back" else wb[wb["channel"] == channel]
        spend, returns, revenue = float(sub["spend_twd"].sum()), float(sub["conversions"].sum()), float(sub["revenue_twd"].sum())
        row = {"channel": channel, "campaigns": len(sub), "spend_twd": int(spend), "returns": int(returns),
               "cost_per_return_twd": r2(spend / returns) if returns else float("nan"), "credited_revenue_twd": int(revenue),
               "roas": r4(revenue / spend) if spend else float("nan"), "lift_points": float("nan"), "range_low": float("nan"),
               "range_high": float("nan"), "basis": CREDITED, "note": "campaigns.csv, whole base; returns = credited conversions"}
        if channel == "all win-back" and lift_row is not None:
            row.update({"lift_points": lift_row["lift_points"], "range_low": lift_row["range_low"], "range_high": lift_row["range_high"],
                        "basis": CREDITED + "; the lift columns are " + CAUSED,
                        "note": row["note"] + "; the lift is the pooled Comeback offer lift from the held-back campaigns (wide range)"})
        out.append(row)
    return pd.DataFrame(out, columns=WINBACK_COLUMNS)
