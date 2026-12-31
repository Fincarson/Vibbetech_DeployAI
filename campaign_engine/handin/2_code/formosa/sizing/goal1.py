"""Goal 1: keep postpaid customers whose notes say they may leave (a care call first, then the Data boost where it fits).

measure(reg, customers, read_notes, tables, cfg) adds the measured inputs to the register: the stock (today's
    audience S14 + S15), the monthly flow of newly flagged postpaid customers, the chance p that a flagged
    postpaid customer leaves without contact (three cutoffs and windows), the timing share tau, the kept-customer
    value V, the eligible shares, the contact costs and the scenario inputs from settings.
size(reg, cfg) -> dict of DataFrames read only from the register:
    table   04_goal1_retention.csv: scenario, arm, contacts_per_year, p, tau, nonpayment_share, p_eff, save_rate,
            value_kept_twd, offer_cost_twd, contact_cost_twd, eligible_share, value_per_contact_twd,
            break_even_save_rate_pct, annual_value_twd, retained_revenue_twd, horizon, measure, basis, note.
            Arms: care only; care plus Data boost; plan mix (care first, boost where it fits); Renewal discount
            (renewal window only); Device credit (premium only, V on the premium bill). Scenarios low, base, high,
            then one-change sensitivities around the base.
    break_evens  goal, item, scenario, break_even, unit, inputs, note.
    tornado      goal, input_id, input_name, low, base, high, value_at_low_twd, value_at_base_twd, value_at_high_twd,
                 swing_twd, rank, measure.
    scenarios    goal, scenario, inputs, annual_value_twd, horizon, measure, basis.
    headline     low, base, high (annual plan-mix value), the break-evens at base, the growth number.
Formulas (economics.py): p_eff = p x tau x (1 - nonpayment share); care only = p_eff x s x V - f; care plus boost
    = p_eff x s x (V - d) - f - (1 - p_eff) x d; break-even s_care* = f / (p_eff x V); s_boost* = [f + (1 - p_eff) x d]
    / [p_eff x (V - d)]; the boost beats care alone only when s_boost > [p_eff x s_care x V + (1 - p_eff) x d] /
    [p_eff x (V - d)]. Annual value = contacts a year x value per contacted customer (a run-rate of six-month credits).
"""
import pandas as pd

from formosa.analysis import warning
from formosa.analysis.base import segment_masks
from formosa.analysis.common import mask, r2, r4
from formosa.analysis.stats import poisson_scale_range, wilson_ci
from formosa.cleaning import rules
from formosa.sizing import economics
from formosa.sizing.register import CALL_CENTRE, CRM, ESTIMATE, FINANCE, MEASURED, TEAM, VIVIAN, fact_source

GOAL = "Goal 1: keep postpaid customers whose notes say they may leave"
PER_CONTACT = "per contacted customer"
PER_YEAR = "per year, a run-rate of six-month credits"
MARGIN, REVENUE = "margin net of costs", "revenue"
BASIS_EST = "estimated (sample x 130 or a model on measured inputs)"
BASIS_TEAM = "team assumption"
CARE, BOOST, MIX, RENEWAL, DEVICE = ("care only", "care plus Data boost", "plan mix (care first, boost where it fits)",
                                     "Renewal discount (renewal window only)", "Device credit (premium only)")
ARMS = [CARE, BOOST, MIX, RENEWAL, DEVICE]
SCENARIOS = {
    "low": {"g1_p": "low", "g1_s_care": "low", "g1_s_boost": "low", "g1_contact_cost": "high", "g1_nonpayment_share": "high",
            "g1_contacts_per_year": "low"},
    "base": {},
    "high": {"g1_p": "high", "g1_s_care": "high", "g1_s_boost": "high", "g1_contact_cost": "low", "g1_nonpayment_share": "low",
             "g1_contacts_per_year": "high"},
}
TORNADO_INPUTS = ["g1_p", "g1_s_care", "g1_s_boost", "g1_contact_cost", "g1_nonpayment_share", "g1_tau", "g1_kept_value_twd",
                  "g1_contacts_per_year"]
TABLE_COLUMNS = ["scenario", "arm", "contacts_per_year", "p", "tau", "nonpayment_share", "p_eff", "save_rate", "value_kept_twd",
                 "offer_cost_twd", "contact_cost_twd", "eligible_share", "value_per_contact_twd", "break_even_save_rate_pct",
                 "annual_value_twd", "retained_revenue_twd", "horizon", "measure", "basis", "note"]
BREAK_EVEN_COLUMNS = ["goal", "item", "scenario", "break_even", "unit", "inputs", "note"]
TORNADO_COLUMNS = ["goal", "input_id", "input_name", "low", "base", "high", "value_at_low_twd", "value_at_base_twd",
                   "value_at_high_twd", "swing_twd", "rank", "measure"]
