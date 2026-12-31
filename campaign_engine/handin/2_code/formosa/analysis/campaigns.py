"""How past campaigns performed (step G): held-back groups first, then the campaign tool's credit.

held_back_rows(contacts, campaigns) -> the contact rows of the campaigns with a random held-back group.
holdout_balance(rows, customers) -> measure, treated, held_back, note, basis: plan mix, mean bill, mean tenure,
    rows not in the customer file.
campaign_lift(rows, customers, cfg) -> pooled treated against held-back conversion: pool_kind, pool,
    rows_treated, conv_treated, rows_held, conv_held, rate_treated_pct, rate_held_pct, lift_points, range_low,
    range_high, caused_share_pct, smallest_detectable_lift_points, within_noise, basis, note. Pools: all;
    window_complete; by offer; by objective; by channel; eligible customers for Plan upgrade and Data add-on;
    a sensitivity without the rows credited 31 to 45 days after contact.
campaign_halves(rows, cfg) -> the all-offers pool and Plan upgrade by contact half.
campaign_money(rows, campaigns, cfg) -> by objective, by offer and total: spend, credited revenue, caused revenue
    (treated rate minus held-back rate in the sample, times sent, times revenue per credited conversion), six-month
    profit at the margin, campaigns losing money credited and caused (indicative).
contact_harm(rows, customers, cfg) -> churn 0 to 89 days after a Jan to Apr 2026 contact, treated against held back.
targeting_waste(joined_contacts, campaigns, cfg) -> who the messages reached against who could take the offer.
late_credit(contacts) -> converted rows with a lag outside the 30-day rule: by objective and group.
"""
import pandas as pd

from formosa.analysis.common import CAUSED, CREDITED, IN_SAMPLE, mask, r2, r4, rate_fields, to_dt
from formosa.analysis.stats import newcomb_diff_ci, smallest_detectable_lift
from formosa.cleaning import rules

BALANCE_COLUMNS = ["measure", "treated", "held_back", "note", "basis"]
LIFT_COLUMNS = ["pool_kind", "pool", "rows_treated", "conv_treated", "rows_held", "conv_held", "rate_treated_pct",
                "rate_held_pct", "lift_points", "range_low", "range_high", "caused_share_pct",
                "smallest_detectable_lift_points", "within_noise", "basis", "note"]
HALVES_COLUMNS = ["pool", "half", "contact_months", "rows_treated", "conv_treated", "rows_held", "conv_held",
                  "rate_treated_pct", "rate_held_pct", "lift_points", "range_low", "range_high", "caused_share_pct",
                  "within_noise", "basis", "note"]
MONEY_COLUMNS = ["group_kind", "group", "campaigns", "spend_twd", "credited_revenue_twd", "caused_revenue_twd",
                 "credited_profit_6m_twd", "caused_profit_6m_twd", "campaigns_losing_credited", "campaigns_losing_caused",
                 "basis_credited", "basis_caused", "note"]
HARM_COLUMNS = ["objective", "group", "rows", "left_within_90_days", "rate_pct", "low_pct", "high_pct", "basis", "note"]
WASTE_COLUMNS = ["pool", "measure", "treated_rows_in_file", "rows_flagged", "share_pct", "rows_no_customer_record",
                 "basis", "note"]
LATE_COLUMNS = ["objective", "group", "rows", "lag_days_min", "lag_days_max", "in_held_back_campaigns", "note"]
TREATMENT, HOLDOUT = "treatment", "holdout"
LATE_MIN, LATE_MAX = 31, 45


def held_back_rows(contacts: pd.DataFrame, campaigns: pd.DataFrame) -> pd.DataFrame:
    ids = set(campaigns.loc[mask(campaigns["holdout_expected"]), "campaign_id"])
    return contacts[contacts["campaign_id"].isin(ids)].copy()


def with_customers(rows: pd.DataFrame, customers: pd.DataFrame, ctx, name: str) -> pd.DataFrame:
    """Left join of contact rows to the customer columns the campaign tables need, through ctx.merge."""
    cols = ["sub_id", "plan_type", "monthly_arpu_twd", "tenure_months", "unlimited_data", "is_family_or_business",
            "churn_date", "join_month_est", "is_postpaid"]
    return ctx.merge(rows, customers[cols], on="sub_id", how="left", validate="many_to_one", name=name)


