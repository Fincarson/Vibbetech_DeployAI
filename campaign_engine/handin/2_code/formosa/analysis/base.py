"""The customer base on 1 Jul 2026 and the segment table (step D).

base_by_plan(customers, cfg) -> one row per plan plus "all": plan, active_sample, active_at_scale, scale_low,
    scale_high, share_of_active_pct, mean_bill_twd, monthly_bill_at_scale_twd, customers_all, left_jan_jun,
    churn_6m_pct, churn_low_pct, churn_high_pct, basis, source.
segments(customers, read_notes, cfg) -> one row per segment S01 to S20: segment_id, name, rule_plain, rule_code,
    as_of, basis, status, customers_sample, customers_at_scale, scale_low, scale_high, share_of_active_postpaid_pct,
    mean_bill_twd, monthly_bill_at_scale_twd, churn_rate_same_rule_pct, churn_rate_note, eligible_offers,
    reachable_SMS, reachable_LINE, reachable_Email, reachable_App_Push, reachable_Outbound_Call, notes_unknown, note.
segment_masks(customers, read_notes, cfg) -> {segment_id: boolean Series over customers} (used by checks and
    by the room-to-earn pools).
Postpaid segments count active postpaid customers unless the rule says otherwise. Notes-based segments use
labelled notes dated within audience_note_window_days before 1 Jul 2026 and stay "pending AI labels" until
labels exist.
"""
import datetime as dt

import pandas as pd

from formosa.analysis.common import IN_SAMPLE, PENDING, READY, TODAY, mask, r2, rate_fields, scale_fields
from formosa.cleaning import rules

BASE_COLUMNS = ["plan", "active_sample", "active_at_scale", "scale_low", "scale_high", "share_of_active_pct",
                "mean_bill_twd", "monthly_bill_at_scale_twd", "customers_all", "left_jan_jun", "churn_6m_pct",
                "churn_low_pct", "churn_high_pct", "basis", "source"]
CHANNELS = list(rules.OWNED_CHANNELS)
SEGMENT_COLUMNS = ["segment_id", "name", "rule_plain", "rule_code", "as_of", "basis", "status", "customers_sample",
                   "customers_at_scale", "scale_low", "scale_high", "share_of_active_postpaid_pct", "mean_bill_twd",
                   "monthly_bill_at_scale_twd", "churn_rate_same_rule_pct", "churn_rate_note", "eligible_offers",
                   ] + ["reachable_" + c.replace(" ", "_") for c in CHANNELS] + ["notes_unknown", "note"]
NOTES_BASED = ("S14", "S15", "S16", "S17", "S18", "S19", "S20")
UNRESOLVED_STATUSES = ("unknown", "invalid_output", "quote_not_found", "conflicting_outputs")


def _today(cfg) -> dt.date:
    return cfg["facts"]["today"]["value"]