SCENARIO_COLUMNS = ["goal", "scenario", "inputs", "annual_value_twd", "horizon", "measure", "basis"]
LEAVE_ANY = ("decided", "considering")
FILE = "04_goal1_retention.csv"


def _div(a, b) -> float:
    try:
        return float(a) / float(b) if float(b) else float("nan")
    except (TypeError, ValueError):
        return float("nan")


def _share_range(k, n) -> tuple:
    low, high = wilson_ci(k, n)
    return _div(low, 100), _div(high, 100)


# ---------------------------------------------------------------- measured inputs

def measure(reg, customers: pd.DataFrame, read_notes: pd.DataFrame, tables: dict, cfg: dict) -> dict:
    """Add Goal 1's measured inputs to the register; returns the counts behind them (for checks and tests)."""
    sizing = cfg["sizing"]
    ratio = float(reg.base("sample_ratio"))
    margin = float(reg.base("margin"))
    months = float(reg.base("credit_months"))
    masks, facts = segment_masks(customers, read_notes, cfg)
    postpaid = mask(customers["is_postpaid"]) & mask(customers["active_on_2026_07_01"])
    counts = {"labels_exist": bool(facts["labels_exist"])}
    where = FILE + "; 04_break_evens.csv; 04_tornado.csv"

    # stock: today's audience, active postpaid with a labelled leave note in the window (S14 decided, S15 considering)
    stock = masks["S14"] | masks["S15"]
    n_stock = int(stock.sum())
    bills = customers.loc[stock, "monthly_arpu_twd"].astype(float)
    mean_bill = r2(bills.mean()) if n_stock else float("nan")  # rounded once here, so V and the workbook agree
    unlimited = int((stock & mask(customers["unlimited_data"])).sum())
    bill_problem = int((stock & masks["S16"]).sum())
    not_unlimited = (customers["unlimited_data"] == False).fillna(False)  # noqa: E712 (nullable boolean: blank is not False)
    eligible = int((stock & not_unlimited & ~masks["S16"]).sum())
    renewal = int((stock & masks["S07"]).sum())
    premium = int((stock & masks["S04"]).sum())
    counts.update({"stock": n_stock, "decided": int(masks["S14"].sum()), "considering": int(masks["S15"].sum()), "unlimited": unlimited,
                   "bill_problem": bill_problem, "boost_eligible": eligible, "renewal_window": renewal, "premium": premium})
    p_low, p_high = poisson_scale_range(n_stock, 1)
    reg.add("g1_stock_sample", "today's audience: active postpaid customers with a labelled leave note in the last 90 days (S14 + S15), sample",
            n_stock, low=r2(p_low), high=r2(p_high), unit="customers (exact Poisson 95% range)", kind=MEASURED, source=rules.CHECK_WE_RAN,
            where_used="03_segments.csv; " + FILE, who_could_confirm=CRM, what_would_change_it="new notes (the audience refreshes daily)")
    reg.add("g1_stock_at_scale", "today's audience at scale (sample x 130)", n_stock * ratio, low=r2(p_low * ratio), high=r2(p_high * ratio),
            unit="customers", kind=ESTIMATE, source=rules.CHECK_WE_RAN, where_used=FILE + " (the pilot's first wave; never added to the flow)",
            who_could_confirm=CRM, what_would_change_it="the sample ratio; new notes")
    reg.add("g1_stock_decided", "of the stock, customers whose note says they have acted on leaving (S14)", counts["decided"], unit="customers",
            kind=MEASURED, source=rules.CHECK_WE_RAN, where_used="03_segments.csv", who_could_confirm=CRM, what_would_change_it="new notes")
    reg.add("g1_stock_considering", "of the stock, customers whose note says they might leave (S15)", counts["considering"], unit="customers",
            kind=MEASURED, source=rules.CHECK_WE_RAN, where_used="03_segments.csv", who_could_confirm=CRM, what_would_change_it="new notes")
    reg.add("g1_stock_mean_bill", "mean monthly bill of the stock", r2(mean_bill), unit="NT$ per month", kind=MEASURED, source=rules.CHECK_WE_RAN,
            where_used="kept-customer value V; retained revenue", who_could_confirm=FINANCE, what_would_change_it="the bills of the customers actually flagged")
    reg.add("g1_stock_unlimited", "of the stock, customers already on unlimited data (no use for the Data boost)", unlimited, unit="customers",
            kind=MEASURED, source=rules.CHECK_WE_RAN, where_used="boost-eligible share", who_could_confirm=CRM, what_would_change_it="plan changes")
    reg.add("g1_stock_bill_problem", "of the stock, customers with a bill-problem note in the window (care only, no promotion)", bill_problem,
            unit="customers", kind=MEASURED, source=rules.CHECK_WE_RAN, where_used="boost-eligible share", who_could_confirm=CRM, what_would_change_it="new notes")
    lo, hi = _share_range(eligible, n_stock)
    reg.add("g1_boost_eligible_share", "share of contacted customers who get the Data boost after the care call (not unlimited, no bill problem)",
            _div(eligible, n_stock), low=lo, high=hi, unit="share (Wilson 95% range)", kind=MEASURED, source=rules.CHECK_WE_RAN,
            where_used=FILE + " (plan mix)", who_could_confirm=CRM, what_would_change_it="the plan mix and the notes of the customers flagged")
    lo, hi = _share_range(renewal, n_stock)
    reg.add("g1_renewal_window_share", "share of the stock in the renewal window (out of contract or within four months of the end)",
            _div(renewal, n_stock), low=lo, high=hi, unit="share (Wilson 95% range)", kind=MEASURED, source=rules.CHECK_WE_RAN,
            where_used=FILE + " (Renewal discount arm)", who_could_confirm=CRM, what_would_change_it="contract ends are latest values; a blank counts as out of contract")
    lo, hi = _share_range(premium, n_stock)
    reg.add("g1_premium_share", "share of the stock on postpaid_premium (Device credit is premium only)", _div(premium, n_stock), low=lo, high=hi,
            unit="share (Wilson 95% range)", kind=MEASURED, source=rules.CHECK_WE_RAN, where_used=FILE + " (Device credit arm)", who_could_confirm=CRM,
            what_would_change_it="plan changes")

    # flow: postpaid customers whose first labelled leave note falls in the month and who had not left before the note
    labelled = read_notes[(read_notes["status"] == "labelled") & read_notes["leave_signal"].isin(LEAVE_ANY) & mask(read_notes["date_known"])]
    first = labelled.groupby("sub_id")["date"].min() if len(labelled) else pd.Series([], dtype=object)
    cust = customers.set_index("sub_id")
    is_post = cust["is_postpaid"].reindex(first.index).fillna(False).astype(bool)
    churn = cust["churn_date"].reindex(first.index).fillna("").astype(str)
    keep = is_post & ((churn == "") | (churn >= first.astype(str)))
    start, end = sizing["flow_months"]
    month_list = [str(m) for m in pd.period_range(start, end, freq="M")]
    by_month = first[keep].astype(str).str[: len(start)].value_counts().reindex(month_list).fillna(0).astype(int)
    flow_mean = float(by_month.mean()) if len(by_month) else float("nan")
    counts["flow_by_month"] = {m: int(v) for m, v in by_month.items()}
    for month, n in by_month.items():
        reg.add("g1_flow_" + month.replace("-", "_"), "postpaid customers newly flagged by a first leave note in %s, sample" % month, int(n),
                unit="customers", kind=MEASURED, source=rules.CHECK_WE_RAN, where_used="monthly flow", who_could_confirm=CRM,
                what_would_change_it="the share of leavers who contact support before leaving")
    reg.add("g1_flow_per_month_sample", "mean monthly flow of newly flagged postpaid customers, sample (%s to %s)" % (start, end), r2(flow_mean),
            low=int(by_month.min()) if len(by_month) else float("nan"), high=int(by_month.max()) if len(by_month) else float("nan"),
            unit="customers per month (range: lowest and highest month)", kind=MEASURED, source=rules.CHECK_WE_RAN, where_used="contacts per year (high)",
            who_could_confirm=CRM, what_would_change_it="seasonality beyond the six months in the data; plan is the 1 Jul value")
    flow_year = flow_mean * ratio * 12
    reg.add("g1_flow_per_year_at_scale", "newly flagged postpaid customers a year at scale (mean monthly flow x 130 x 12)", r2(flow_year),
            low=r2(float(by_month.min()) * ratio * 12) if len(by_month) else float("nan"), high=r2(float(by_month.max()) * ratio * 12) if len(by_month) else float("nan"),
            unit="customers per year", kind=ESTIMATE, source=rules.CHECK_WE_RAN, where_used="contacts per year (high); never added to the stock",
            who_could_confirm=CRM, what_would_change_it="the note flow; the sample ratio")
    consent_call = float(reg.base("consent_outbound_call"))
    reg.add("g1_flow_with_call_consent", "newly flagged postpaid customers a year who may be called (x call consent)", r2(flow_year * consent_call),
            unit="customers per year", kind=ESTIMATE, source=rules.CHECK_WE_RAN, where_used="contacts per year (high)", who_could_confirm=CALL_CENTRE,
            what_would_change_it="the do-not-call list; full-scale call capacity (not in the fact sheet)")

    # p: the chance a flagged postpaid customer leaves without contact (postpaid cohort at a cutoff, labelled leave note before it)
    flag_fn = warning.FLAGS["ai_leave_any"][0]
    p_values, p_counts = {}, {}
    for end_name in ("low", "base", "high"):
        cutoff = pd.Timestamp(sizing["p_cutoffs"][end_name]).strftime("%Y-%m-%d")
        window = int(sizing["p_windows_days"][end_name])
        cohort, tenure = warning.cohort_at(customers, cutoff)
        post = mask(cohort["is_postpaid"])
        cohort, tenure = cohort[post], tenure[post]
        before, _ = warning.notes_before(read_notes, cutoff)
        in_cohort = before[before["sub_id"].isin(set(cohort["sub_id"]))]
        flag = flag_fn(cohort, in_cohort, tenure).fillna(False).astype(bool)
        left, window_end = warning.outcome_in_window(cohort, cutoff, window)
        n, k = int(flag.sum()), int((flag & left).sum())
        un_n, un_k = int((~flag).sum()), int((~flag & left).sum())
        p_values[end_name] = _div(k, n)
        p_counts[end_name] = {"cutoff": cutoff, "window_days": window, "window_end": window_end, "flagged": n, "flagged_leavers": k,
                              "unflagged": un_n, "unflagged_leavers": un_k, "cohort": int(len(cohort))}
    counts["p"] = p_counts
    reg.add("g1_p", "chance a flagged postpaid customer leaves without contact (low: cutoff %s, %d days; base: %s, %d days; high: %s, %d days)"
            % (p_counts["low"]["cutoff"], p_counts["low"]["window_days"], p_counts["base"]["cutoff"], p_counts["base"]["window_days"],
               p_counts["high"]["cutoff"], p_counts["high"]["window_days"]),
            p_values["base"], low=p_values["low"], high=p_values["high"], unit="share of flagged customers", kind=MEASURED,
            source=rules.CHECK_WE_RAN, where_used=where, who_could_confirm=VIVIAN,
            what_would_change_it="the cutoff and window; the plan is the 1 Jul value (postpaid-to-postpaid changes do not move a customer in or out)")
    for end_name in ("low", "base", "high"):
        c = p_counts[end_name]
        reg.add("g1_p_%s_flagged" % end_name, "flagged postpaid customers in the cohort at %s" % c["cutoff"], c["flagged"], unit="customers", kind=MEASURED,
                source=rules.CHECK_WE_RAN, where_used="p (%s)" % end_name, who_could_confirm=VIVIAN, what_would_change_it="the cutoff")
        reg.add("g1_p_%s_leavers" % end_name, "of them, left within %d days of %s" % (c["window_days"], c["cutoff"]), c["flagged_leavers"], unit="customers",
                kind=MEASURED, source=rules.CHECK_WE_RAN, where_used="p (%s)" % end_name, who_could_confirm=VIVIAN, what_would_change_it="the window")
    base_c = p_counts["base"]
    lo, hi = _share_range(base_c["unflagged_leavers"], base_c["unflagged"])
    reg.add("g1_p_unflagged_base", "churn of unflagged postpaid customers in the same cohort and window (base cutoff)",
            r4(_div(base_c["unflagged_leavers"], base_c["unflagged"])), low=r4(lo), high=r4(hi), unit="share (Wilson 95% range)", kind=MEASURED,
            source=rules.CHECK_WE_RAN, where_used="context for p; not in a formula", who_could_confirm=VIVIAN, what_would_change_it="the cutoff and window")

    # tau: share of postpaid leavers whose first leave note came at least lead_time_min_days before leaving
    min_days = int(sizing["lead_time_min_days"])
    days = warning.lead_days(customers[mask(customers["is_postpaid"])], read_notes)
    n_days, k_days = int(len(days)), int((days >= min_days).sum()) if len(days) else 0
    counts["tau"] = {"leavers": n_days, "in_time": k_days, "min_days": min_days}
    lo, hi = _share_range(k_days, n_days)
    reg.add("g1_tau", "timing share: postpaid leavers whose first leave note came %d or more days before leaving (a weekly list plus up to seven days to call)" % min_days,
            _div(k_days, n_days), low=lo, high=hi, unit="share (Wilson 95% range)", kind=MEASURED, source=rules.CHECK_WE_RAN,
            where_used=where, who_could_confirm=CALL_CENTRE, what_would_change_it="how fast the call list is worked (lead_time_min_days)")

    # V: the margin on finance's credit for one kept customer, a maximum (a saved customer who leaves inside the credit stops earning)
    survival_low = float(sizing["survival_months_if_saved_low"])
    v_base = economics.kept_customer_value_twd(mean_bill, months, margin)
    v_low = economics.kept_customer_value_twd(mean_bill, months, margin, survival_months=survival_low)
    reg.add("g1_survival_months_low", "months a saved customer stays inside the credit in the survival sensitivity", survival_low, low=survival_low, high=months,
            unit="months", kind=TEAM, source=rules.TEAM_ASSUMPTION, where_used="V (low)", who_could_confirm=FINANCE,
            what_would_change_it="measured survival of saved customers in the pilot")
    reg.add("g1_kept_value_twd", "value of a kept customer V: mean bill of the stock x credit months x margin (low: stays %d of %d months)" % (int(survival_low), int(months)),
            v_base, low=v_low, high=v_base, unit="NT$ per kept customer", kind=ESTIMATE, source=rules.CHECK_WE_RAN, where_used=where,
            who_could_confirm=FINANCE, what_would_change_it="the bill of the flagged customers; survival after the save; the credit months")
    for plan in ("postpaid_basic", "postpaid_premium"):
        bill = float(reg.base("bill_" + plan))
        reg.add("g1_kept_value_%s_twd" % plan, "V on the fact-sheet %s bill" % plan, r2(economics.kept_customer_value_twd(bill, months, margin)),
                unit="NT$ per kept customer", kind=ESTIMATE, source=fact_source(cfg, "avg_bill_twd"), where_used=FILE + " (sensitivity; Device credit arm)",
                who_could_confirm=FINANCE, what_would_change_it="the bills of the customers reached")
    seg = tables["segments"].set_index("segment_id")
    bill_all = float(seg.loc["S02", "mean_bill_twd"])
    reg.add("g1_bill_all_postpaid", "mean monthly bill of all active postpaid customers (S02)", r2(bill_all), unit="NT$ per month", kind=MEASURED,
            source=rules.CHECK_WE_RAN, where_used="03_segments.csv; " + FILE + " (sensitivity)", who_could_confirm=FINANCE, what_would_change_it="the base")
    reg.add("g1_kept_value_all_postpaid_twd", "V on the mean active postpaid bill", r2(economics.kept_customer_value_twd(bill_all, months, margin)),
            unit="NT$ per kept customer", kind=ESTIMATE, source=rules.CHECK_WE_RAN, where_used=FILE + " (sensitivity)", who_could_confirm=FINANCE,
            what_would_change_it="the base")

    # contact cost: both call costs from the Part 2 fit (03_room_to_earn.csv)
    room = tables["room_to_earn"].iloc[0]
    past = float(room["send_cost_Outbound_Call_past"])
    answered = float(room["send_cost_Outbound_Call_if_answered_converses"])
    reg.add("g1_contact_cost", "cost of a care call per dialled customer (base and low: if every answered call becomes a conversation; high case of value: the past conversation share)",
            answered, low=min(past, answered), high=max(past, answered), unit="NT$ per call", kind=MEASURED, source=rules.CHECK_WE_RAN,
            where_used="03_room_to_earn.csv; " + where, who_could_confirm=CALL_CENTRE, what_would_change_it="the call centre's own cost per connected call")

    # scenario inputs from settings (team assumptions)
    s_care = [float(v) for v in sizing["care_only_save_rate_scenarios"]]
    s_boost = [float(v) for v in cfg["assumptions"]["save_rate_scenarios"]]
    nonpay = [float(v) for v in cfg["assumptions"]["nonpayment_share_scenarios"]]
    reg.add("g1_s_care", "save rate of a care call alone: share of would-be leavers kept (unknown; scenarios)", s_care[1], low=s_care[0], high=s_care[len(s_care) - 1],
            unit="share of would-be leavers", kind=TEAM, source=rules.TEAM_ASSUMPTION, where_used=where, who_could_confirm=VIVIAN,
            what_would_change_it="the pilot's care-only arm against its held-back group")
    reg.add("g1_s_boost", "save rate of a care call plus the Data boost: share of would-be leavers kept (unknown; scenarios)", s_boost[1], low=s_boost[0],
            high=s_boost[len(s_boost) - 1], unit="share of would-be leavers", kind=TEAM, source=rules.TEAM_ASSUMPTION, where_used=where, who_could_confirm=VIVIAN,
            what_would_change_it="the pilot's care-plus-boost arm against its held-back group")
    reg.add("g1_nonpayment_share", "share of flagged leavers who leave for non-payment (not split in the data; a care call cannot keep them)", nonpay[0],
            low=min(nonpay), high=max(nonpay), unit="share of leavers", kind=TEAM, source=rules.client_answer(1), where_used=where, who_could_confirm=FINANCE,
            what_would_change_it="a split of churn by reason from billing")
    cap_year = float(reg.base("call_cap_per_month")) * 12
    reg.add("g1_contacts_per_year", "care calls a year (low and base: the pilot's call cap x 12; high: every newly flagged postpaid customer who may be called)",
            cap_year, low=cap_year, high=max(cap_year, r2(flow_year * consent_call)) if flow_year == flow_year else cap_year, unit="customers per year", kind=TEAM,
            source=fact_source(cfg, "call_cap_per_month"),
            where_used=where, who_could_confirm=CALL_CENTRE, what_would_change_it="the full-scale call capacity, which the fact sheet does not give")
    return counts


