"""The pilot's cells and assignment (Part 6, step C): one row per campaign x stratum x arm, the balance of the sample
assignment with the sample-ratio test, exclusions and the suppression cost computed from audience overlaps.

pilot_campaigns(campaigns) -> the engine's campaign rows funded by the pilot with a customer audience (B1, B1M, B3).
pilot_cells(cells, campaigns, cfg) -> 06_pilot_cells.csv rows: campaign_id, stratum (call, message, win-back), who,
    channel, offer_id, eligibility (cell), arm, weight, selected and contacted at scale, sample counts, send window,
    first and last send, primary outcome and its window, basis.
retention_sizing(cfg, capacity, eligible_share, send_cost, offer_cost, creative, cap) -> the retention cells at scale
    for a call capacity (the 1,500-call sensitivity reuses the engine's arithmetic through engine/arms.py).
balance_sample(members, customers, cells, cfg) -> 06_balance_sample.csv rows: per campaign x cell x arm the sample
    counts, plan mix, mean bill, mean tenure, eligibility and leave-signal strength, plus one sample-ratio row per
    campaign x cell (chi-square of the assigned counts against the planned weights; p below the settings threshold
    would halt a readout). With about 50 sample customers per retention campaign the table shows the mechanics.
suppression_cost(members, campaigns, lift, campaigns_clean, cfg, register) -> rows pricing the sends Formosa would
    not make to pilot customers during the 90-day window, from the measured overlaps (never assumed).
"""
import pandas as pd
from scipy import stats as sp_stats

from formosa.analysis.common import CAUSED, TODAY, r2, r4
from formosa.engine import arms
from formosa.sizing import economics

CELL_COLUMNS = ["campaign_id", "stratum", "who", "channel", "offer_id", "eligibility", "arm", "weight", "selected", "contacted", "selected_sample", "contacted_sample",
                "send_window_days", "first_send", "last_send", "primary_outcome", "outcome_window", "basis"]
BALANCE_COLUMNS = ["campaign_id", "stratum", "eligibility", "arm", "row_kind", "customers_sample", "planned_share", "observed_share", "mean_bill_twd", "share_basic_pct",
                   "share_premium_pct", "mean_tenure_months", "share_eligible_pct", "share_decided_pct", "chi_square", "df", "p_value", "halts_readout", "basis", "note"]
SUPPRESSION_COLUMNS = ["campaign_type", "pilot_customers_sample", "overlap_sample", "overlap_at_scale", "value_per_contact_twd", "cost_twd", "basis", "note"]
STRATUM = {"Outbound Call": "call", "SMS": "message", "LINE": "message", "Email": "message", "App Push": "message"}
PRIMARY = {"retention": ("left Formosa (a cancellation record) between assignment and day 90, intention to treat", "assignment to pilot day 90 (2026-09-28)"),
           "winback": ("a returning contract within 30 days of the contact, intention to treat", "30 days after each send"),
           "upsell": ("Plan upgrade take-up within 30 days of the contact", "30 days after each send")}
PILOT = "pilot"


def pilot_campaigns(campaigns: pd.DataFrame) -> pd.DataFrame:
    sel = (campaigns["funding"] == PILOT) & (campaigns["audience_id"].fillna("").astype(str) != "")
    return campaigns[sel].copy()


def stratum_of(objective: str, channel: str) -> str:
    return "win-back" if objective == "winback" else STRATUM.get(channel, "message")