def holdout_balance(rows: pd.DataFrame) -> pd.DataFrame:
    """`rows` already joined to customers (with_customers)."""
    t = rows[rows["group"] == TREATMENT]
    h = rows[rows["group"] == HOLDOUT]
    out = [{"measure": "rows", "treated": len(t), "held_back": len(h), "note": "contact rows in the %d held-back campaigns" % rows["campaign_id"].nunique(), "basis": CAUSED}]
    out.append({"measure": "rows not in the customer file", "treated": int((~mask(t["in_customer_file"])).sum()),
                "held_back": int((~mask(h["in_customer_file"])).sum()), "note": "former customers who left before 2026", "basis": CAUSED})
    for plan in rules.PLAN_TYPES:
        out.append({"measure": "share on %s, pct (customer in file)" % plan,
                    "treated": r2(100.0 * (t["plan_type"] == plan).sum() / mask(t["in_customer_file"]).sum()),
                    "held_back": r2(100.0 * (h["plan_type"] == plan).sum() / mask(h["in_customer_file"]).sum()),
                    "note": "latest plan", "basis": CAUSED})
    for col, label in (("monthly_arpu_twd", "mean monthly bill, NT$"), ("tenure_months", "mean tenure, months")):
        out.append({"measure": label, "treated": r2(t[col].astype(float).mean()), "held_back": r2(h[col].astype(float).mean()),
                    "note": "customer in file; latest values", "basis": CAUSED})
    for row in out:
        row["note"] += "; the groups were randomized, this only shows it"
    table = pd.DataFrame(out, columns=BALANCE_COLUMNS)
    for col in ("treated", "held_back"):
        table[col] = table[col].astype(object)
        table.loc[table["measure"].str.startswith("rows"), col] = table.loc[table["measure"].str.startswith("rows"), col].astype(int)
    return table


def _pool_row(kind: str, name: str, pool: pd.DataFrame, note: str = "", converted=None) -> dict:
    conv = pool["converted"].fillna(0).astype(int) if converted is None else converted
    t = pool["group"] == TREATMENT
    h = pool["group"] == HOLDOUT
    nt, kt = int(t.sum()), int(conv[t].sum())
    nh, kh = int(h.sum()), int(conv[h].sum())
    rt = 100.0 * kt / nt if nt else float("nan")
    rh = 100.0 * kh / nh if nh else float("nan")
    low, high = newcomb_diff_ci(kt, nt, kh, nh)
    return {"pool_kind": kind, "pool": name, "rows_treated": nt, "conv_treated": kt, "rows_held": nh, "conv_held": kh,
            "rate_treated_pct": r4(rt), "rate_held_pct": r4(rh), "lift_points": r4(rt - rh), "range_low": r4(low), "range_high": r4(high),
            "caused_share_pct": r2(100.0 * (1.0 - rh / rt)) if rt else float("nan"),
            "smallest_detectable_lift_points": r4(smallest_detectable_lift(kh / nh if nh else 0.0, nt, nh)),
            "within_noise": bool(low <= 0.0 <= high) if low == low else pd.NA, "basis": CAUSED, "note": note}


def eligible_masks(rows: pd.DataFrame) -> dict:
    """Eligibility for the two upsell offers, customer in file: Plan upgrade among current postpaid_basic; Data add-on among customers not on unlimited data (blank counts as not unlimited) who are not
    family or business."""
    in_file = mask(rows["in_customer_file"])
    plan_upgrade = in_file & (rows["offer_id"] == "plan_upgrade") & (rows["plan_type"] == "postpaid_basic")
    not_unlimited = ~mask(rows["unlimited_data"])
    data_add_on = in_file & (rows["offer_id"] == "data_add_on") & not_unlimited & ~mask(rows["is_family_or_business"])
    return {"Plan upgrade among eligible customers": plan_upgrade, "Data add-on among eligible customers": data_add_on}