# ---------------------------------------------------------------- sizing from the register

def _inputs(reg, ends: dict, overrides: dict | None = None) -> dict:
    """Every input a Goal 1 formula reads, at the register end each scenario names (base otherwise)."""
    def get(id, default_end="base"):
        return float(reg.value(id, ends.get(id, default_end)))
    values = {
        "p": get("g1_p"), "tau": get("g1_tau"), "nonpayment": get("g1_nonpayment_share"), "s_care": get("g1_s_care"),
        "s_boost": get("g1_s_boost"), "f": get("g1_contact_cost"), "V": get("g1_kept_value_twd"), "contacts": get("g1_contacts_per_year"),
        "d_boost": get("offer_cost_data_boost"), "d_renewal": get("offer_cost_renewal_discount"), "d_device": get("offer_cost_device_credit"),
        "eligible": get("g1_boost_eligible_share"), "renewal_share": get("g1_renewal_window_share"), "premium_share": get("g1_premium_share"),
        "V_premium": get("g1_kept_value_postpaid_premium_twd"), "bill": get("g1_stock_mean_bill"), "months": get("credit_months"),
        "fee": get("our_fee"),
    }
    values.update(overrides or {})
    return values


def _arms(v: dict) -> list:
    """Value per contacted customer, break-even and eligible share for every arm, from one set of inputs."""
    p_eff = economics.effective_leave_chance(v["p"], v["tau"], v["nonpayment"])
    care = economics.retention_value_per_contact_twd(p_eff, v["s_care"], v["V"], 0, v["f"])
    boost = economics.retention_value_per_contact_twd(p_eff, v["s_boost"], v["V"], v["d_boost"], v["f"])
    mix = v["eligible"] * boost + (1 - v["eligible"]) * care
    renewal = economics.retention_value_per_contact_twd(p_eff, v["s_boost"], v["V"], v["d_renewal"], v["f"])
    device = economics.retention_value_per_contact_twd(p_eff, v["s_boost"], v["V_premium"], v["d_device"], v["f"])
    s_mix = v["eligible"] * v["s_boost"] + (1 - v["eligible"]) * v["s_care"]
    return [
        {"arm": CARE, "p_eff": p_eff, "save_rate": v["s_care"], "value_kept_twd": v["V"], "offer_cost_twd": 0, "eligible_share": 1,
         "value_per_contact_twd": care, "break_even": economics.break_even_save_rate(p_eff, v["V"], 0, v["f"]),
         "note": "value = p_eff x s_care x V - f; every contacted customer gets the care call"},
        {"arm": BOOST, "p_eff": p_eff, "save_rate": v["s_boost"], "value_kept_twd": v["V"], "offer_cost_twd": v["d_boost"], "eligible_share": 1,
         "value_per_contact_twd": boost, "break_even": economics.break_even_save_rate(p_eff, v["V"], v["d_boost"], v["f"]),
         "note": "value = p_eff x s_boost x (V - d) - f - (1 - p_eff) x d; the boost is paid to every taker, including those who would have stayed"},
        {"arm": MIX, "p_eff": p_eff, "save_rate": s_mix, "value_kept_twd": v["V"], "offer_cost_twd": v["eligible"] * v["d_boost"], "eligible_share": v["eligible"],
         "value_per_contact_twd": mix, "break_even": float("nan"),
         "note": "the plan: boost-eligible share x (care plus boost) + the rest x (care only); the boost beats care alone only above the boost-beats-care save rate"},
        {"arm": RENEWAL, "p_eff": p_eff, "save_rate": v["s_boost"], "value_kept_twd": v["V"], "offer_cost_twd": v["d_renewal"], "eligible_share": v["renewal_share"],
         "value_per_contact_twd": renewal, "break_even": economics.break_even_save_rate(p_eff, v["V"], v["d_renewal"], v["f"]),
         "note": "for completeness: only the renewal-window share of contacted customers can get it; the discount runs 12 months but the credit counts six"},
        {"arm": DEVICE, "p_eff": p_eff, "save_rate": v["s_boost"], "value_kept_twd": v["V_premium"], "offer_cost_twd": v["d_device"], "eligible_share": v["premium_share"],
         "value_per_contact_twd": device, "break_even": economics.break_even_save_rate(p_eff, v["V_premium"], v["d_device"], v["f"]),
         "note": "for completeness: premium customers only, V on the fact-sheet premium bill; the credit never covers a NT$3,000 device on six months"},
    ]