def base_by_plan(customers: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    ratio = int(cfg["facts"]["sample_ratio"]["value"])
    active = mask(customers["active_on_2026_07_01"])
    left = customers["churn_flag"].fillna(0).astype(int) == 1
    n_active = int(active.sum())
    rows = []
    plans = list(rules.PLAN_TYPES) + ["all"]
    for plan in plans:
        sel = pd.Series(True, index=customers.index) if plan == "all" else customers["plan_type"] == plan
        a = int((active & sel).sum())
        bill = customers.loc[active & sel, "monthly_arpu_twd"].astype(float)
        row = {"plan": plan, "active_sample": a}
        sf = scale_fields(a, ratio)
        row["active_at_scale"], row["scale_low"], row["scale_high"] = sf["at_scale"], sf["scale_low"], sf["scale_high"]
        row["share_of_active_pct"] = r2(100.0 * a / n_active) if n_active else float("nan")
        row["mean_bill_twd"] = r2(bill.mean()) if len(bill) else float("nan")
        row["monthly_bill_at_scale_twd"] = int(round(float(bill.sum()) * ratio))
        row["customers_all"] = int(sel.sum())
        row["left_jan_jun"] = int((left & sel).sum())
        rf = rate_fields(int((left & sel).sum()), int(sel.sum()))
        row["churn_6m_pct"], row["churn_low_pct"], row["churn_high_pct"] = rf["rate_pct"], rf["low_pct"], rf["high_pct"]
        row["basis"] = TODAY + "; six-month churn is " + IN_SAMPLE
        row["source"] = rules.fact_sheet("random sample of about 1 in 130")
        rows.append(row)
    return pd.DataFrame(rows, columns=BASE_COLUMNS)


def _window_start(cfg) -> str:
    today = _today(cfg)
    days = int(cfg["assumptions"]["audience_note_window_days"])
    return (today - dt.timedelta(days=days)).isoformat()


def notes_in_window(read_notes: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    start = _window_start(cfg)
    end = cfg["facts"]["data_through"]["value"].isoformat()
    known = mask(read_notes["date_known"])
    return read_notes[known & (read_notes["date"] >= start) & (read_notes["date"] <= end)]


def segment_masks(customers: pd.DataFrame, read_notes: pd.DataFrame, cfg: dict) -> dict:
    """Boolean masks over `customers` for every segment, and the notes-window facts used for the note column."""
    active = mask(customers["active_on_2026_07_01"])
    postpaid = mask(customers["is_postpaid"]) & active
    basic = postpaid & (customers["plan_type"] == "postpaid_basic")
    premium = postpaid & (customers["plan_type"] == "postpaid_premium")
    low_tier = customers["device_tier"] == "low"
    unlimited = customers["unlimited_data"]
    tenure = customers["tenure_months"]
    window = notes_in_window(read_notes, cfg)
    labelled = window[window["status"] == "labelled"]
    subs_any = set(window["sub_id"])
    subs_cancel = set(window.loc[window["category"] == "cancel_inquiry", "sub_id"])

    def subs_with(frame, cond):
        return customers["sub_id"].isin(set(frame.loc[cond, "sub_id"]))

    reasons = labelled["reasons"].fillna("").astype(str)
    signal = labelled["leave_signal"].astype(str)

    def has(code):
        return pd.Series([code in s.split(";") for s in reasons], index=reasons.index, dtype=bool)
    masks = {
        "S01": active,
        "S02": postpaid,
        "S03": basic,
        "S04": premium,
        "S05": active & (customers["plan_type"] == "prepaid"),
        "S06": active & mask(customers["is_family_or_business"]),
        "S07": postpaid & customers["contract_status"].isin(["out_of_contract", "ends_within_4_months"]),
        "S08": premium & low_tier,
        "S09": postpaid & low_tier,
        "S10": postpaid & (tenure.fillna(999) <= 12),
        "S11": postpaid & (unlimited == False).fillna(False),  # noqa: E712 (nullable boolean: blank is not False)
        "S12": postpaid & customers["sub_id"].isin(subs_any),
        "S13": postpaid & customers["sub_id"].isin(subs_cancel),
        "S14": postpaid & subs_with(labelled, signal == "decided"),
        "S15": postpaid & subs_with(labelled, signal == "considering"),
        "S16": postpaid & subs_with(labelled, has("bill_problem")),
        "S17": postpaid & subs_with(labelled, has("more_data")) & (unlimited == False).fillna(False),  # noqa: E712
        "S18": postpaid & subs_with(labelled, has("travel")),
        "S19": postpaid & subs_with(labelled, has("network")),
        "S20": postpaid & subs_with(labelled, (has("price_value") | has("competitor")) & (signal == "none")),
    }
    facts = {
        "window_start": _window_start(cfg), "notes_in_window": int(len(window)),
        "labelled_in_window": int(len(labelled)),
        "unknown_in_window_postpaid": int((window["status"].isin(UNRESOLVED_STATUSES)
                                           & window["sub_id"].isin(set(customers.loc[postpaid, "sub_id"]))).sum()),
        "labels_exist": bool((read_notes["status"] == "labelled").any()),
    }
    return masks, facts


def _rules(cfg) -> dict:
    start = _window_start(cfg)
    days = int(cfg["assumptions"]["audience_note_window_days"])
    return {
        "S01": ("All active customers", "every customer still with Formosa on 1 Jul 2026",
                "active_on_2026_07_01", "", "all"),
        "S02": ("Active postpaid", "active customers on a postpaid_basic or postpaid_premium plan",
                "active & is_postpaid", "Data boost; Renewal discount; Plan upgrade; Data add-on; Roaming pass", "postpaid"),
        "S03": ("Postpaid basic", "active customers on postpaid_basic", "active & plan_type == 'postpaid_basic'",
                "Plan upgrade; Data boost; Data add-on; Roaming pass", "postpaid"),
        "S04": ("Postpaid premium", "active customers on postpaid_premium", "active & plan_type == 'postpaid_premium'",
                "Device credit; Data boost; Data add-on; Roaming pass", "postpaid"),
        "S05": ("Prepaid", "active prepaid customers (no contract, no approved retention offer)",
                "active & plan_type == 'prepaid'", "none approved for retention", "other"),
        "S06": ("Family and business (flag only)", "active family or business customers; flagged, not marketed to in the pilot",
                "active & is_family_or_business", "not in the pilot", "other"),
        "S07": ("Postpaid in the renewal window", "active postpaid customers out of contract (a blank contract end counts) "
                "or whose contract ends within four months", "active & is_postpaid & contract_status in ('out_of_contract', 'ends_within_4_months')",
                "Renewal discount", "postpaid"),
        "S08": ("Premium with a low-tier phone", "active postpaid_premium customers whose phone is in the low price tier",
                "active & plan_type == 'postpaid_premium' & device_tier == 'low'", "Device credit", "postpaid"),
        "S09": ("Postpaid with a low-tier phone", "active postpaid customers whose phone is in the low price tier (a risk marker, association only)",
                "active & is_postpaid & device_tier == 'low'", "Data boost; Renewal discount (if in the window)", "postpaid"),
        "S10": ("Postpaid in the first year", "active postpaid customers with 12 months of tenure or less",
                "active & is_postpaid & tenure_months <= 12", "Data boost", "postpaid"),
        "S11": ("Postpaid not on unlimited data", "active postpaid customers whose plan is not unlimited data (a known allowance)",
                "active & is_postpaid & unlimited_data == False", "Data boost; Data add-on", "postpaid"),
        "S12": ("Postpaid who contacted support recently", "active postpaid customers with a dated support note in the last %d days (from %s)" % (days, start),
                "active & is_postpaid & sub_id in notes[date >= '%s']" % start, "care contact first", "postpaid"),
        "S13": ("Postpaid tagged cancel_inquiry recently", "active postpaid customers whose agent chose the category cancel_inquiry in the last %d days (shown because the category misses most leave intent)" % days,
                "active & is_postpaid & sub_id in notes[date >= '%s' & category == 'cancel_inquiry']" % start, "care contact first", "postpaid"),
        "S14": ("Leave signal: decided", "active postpaid customers with a labelled note in the last %d days saying they have acted on leaving" % days,
                "active & is_postpaid & sub_id in labelled[leave_signal == 'decided']", "care call; Renewal discount if in the window", "postpaid"),
        "S15": ("Leave signal: considering", "active postpaid customers with a labelled note in the last %d days saying they might leave" % days,
                "active & is_postpaid & sub_id in labelled[leave_signal == 'considering']", "care call; Data boost; Renewal discount if in the window", "postpaid"),
        "S16": ("Bill problem", "active postpaid customers with a labelled note in the last %d days about a wrong or unexpected bill" % days,
                "active & is_postpaid & sub_id in labelled['bill_problem' in reasons]", "fix the bill first; no promotion", "postpaid"),
        "S17": ("Running out of data", "active postpaid customers not on unlimited data with a labelled note in the last %d days about needing more data" % days,
                "active & is_postpaid & unlimited_data == False & sub_id in labelled['more_data' in reasons]", "Data boost; Data add-on; Plan upgrade (basic)", "postpaid"),
        "S18": ("Travel", "active postpaid customers with a labelled note in the last %d days about travel or roaming" % days,
                "active & is_postpaid & sub_id in labelled['travel' in reasons]", "Roaming pass", "postpaid"),
        "S19": ("Network problem", "active postpaid customers with a labelled note in the last %d days about signal, coverage or slow data" % days,
                "active & is_postpaid & sub_id in labelled['network' in reasons]", "care contact; Device credit (premium)", "postpaid"),
        "S20": ("Price or competitor, no leave signal", "active postpaid customers with a labelled note in the last %d days about price or a rival, without a leave signal" % days,
                "active & is_postpaid & sub_id in labelled[('price_value' or 'competitor' in reasons) & leave_signal == 'none']", "Renewal discount if in the window; Plan upgrade (basic)", "postpaid"),
    }


def _same_rule_churn(segment_id: str, customers: pd.DataFrame) -> tuple:
    """Six-month churn among all customers matching the same column rule (in-sample), or (nan, reason)."""
    low_tier = customers["device_tier"] == "low"
    postpaid = mask(customers["is_postpaid"])
    rules_all = {
        "S01": pd.Series(True, index=customers.index),
        "S02": postpaid,
        "S03": customers["plan_type"] == "postpaid_basic",
        "S04": customers["plan_type"] == "postpaid_premium",
        "S05": customers["plan_type"] == "prepaid",
        "S06": mask(customers["is_family_or_business"]),
        "S08": (customers["plan_type"] == "postpaid_premium") & low_tier,
        "S09": postpaid & low_tier,
        "S10": postpaid & (customers["tenure_months"].fillna(999) <= 12),
        "S11": postpaid & (customers["unlimited_data"] == False).fillna(False),  # noqa: E712
    }
    if segment_id not in rules_all:
        reason = "contract status is only known as of 1 Jul 2026" if segment_id == "S07" else "rule uses dated notes; see the cutoff tests"
        return float("nan"), reason
    sel = rules_all[segment_id]
    left = customers["churn_flag"].fillna(0).astype(int) == 1
    note = "all customers matching the rule, churn Jan to Jun 2026 (latest values)"
    if segment_id == "S10":
        note += "; tenure_months counts to the last day, so leavers look younger (biased)"
    return r2(100.0 * int((left & sel).sum()) / int(sel.sum())) if sel.sum() else float("nan"), note


def segments(customers: pd.DataFrame, read_notes: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    ratio = int(cfg["facts"]["sample_ratio"]["value"])
    consent = cfg["facts"]["consent_share"]["value"]
    masks, facts = segment_masks(customers, read_notes, cfg)
    specs = _rules(cfg)
    n_postpaid = int(masks["S02"].sum())
    rows = []
    for sid in sorted(masks):
        name, plain, code, offers, kind = specs[sid]
        sel = masks[sid]
        n = int(sel.sum())
        bills = customers.loc[sel, "monthly_arpu_twd"].astype(float)
        notes_based = sid in NOTES_BASED
        status = (READY if facts["labels_exist"] else PENDING) if notes_based else READY
        row = {"segment_id": sid, "name": name, "rule_plain": plain, "rule_code": code,
               "as_of": _today(cfg).isoformat(), "basis": TODAY, "status": status,
               "customers_sample": n}
        sf = scale_fields(n, ratio)
        row["customers_at_scale"], row["scale_low"], row["scale_high"] = sf["at_scale"], sf["scale_low"], sf["scale_high"]
        row["share_of_active_postpaid_pct"] = r2(100.0 * n / n_postpaid) if kind == "postpaid" and n_postpaid else float("nan")
        row["mean_bill_twd"] = r2(bills.mean()) if n else float("nan")
        row["monthly_bill_at_scale_twd"] = int(round(float(bills.sum()) * ratio))
        if status == PENDING:
            for key in ("customers_sample", "customers_at_scale", "scale_low", "scale_high", "share_of_active_postpaid_pct",
                        "mean_bill_twd", "monthly_bill_at_scale_twd"):
                row[key] = pd.NA
        churn, churn_note = _same_rule_churn(sid, customers)
        row["churn_rate_same_rule_pct"] = churn
        row["churn_rate_note"] = churn_note if churn == churn else "blank: " + churn_note
        row["eligible_offers"] = offers
        for channel in CHANNELS:
            key = "reachable_" + channel.replace(" ", "_")
            row[key] = int(round(n * ratio * float(consent[channel]))) if kind == "postpaid" and status != PENDING else pd.NA
        row["notes_unknown"] = facts["unknown_in_window_postpaid"] if notes_based else pd.NA
        if notes_based and status == PENDING:
            row["note"] = "no saved AI labels yet; the count fills in when note_labels/outputs holds labels"
        elif notes_based:
            row["note"] = "from labelled notes dated %s or later; notes_unknown counts window notes of active postpaid customers still without a label" % facts["window_start"]
        elif sid == "S13":
            row["note"] = "shown to make the point that the agent category misses most leave intent"
        elif sid == "S07":
            row["note"] = "a blank contract end counts as out of contract (team assumption)"
        else:
            row["note"] = ""
        rows.append(row)
    return pd.DataFrame(rows, columns=SEGMENT_COLUMNS)