def pilot_cells(cells: pd.DataFrame, campaigns: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    camps = pilot_campaigns(campaigns).set_index("campaign_id")
    rows = []
    for _, c in cells[cells["campaign_id"].isin(camps.index)].iterrows():
        camp = camps.loc[c["campaign_id"]]
        outcome, window = PRIMARY[camp["objective"]]
        rows.append({"campaign_id": c["campaign_id"], "stratum": stratum_of(camp["objective"], camp["channel"]), "who": camp["who"], "channel": camp["channel"],
                     "offer_id": c["offer_id"], "eligibility": c["cell"], "arm": c["arm"], "weight": c["weight"], "selected": c["selected"], "contacted": c["contacted"],
                     "selected_sample": c["selected_sample"], "contacted_sample": c["contacted_sample"], "send_window_days": c["send_window_days"], "first_send": c["first_send"],
                     "last_send": c["last_send"], "primary_outcome": outcome, "outcome_window": window,
                     "basis": "counts at scale from the engine's sizing (05_campaigns.csv); sample counts drawn with stable_bucket(sub_id, campaign id and the run seed) inside each cell"})
    return pd.DataFrame(rows, columns=CELL_COLUMNS)


def retention_sizing(cfg: dict, capacity: float, eligible_share: float, send_cost: float, offer_cost: float, creative: float, cap: float, reach=None) -> dict:
    """Cells at scale and the reserved lines of a call-stratum retention campaign at a given call capacity (the engine's rule)."""
    weights = arms.weights_by_cell(cfg, "retention")
    c_share = arms.contacted_share(weights, eligible_share)
    offer_share = arms.arm_share(weights, eligible_share, arms.ELIGIBLE, "care_boost") / c_share
    reservation = send_cost + offer_cost * offer_share
    budget_limited = int((cap - creative - float(cfg["assumptions"]["our_fee_twd"])) // reservation)
    limits = [capacity, budget_limited] + ([float(reach) * c_share] if reach is not None else [])
    contacts = float(min(limits))
    selected = contacts / c_share
    cells = arms.cells_at_scale(selected, eligible_share, weights)
    boost = selected * arms.arm_share(weights, eligible_share, arms.ELIGIBLE, "care_boost")
    lines = {"sends": contacts * send_cost, "offers": boost * offer_cost, "creative": creative, "fee": float(cfg["assumptions"]["our_fee_twd"])}
    return {"contacts": contacts, "selected": selected, "cells": cells, "boost_arm": boost, "care_only": contacts - boost, "lines": lines, "total": sum(lines.values()),
            "contacted_share": c_share, "reservation_per_contact": reservation}


def balance_sample(members: pd.DataFrame, customers: pd.DataFrame, cells: pd.DataFrame, cfg: dict, merge=None) -> pd.DataFrame:
    assigned = members[members["campaign_id"].fillna("").astype(str) != ""].copy()
    assigned = assigned[assigned["campaign_id"].isin(set(cells["campaign_id"]))]
    cols = ["sub_id", "tenure_months"]
    joined = merge(assigned, customers[cols], on="sub_id", how="left", validate="many_to_one", name="pilot sample to customers") if merge is not None else assigned.merge(customers[cols], on="sub_id", how="left")
    joined["cell"] = joined["offer_eligible"].map(lambda e: arms.ELIGIBLE if str(e) == "True" or e is True else arms.NOT_ELIGIBLE)
    non_retention = joined["audience_id"].isin(["A3", "A2"])
    joined.loc[non_retention, "cell"] = arms.ALL
    threshold = float(cfg["pilot"]["sample_ratio_mismatch_p"])
    plan = {}
    for _, c in cells.iterrows():
        plan.setdefault((c["campaign_id"], c["eligibility"]), {})[c["arm"]] = float(c["weight"])
    rows = []
    for (cid, cell), sub in joined.groupby(["campaign_id", "cell"], sort=True):
        stratum = cells.loc[cells["campaign_id"] == cid, "stratum"].iloc[0]
        weights = plan.get((cid, cell), {})
        total_w = sum(weights.values()) or 1.0
        counts = sub["group_or_arm"].value_counts()
        n = int(len(sub))
        for arm in weights:
            arm_rows = sub[sub["group_or_arm"] == arm]
            bills = pd.to_numeric(arm_rows["monthly_arpu_twd"], errors="coerce")
            tenure = pd.to_numeric(arm_rows["tenure_months"], errors="coerce")
            rows.append({"campaign_id": cid, "stratum": stratum, "eligibility": cell, "arm": arm, "row_kind": "arm", "customers_sample": int(len(arm_rows)),
                         "planned_share": r4(weights[arm] / total_w), "observed_share": r4(len(arm_rows) / n) if n else float("nan"),
                         "mean_bill_twd": r2(bills.mean()) if len(arm_rows) else float("nan"),
                         "share_basic_pct": r2(100.0 * (arm_rows["plan_type"] == "postpaid_basic").mean()) if len(arm_rows) else float("nan"),
                         "share_premium_pct": r2(100.0 * (arm_rows["plan_type"] == "postpaid_premium").mean()) if len(arm_rows) else float("nan"),
                         "mean_tenure_months": r2(tenure.mean()) if len(arm_rows) else float("nan"),
                         "share_eligible_pct": r2(100.0 * (arm_rows["offer_eligible"].astype(str) == "True").mean()) if len(arm_rows) else float("nan"),
                         "share_decided_pct": r2(100.0 * (arm_rows["leave_signal"].astype(str) == "decided").mean()) if len(arm_rows) else float("nan"),
                         "chi_square": float("nan"), "df": pd.NA, "p_value": float("nan"), "halts_readout": pd.NA, "basis": TODAY,
                         "note": "the sample assignment (1 in 130); with about 50 customers per retention campaign this shows the mechanics, not proof; "
                                 "03_holdout_balance.csv is the evidence that Formosa's randomization balances"})
        observed = [int(counts.get(a, 0)) for a in weights]
        expected = [n * w / total_w for w in weights.values()]
        if n and len(weights) > 1 and all(e > 0 for e in expected):
            chi, p = sp_stats.chisquare(observed, expected)
            rows.append({"campaign_id": cid, "stratum": stratum, "eligibility": cell, "arm": "all arms", "row_kind": "sample-ratio test", "customers_sample": n,
                         "planned_share": 1.0, "observed_share": 1.0, "mean_bill_twd": float("nan"), "share_basic_pct": float("nan"), "share_premium_pct": float("nan"),
                         "mean_tenure_months": float("nan"), "share_eligible_pct": float("nan"), "share_decided_pct": float("nan"), "chi_square": r4(chi), "df": len(weights) - 1,
                         "p_value": r4(p), "halts_readout": bool(p < threshold), "basis": TODAY,
                         "note": "chi-square of the assigned counts %s against the planned weights %s; p below %s halts the readout until the assignment is checked (stop rule 2)"
                                 % (observed, [round(e, 1) for e in expected], threshold)})
    return pd.DataFrame(rows, columns=BALANCE_COLUMNS)


def suppression_cost(members: pd.DataFrame, campaigns: pd.DataFrame, lift: pd.DataFrame, campaigns_clean: pd.DataFrame, cfg: dict, register: pd.DataFrame) -> pd.DataFrame:
    """The sends Formosa would not make to pilot customers, priced at measured values from the audience overlaps."""
    ratio = int(cfg["facts"]["sample_ratio"]["value"])
    margin = float(cfg["facts"]["margin"]["value"])
    pilot = pilot_campaigns(campaigns)
    pilot_ids = set(members.loc[members["campaign_id"].isin(set(pilot["campaign_id"])), "sub_id"])
    reg = dict(zip(register["id"], pd.to_numeric(register["base"], errors="coerce")))
    rows = []
    # Plan upgrade (B2): its audience A2 excludes leave-flagged customers by rule, so the overlap is counted, not assumed
    a2 = set(members.loc[members["audience_id"] == "A2", "sub_id"])
    overlap = len(pilot_ids & a2)
    b2 = campaigns[campaigns["campaign_id"].str.startswith("B2")]
    value = float(b2.iloc[0]["per_contact_base_twd"]) if len(b2) else float("nan")
    rows.append({"campaign_type": "Plan upgrade to eligible basic customers (B2)", "pilot_customers_sample": len(pilot_ids), "overlap_sample": overlap, "overlap_at_scale": overlap * ratio,
                 "value_per_contact_twd": r4(value), "cost_twd": r2(overlap * ratio * value) if value == value else 0.0, "basis": CAUSED,
                 "note": "the one-offer rule already keeps leave-flagged customers out of A2 (05_conflicts.csv rule 1), so the overlap is %d; value per contact = B2's base (05_campaigns.csv)" % overlap})
    # broad roaming pushes and Data add-on sends: stopped on measured evidence, so no send is forgone; the measured value per contact is shown
    camp = campaigns_clean.copy()
    for offer_id, label in (("roaming_pass", "broad roaming pushes (stopped)"), ("data_add_on", "broad Data add-on sends (stopped)")):
        row = lift[(lift["pool_kind"] == "offer") & (lift["pool"] == offer_id)]
        sub = camp[(camp["offer_id"] == offer_id) & camp["holdout_expected"].astype(str).isin(["True"])]
        conv = pd.to_numeric(sub["conversions"], errors="coerce").sum()
        rev = pd.to_numeric(sub["revenue_twd"], errors="coerce").sum()
        per_conv = rev / conv if conv else float("nan")
        if len(row):
            r = row.iloc[0]
            send = float(reg.get("g2_send_cost_sms", float("nan")))
            value = economics.upsell_value_per_contact_twd(float(r["lift_points"]) / 100, per_conv, margin, float(r["rate_treated_pct"]) / 100,
                                                           float(cfg["offers"][offer_id]["cost_twd"]), send)
        else:
            value = float("nan")
        rows.append({"campaign_type": label, "pilot_customers_sample": len(pilot_ids), "overlap_sample": 0, "overlap_at_scale": 0, "value_per_contact_twd": r4(value), "cost_twd": 0.0,
                     "basis": CAUSED, "note": "stopped at once on the held-back evidence (Part 4), so no send is forgone; the measured value per contact by SMS is shown for the record "
                                              "(pooled lift x margin x credited revenue per conversion minus take-up x offer cost minus the send cost)"})
    rows.append({"campaign_type": "win-back customers (B3) in other campaigns", "pilot_customers_sample": len(pilot_ids), "overlap_sample": 0, "overlap_at_scale": 0,
                 "value_per_contact_twd": 0.0, "cost_twd": 0.0, "basis": CAUSED, "note": "former customers are in no retention or upsell audience; nothing is forgone"})
    total = float(sum(r["cost_twd"] for r in rows if r["cost_twd"] == r["cost_twd"]))
    rows.append({"campaign_type": "total suppression cost", "pilot_customers_sample": len(pilot_ids), "overlap_sample": int(sum(r["overlap_sample"] for r in rows)),
                 "overlap_at_scale": int(sum(r["overlap_at_scale"] for r in rows)), "value_per_contact_twd": float("nan"), "cost_twd": r2(total), "basis": CAUSED,
                 "note": "computed from the audience overlaps at measured values (client round 2: say what it costs); the broad renewal pushes outside campaigns.csv honour the same list (a stated assumption)"})
    return pd.DataFrame(rows, columns=SUPPRESSION_COLUMNS)