def _mix_annual(v: dict) -> float:
    arms = {a["arm"]: a for a in _arms(v)}
    return v["contacts"] * arms[MIX]["value_per_contact_twd"] - v["fee"]


def _rows(scenario: str, v: dict, basis: str, note_suffix: str = "") -> list:
    rows = []
    for a in _arms(v):
        annual = v["contacts"] * a["eligible_share"] * a["value_per_contact_twd"] - v["fee"] if a["arm"] in (RENEWAL, DEVICE) else v["contacts"] * a["value_per_contact_twd"] - v["fee"]
        retained = v["contacts"] * a["p_eff"] * a["save_rate"] * v["bill"] * v["months"] if a["arm"] == MIX else float("nan")
        be = a["break_even"]
        rows.append({"scenario": scenario, "arm": a["arm"], "contacts_per_year": r2(v["contacts"]), "p": r4(v["p"]), "tau": r4(v["tau"]),
                     "nonpayment_share": r4(v["nonpayment"]), "p_eff": r4(a["p_eff"]), "save_rate": r4(a["save_rate"]), "value_kept_twd": r2(a["value_kept_twd"]),
                     "offer_cost_twd": r2(a["offer_cost_twd"]), "contact_cost_twd": r4(v["f"]), "eligible_share": r4(a["eligible_share"]),
                     "value_per_contact_twd": r2(a["value_per_contact_twd"]),
                     "break_even_save_rate_pct": r2(100 * be) if be == be and be != float("inf") else float("nan"),
                     "annual_value_twd": r2(annual), "retained_revenue_twd": r2(retained), "horizon": PER_CONTACT + "; annual_value_twd is " + PER_YEAR,
                     "measure": MARGIN + "; retained_revenue_twd is " + REVENUE, "basis": basis, "note": a["note"] + note_suffix})
    return rows