def campaign_lift(rows: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """`rows` already joined to customers."""
    out = [_pool_row("all", "all held-back campaigns", rows, "every contact row of the %d campaigns with a random held-back group" % rows["campaign_id"].nunique())]
    out.append(_pool_row("all", "window complete only", rows[mask(rows["window_complete"])],
                         "rows contacted on or before 2026-05-31"))  # window_complete: the clean stage's flag (facts.tracking_window_days before data_through)
    for offer, sub in rows.groupby("offer_id", sort=True):
        out.append(_pool_row("offer", offer, sub))
    for objective, sub in rows.groupby("objective", sort=True):
        out.append(_pool_row("objective", objective, sub))
    for channel, sub in rows.groupby("channel", sort=True):
        out.append(_pool_row("channel", channel, sub))
    for name, sel in eligible_masks(rows).items():
        out.append(_pool_row("eligible", name, rows[sel], "exploratory subset from latest plan values; historical eligibility is unobserved"))
    late = late_mask(rows)
    conv = rows["converted"].fillna(0).astype(int).where(~late, 0)
    out.append(_pool_row("sensitivity", "all, without conversions credited 31 to 45 days after contact", rows,
                         "%d converted rows with conversion_lag_days 31 to 45 counted as not converted" % int(late.sum()), converted=conv))
    df = pd.DataFrame(out, columns=LIFT_COLUMNS)
    df["note"] = df["note"].where(df["note"] != "", "pooled over campaigns; per-campaign lift is noise (0 to 5 conversions each)")
    return df


def late_mask(contacts: pd.DataFrame) -> pd.Series:
    lag = contacts["conversion_lag_days"]
    return ((contacts["converted"].fillna(0).astype(int) == 1) & (contacts["attribution"] == "last_touch_30d")
            & (lag >= LATE_MIN).fillna(False) & (lag <= LATE_MAX).fillna(False))


def campaign_halves(rows: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    # the held-back period (facts.holdout_start, July 2025) split at the year end; the second half stops at the last month whose
    # 30-day tracking windows had closed by the data pull (facts.data_through), so the two halves are read on the same footing
    halves = {"Jul to Dec 2025": ("2025-07", "2025-12", False), "Jan to May 2026 (complete windows)": ("2026-01", "2026-05", True)}
    pools = {"all offers": pd.Series(True, index=rows.index), "Plan upgrade": rows["offer_id"] == "plan_upgrade"}
    out = []
    month = rows["contact_date"].astype(str).str[:7]
    for pool_name, pool_sel in pools.items():
        for half, (start, end, complete) in halves.items():
            sel = pool_sel & (month >= start) & (month <= end)
            if complete:
                sel &= mask(rows["window_complete"])
            row = _pool_row("half", pool_name, rows[sel])
            out.append({"pool": pool_name, "half": half, "contact_months": "%s to %s" % (start, end), **{k: row[k] for k in HALVES_COLUMNS if k in row},
                        "note": "each half's range is read on its own; the halves are shown to see whether the pattern holds later"})
    return pd.DataFrame(out, columns=HALVES_COLUMNS)


def campaign_money(rows: pd.DataFrame, campaigns: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    margin = float(cfg["facts"]["margin"]["value"])
    per = []
    camp = campaigns.set_index("campaign_id")
    for cid, sub in rows.groupby("campaign_id", sort=True):
        t = sub[sub["group"] == TREATMENT]
        h = sub[sub["group"] == HOLDOUT]
        rate_t = t["converted"].fillna(0).astype(float).mean() if len(t) else 0.0
        rate_h = h["converted"].fillna(0).astype(float).mean() if len(h) else 0.0
        sent = float(camp.loc[cid, "sent"]) if pd.notna(camp.loc[cid, "sent"]) else 0.0
        conversions = float(camp.loc[cid, "conversions"]) if pd.notna(camp.loc[cid, "conversions"]) else 0.0
        revenue = float(camp.loc[cid, "revenue_twd"])
        spend = float(camp.loc[cid, "spend_twd"])
        caused_conv = (rate_t - rate_h) * sent
        caused_rev = caused_conv * (revenue / conversions) if conversions else 0.0
        per.append({"campaign_id": cid, "objective": camp.loc[cid, "objective"], "offer_id": camp.loc[cid, "offer_id"],
                    "spend": spend, "credited": revenue, "caused": caused_rev,
                    "credited_profit": margin * revenue - spend, "caused_profit": margin * caused_rev - spend})
    per = pd.DataFrame(per)
    out = []

    def add(kind, name, sub):
        out.append({"group_kind": kind, "group": name, "campaigns": len(sub), "spend_twd": int(round(sub["spend"].sum())),
                    "credited_revenue_twd": int(round(sub["credited"].sum())), "caused_revenue_twd": int(round(sub["caused"].sum())),
                    "credited_profit_6m_twd": int(round(sub["credited_profit"].sum())), "caused_profit_6m_twd": int(round(sub["caused_profit"].sum())),
                    "campaigns_losing_credited": int((sub["credited_profit"] < 0).sum()), "campaigns_losing_caused": int((sub["caused_profit"] < 0).sum()),
                    "basis_credited": CREDITED, "basis_caused": CAUSED,
                    "note": "caused conversions = (treated rate minus held-back rate in the sample) x sent; caused revenue = caused "
                            "conversions x revenue per credited conversion; profit = %.0f%% margin x revenue minus spend; the per-campaign "
                            "losing counts are indicative only" % (100 * margin)})

    for objective, sub in per.groupby("objective", sort=True):
        add("objective", objective, sub)
    for offer, sub in per.groupby("offer_id", sort=True):
        add("offer", offer, sub)
    add("total", "all held-back campaigns", per)
    return pd.DataFrame(out, columns=MONEY_COLUMNS)


def contact_harm(rows: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    start, end = [d.isoformat() for d in cfg["assumptions"]["harm_contact_window"]]
    days = int(cfg["assumptions"]["harm_outcome_days"])
    contact = to_dt(rows["contact_date"])
    churn = to_dt(rows["churn_date"])
    sel = (mask(rows["in_customer_file"]) & (rows["contact_date"].astype(str) >= start) & (rows["contact_date"].astype(str) <= end)
           & (churn.isna() | (churn > contact)))
    sub = rows[sel].copy()
    gap = (churn[sel] - contact[sel]).dt.days
    sub["left90"] = ((gap >= 0) & (gap <= days - 1)).fillna(False).astype(bool)
    out = []
    for objective in ["all"] + sorted(sub["objective"].unique().tolist()):
        part = sub if objective == "all" else sub[sub["objective"] == objective]
        for group in (TREATMENT, HOLDOUT):
            g = part[part["group"] == group]
            n, k = len(g), int(g["left90"].sum())
            out.append({"objective": objective, "group": group, "rows": n, "left_within_90_days": k, **rate_fields(k, n),
                        "basis": CAUSED, "note": "rows contacted %s to %s, customer in file and not left before the contact; "
                                                  "churn_date 0 to %d days after the contact" % (start, end, days - 1)})
    return pd.DataFrame(out, columns=HARM_COLUMNS)


def targeting_waste(joined: pd.DataFrame, campaigns: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """`joined`: the contact rows already joined to the customers (with_customers); owned treated rows are used."""
    joined = joined[(joined["group"] == TREATMENT) & (joined["channel_type"] == "owned")]
    in_file = mask(joined["in_customer_file"])
    out = []

    def add(pool, measure, sel_pool, sel_flag, note):
        pool_rows = joined[sel_pool & in_file]
        no_record = int((sel_pool & ~in_file).sum())
        flagged = int((sel_flag & sel_pool & in_file).sum())
        out.append({"pool": pool, "measure": measure, "treated_rows_in_file": len(pool_rows), "rows_flagged": flagged,
                    "share_pct": r2(100.0 * flagged / len(pool_rows)) if len(pool_rows) else float("nan"),
                    "rows_no_customer_record": no_record, "basis": IN_SAMPLE, "note": note})

    pu = joined["offer_id"] == "plan_upgrade"
    converted = joined["converted"].fillna(0).astype(int) == 1
    could_not = pu & ~((joined["plan_type"] == "postpaid_basic") | converted)
    add("Plan upgrade", "reached customers who could not upgrade from basic", pu, could_not,
        "prepaid, family, business, or premium without a conversion (latest plan)")
    for plan in rules.PLAN_TYPES:
        add("Plan upgrade", "reached %s customers" % plan, pu, pu & (joined["plan_type"] == plan), "latest plan")
    add("Plan upgrade", "reached customers who converted", pu, pu & converted, "credited conversions")
    da = joined["offer_id"] == "data_add_on"
    add("Data add-on", "reached customers already on unlimited data", da, da & mask(joined["unlimited_data"]), "latest allowance")
    owned = pd.Series(True, index=joined.index)
    add("all owned campaigns", "reached family or business customers", owned, mask(joined["is_family_or_business"]),
        "family and business are not marketed to in the pilot")
    example = joined["campaign_id"].isin(set(campaigns.loc[campaigns["target_segment"] == rules.SEGMENT_EXAMPLE, "campaign_id"]))
    add('campaigns labelled "%s"' % rules.SEGMENT_EXAMPLE, "reached prepaid customers", example, example & (joined["plan_type"] == "prepaid"),
        "the audience label against who was reached")
    add('campaigns labelled "%s"' % rules.SEGMENT_EXAMPLE, "reached customers on other plans", example, example & (joined["plan_type"] != "prepaid") & in_file,
        "the audience label against who was reached")
    return pd.DataFrame(out, columns=WASTE_COLUMNS)


def late_credit(contacts: pd.DataFrame, campaigns: pd.DataFrame) -> pd.DataFrame:
    late = contacts[late_mask(contacts) & (contacts["channel_type"] == "owned")]
    held = set(campaigns.loc[mask(campaigns["holdout_expected"]), "campaign_id"])
    out = []
    for objective in ["all"] + sorted(late["objective"].unique().tolist()):
        part = late if objective == "all" else late[late["objective"] == objective]
        for group in ["all", TREATMENT, HOLDOUT]:
            g = part if group == "all" else part[part["group"] == group]
            if not len(g) and group != "all":
                continue
            out.append({"objective": objective, "group": group, "rows": len(g),
                        "lag_days_min": int(g["conversion_lag_days"].min()) if len(g) else pd.NA,
                        "lag_days_max": int(g["conversion_lag_days"].max()) if len(g) else pd.NA,
                        "in_held_back_campaigns": int(g["campaign_id"].isin(held).sum()),
                        "note": "converted rows with attribution last_touch_30d and conversion_lag_days %d to %d" % (LATE_MIN, LATE_MAX)})
    return pd.DataFrame(out, columns=LATE_COLUMNS)