def size(reg, cfg: dict) -> dict:
    rows, scen_rows, be_rows = [], [], []
    base_v = _inputs(reg, {})
    for scenario, ends in SCENARIOS.items():
        v = _inputs(reg, ends)
        rows.extend(_rows(scenario, v, BASIS_EST + "; save rates are " + BASIS_TEAM))
        arms = {a["arm"]: a for a in _arms(v)}
        inputs_text = "; ".join("%s=%s" % (k, r4(val)) for k, val in sorted(v.items()))
        scen_rows.append({"goal": GOAL, "scenario": scenario, "inputs": inputs_text, "annual_value_twd": r2(_mix_annual(v)), "horizon": PER_YEAR,
                          "measure": MARGIN, "basis": BASIS_EST + "; save rates are " + BASIS_TEAM})
        p_eff = arms[CARE]["p_eff"]
        for item, value, unit, note in (
                ("care-only break-even save rate s_care*", arms[CARE]["break_even"], "share of would-be leavers", "f / (p_eff x V)"),
                ("care plus Data boost break-even save rate s_boost*", arms[BOOST]["break_even"], "share of would-be leavers", "[f + (1 - p_eff) x d] / [p_eff x (V - d)]"),
                ("boost beats care alone above this boost save rate", economics.boost_beats_care_save_rate(p_eff, v["s_care"], v["V"], v["d_boost"]),
                 "share of would-be leavers", "[p_eff x s_care x V + (1 - p_eff) x d] / [p_eff x (V - d)] at this scenario's s_care"),
                ("Renewal discount break-even save rate", arms[RENEWAL]["break_even"], "share of would-be leavers", "the same formula with d = NT$1,200; above every scenario save rate"),
                ("Device credit break-even save rate", arms[DEVICE]["break_even"], "share of would-be leavers", "the same formula with d = NT$3,000 and V on the premium bill; never pays on six months when V - d is below zero")):
            be_rows.append({"goal": GOAL, "item": item, "scenario": scenario, "break_even": r4(value) if value != float("inf") else "never (V - d at or below zero)",
                            "unit": unit, "inputs": "p_eff=%s; V=%s; f=%s; d=%s" % (r4(p_eff), r2(v["V"]), r4(v["f"]), r2(v["d_boost"])), "note": note})
    # one-change sensitivities around the base
    sens = [("sensitivity: non-payment share %s" % r2(reg.high("g1_nonpayment_share")), {"nonpayment": float(reg.high("g1_nonpayment_share"))}),
            ("sensitivity: saved customer stays %d of %d months" % (int(reg.base("g1_survival_months_low")), int(reg.base("credit_months"))), {"V": float(reg.low("g1_kept_value_twd"))}),
            ("sensitivity: kept customer = everyone retained (finance credits every saved customer, not only offer takers)", {}),
            ("sensitivity: V on the fact-sheet postpaid_basic bill", {"V": float(reg.base("g1_kept_value_postpaid_basic_twd"))}),
            ("sensitivity: V on the fact-sheet postpaid_premium bill", {"V": float(reg.base("g1_kept_value_postpaid_premium_twd"))}),
            ("sensitivity: V on the mean active postpaid bill", {"V": float(reg.base("g1_kept_value_all_postpaid_twd"))})]
    for name, overrides in sens:
        v = _inputs(reg, {}, overrides)
        suffix = ("; the planning formula counts every saved customer, so this row equals the base: the definition only changes what finance books when a "
                  "saved customer declines the offer" if "everyone retained" in name else "")
        rows.extend([r for r in _rows(name, v, BASIS_EST + "; one input moved from the base", suffix) if r["arm"] in (CARE, BOOST, MIX)])
    table = pd.DataFrame(rows, columns=TABLE_COLUMNS)
    # tornado around the base: one input at a time to its low and high, plan-mix annual value
    base_value = _mix_annual(base_v)
    t_rows = []
    for id in TORNADO_INPUTS:
        at_low = _mix_annual(_inputs(reg, {id: "low"}))
        at_high = _mix_annual(_inputs(reg, {id: "high"}))
        t_rows.append({"goal": GOAL, "input_id": id, "input_name": reg.rows[id].name, "low": reg.low(id), "base": reg.base(id), "high": reg.high(id),
                       "value_at_low_twd": r2(at_low), "value_at_base_twd": r2(base_value), "value_at_high_twd": r2(at_high), "swing_twd": r2(abs(at_high - at_low)),
                       "measure": "Goal 1 annual value, plan mix (" + PER_YEAR + ")"})
    tornado = pd.DataFrame(t_rows, columns=[c for c in TORNADO_COLUMNS if c != "rank"])
    tornado = tornado.sort_values("swing_twd", ascending=False, kind="mergesort").reset_index(drop=True)
    tornado["rank"] = range(1, len(tornado) + 1)
    tornado = tornado[TORNADO_COLUMNS]
    base_arms = {a["arm"]: a for a in _arms(base_v)}
    headline = {"low": _mix_annual(_inputs(reg, SCENARIOS["low"])), "base": base_value, "high": _mix_annual(_inputs(reg, SCENARIOS["high"])),
                "s_care_break_even": base_arms[CARE]["break_even"], "s_boost_break_even": base_arms[BOOST]["break_even"],
                "boost_beats_care": economics.boost_beats_care_save_rate(base_arms[CARE]["p_eff"], base_v["s_care"], base_v["V"], base_v["d_boost"]),
                "care_only_per_contact": base_arms[CARE]["value_per_contact_twd"], "boost_per_contact": base_arms[BOOST]["value_per_contact_twd"],
                "mix_per_contact": base_arms[MIX]["value_per_contact_twd"], "p_eff": base_arms[CARE]["p_eff"],
                "care_everyone_annual": base_v["contacts"] * base_arms[CARE]["value_per_contact_twd"], "boost_everyone_annual": base_v["contacts"] * base_arms[BOOST]["value_per_contact_twd"],
                "retained_revenue": base_v["contacts"] * base_arms[MIX]["p_eff"] * base_arms[MIX]["save_rate"] * base_v["bill"] * base_v["months"],
                "save_rate_rank": int(tornado.loc[tornado["input_id"].isin(["g1_s_care", "g1_s_boost"]), "rank"].min()) if len(tornado) else 0}
    return {"table": table, "break_evens": pd.DataFrame(be_rows, columns=BREAK_EVEN_COLUMNS), "tornado": tornado,
            "scenarios": pd.DataFrame(scen_rows, columns=SCENARIO_COLUMNS), "headline": headline}


def care_only_value(reg) -> float:
    """The base care-only value per contacted customer, read from the register (for the sensitivity test and the workbook check)."""
    v = _inputs(reg, {})
    return {a["arm"]: a for a in _arms(v)}[CARE]["value_per_contact_twd"]
