"""Power and break-even (Part 6, step E): what the pilot can detect at its sizes, against what it needs to detect.

base_churn(customers, read_notes, cfg) -> 06_base_churn rows: at each [pilot] base_churn_cutoffs cutoff, the active
    postpaid customers flagged by a labelled leave note dated in the 90 days before the cutoff (the Part 4 rule),
    and the share who left within 30, 60 and 90 days. The planning base is the 60-day share at the first cutoff
    (an assignment in the 60-day send window is followed 30 to 82 days, 56 on average); the live pilot's held-back
    group replaces it.
power_table(cells, base, register, break_evens, lift, cfg, scenarios) -> 06_power.csv rows, one per comparison and
    scenario: n each side at scale, the base churn used and its source, the detectable drop (80% power, two-sided
    5%, the two-proportion formula) in points and as a save rate, the break-even in points, whether the pilot can
    detect the break-even, and the same at the call-cap sensitivity.
Break-evens in points (economics.py, the Part 4 formulas restated in churn points with p_eff = base churn x tau x
    (1 - non-payment share)): care against held back = 100 f / V; care plus boost against held back =
    100 [f + (1 - p_eff) d] / (V - d); boost against care = 100 d (1 - p_eff (1 - s_care)) / (V - d) at the Part 4
    base care save rate; win-back = the break-even caused share x the measured treated return rate. Reach dilution is
    already inside s (Part 4 defines the save rate per contacted customer).
"""
import datetime as dt

import pandas as pd

from formosa.analysis import warning
from formosa.analysis.common import KNOWN, mask, r2, r4
from formosa.analysis.stats import smallest_detectable_difference, smallest_detectable_lift, z_for_power
from formosa.engine import arms
from formosa.sizing import economics

BASE_COLUMNS = ["cutoff", "window_days", "window_end", "cohort_postpaid", "flagged", "left_in_window", "churn_pct", "low_pct", "high_pct", "planning_base", "basis", "note"]
POWER_COLUMNS = ["comparison", "stratum", "arm_a", "arm_b", "n_a", "n_b", "scenario", "base_churn", "base_churn_source", "p_eff", "detectable_drop_points", "detectable_save_rate_pct",
                 "break_even_item", "break_even_points", "break_even_save_rate_pct", "break_even_arm_a_vs_held_back_points", "can_detect_break_even", "calls_per_month", "basis", "note"]
LEAVE_ANY = ("decided", "considering")
PLANNING = "planning base"


def base_churn(customers: pd.DataFrame, read_notes: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    from formosa.analysis.stats import wilson_ci

    note_days = int(cfg["assumptions"]["audience_note_window_days"])
    planning_window = int(cfg["pilot"]["planning_window_days"])
    cutoffs = [pd.Timestamp(c).strftime("%Y-%m-%d") for c in cfg["pilot"]["base_churn_cutoffs"]]
    labelled = read_notes[(read_notes["status"] == "labelled") & read_notes["leave_signal"].isin(LEAVE_ANY)]
    rows = []
    for i, cutoff in enumerate(cutoffs):
        cohort, _ = warning.cohort_at(customers, cutoff)
        cohort = cohort[mask(cohort["is_postpaid"])]
        before, _ = warning.notes_before(labelled, cutoff)
        start = (dt.date.fromisoformat(cutoff) - dt.timedelta(days=note_days)).isoformat()
        recent = before[before["date"].astype(str) >= start]
        flag = cohort["sub_id"].isin(set(recent["sub_id"]))
        for window in [int(w) for w in cfg["pilot"]["base_churn_windows_days"]]:
            left, end = warning.outcome_in_window(cohort, cutoff, window)
            n, k = int(flag.sum()), int((flag & left).sum())
            low, high = wilson_ci(k, n)
            rows.append({"cutoff": cutoff, "window_days": window, "window_end": end, "cohort_postpaid": int(len(cohort)), "flagged": n, "left_in_window": k,
                         "churn_pct": r2(100.0 * k / n) if n else float("nan"), "low_pct": r2(low), "high_pct": r2(high),
                         "planning_base": bool(i == 0 and window == planning_window), "basis": KNOWN,
                         "note": "postpaid customers active at the cutoff with a labelled leave note dated %s to the day before; churn_date from the cutoff to %s; "
                                 "the live pilot's held-back group replaces this" % (start, end)})
    return pd.DataFrame(rows, columns=BASE_COLUMNS)


def _reg(register: pd.DataFrame, end: str = "base") -> dict:
    return dict(zip(register["id"], pd.to_numeric(register[end], errors="coerce")))


def _be(break_evens: pd.DataFrame, item_contains: str, scenario: str = "base") -> float:
    row = break_evens[break_evens["goal"].str.startswith("Goal 1") & break_evens["item"].str.contains(item_contains, regex=False) & (break_evens["scenario"] == scenario)]
    return float(row.iloc[0]["break_even"]) if len(row) else float("nan")


def comparisons(cells: pd.DataFrame) -> list:
    """[(comparison, stratum, arm_a, arm_b, n_a, n_b, kind)] from the pilot cells at scale."""
    out = []
    for stratum in ("call", "message"):
        sub = cells[cells["stratum"] == stratum]
        if not len(sub):
            continue
        n = lambda arm, cell=None: float(sub.loc[(sub["arm"] == arm) & ((sub["eligibility"] == cell) if cell else True), "selected"].sum())  # noqa: E731
        out.append(("%s stratum: care only against held back" % stratum, stratum, "care_only", "held_back", n("care_only"), n("held_back"), "churn"))
        out.append(("%s stratum: care plus Data boost against care only (boost-eligible cell)" % stratum, stratum, "care_boost", "care_only",
                    n("care_boost", arms.ELIGIBLE), n("care_only", arms.ELIGIBLE), "boost"))
    wb = cells[cells["stratum"] == "win-back"]
    if len(wb):
        out.append(("win-back: contacted against held back (return within 30 days)", "win-back", "contacted", "held_back",
                    float(wb.loc[wb["arm"] == "contacted", "selected"].sum()), float(wb.loc[wb["arm"] == "held_back", "selected"].sum()), "winback"))
    return out


def power_table(cells: pd.DataFrame, base: pd.DataFrame, register: pd.DataFrame, break_evens: pd.DataFrame, lift: pd.DataFrame, cfg: dict, cells_sensitivity=None) -> pd.DataFrame:
    reg = _reg(register)
    power_z = z_for_power(float(cfg["pilot"]["power"]))
    tau, nonpay = float(reg["g1_tau"]), float(reg["g1_nonpayment_share"])
    v, f_call, d = float(reg["g1_kept_value_twd"]), float(reg["g2_send_cost_outbound_call_if_answered_converses"]), float(reg["offer_cost_data_boost"])
    f_sms = float(reg["g2_send_cost_sms"])
    s_care = float(reg["g1_s_care"])
    s_care_star, s_boost_star, s_beats = _be(break_evens, "care-only break-even"), _be(break_evens, "care plus Data boost break-even"), _be(break_evens, "boost beats care")
    cb = lift[(lift["pool_kind"] == "offer") & (lift["pool"] == "comeback_offer")].iloc[0]
    wb_treated, wb_held = float(cb["rate_treated_pct"]) / 100, float(cb["rate_held_pct"]) / 100
    wb_be_share = float(break_evens[break_evens["item"].str.contains("win-back break-even caused share", regex=False)].iloc[0]["break_even"])
    planning = base[base["planning_base"].astype(str) == "True"].iloc[0]
    scenarios = [(PLANNING, float(planning["churn_pct"]) / 100, "%d-day churn of flagged postpaid customers at the %s cutoff (06_base_churn.csv)" % (int(planning["window_days"]), planning["cutoff"]), cells, None)]
    scenarios.append(("Part 4 p (sensitivity)", float(reg["g1_p"]), "the Part 4 base leave chance p (90-day window at its base cutoff, 04_assumptions.csv g1_p)", cells, None))
    for _, b in base.iterrows():
        if bool(b["planning_base"]):
            continue
        scenarios.append(("%d-day churn at %s (sensitivity)" % (int(b["window_days"]), b["cutoff"]), float(b["churn_pct"]) / 100,
                          "%d-day churn of flagged postpaid customers at the %s cutoff (06_base_churn.csv)" % (int(b["window_days"]), b["cutoff"]), cells, None))
    if cells_sensitivity is not None:
        cap_s = float(cfg["pilot"]["call_cap_sensitivity"])
        scenarios.append((PLANNING + " at %s calls a month (sensitivity)" % "{:,}".format(int(cap_s)), float(planning["churn_pct"]) / 100,
                          "as the planning base, with the call stratum resized", cells_sensitivity, cap_s))
    rows = []
    for scenario, p0, source, cell_table, calls in scenarios:
        p_eff = economics.effective_leave_chance(p0, tau, nonpay)
        for name, stratum, a, b, n_a, n_b, kind in comparisons(cell_table):
            f = f_call if stratum == "call" else f_sms
            if kind == "winback":
                drop = smallest_detectable_difference(wb_treated, n_a, wb_held, n_b, power_z)
                be_points = 100 * wb_be_share * wb_treated
                item = "break-even caused share %.2f%% of credited win-back revenue x the measured treated return rate %.4f%% (04_break_evens.csv)" % (100 * wb_be_share, 100 * wb_treated)
                save_rate = float("nan")
                be_rate = 100 * wb_be_share
                vs_held = be_points
            else:
                drop = smallest_detectable_lift(p0, n_a, n_b, power_z)
                save_rate = 100 * drop / 100 / p_eff if p_eff else float("nan")
                if kind == "churn":
                    be_points = economics.break_even_drop_points(p_eff, v, 0.0, f)
                    item = "care contact pays against held back: 100 x f / V (f = NT$%.4f, V = NT$%.2f); Part 4 s_care* %.2f%%" % (f, v, 100 * s_care_star)
                    be_rate = 100 * economics.break_even_save_rate(p_eff, v, 0.0, f)
                    vs_held = be_points
                else:
                    churn_care = p_eff * (1 - s_care)
                    be_points = economics.boost_over_care_drop_points(churn_care, v, d)
                    item = ("boost pays over care: 100 x d x (1 - churn of the care arm) / (V - d) with the care arm at the Part 4 base save rate %.0f%% (d = NT$%.0f); "
                            "Part 4 boost-beats-care %.2f%% minus s_care %.0f%%" % (100 * s_care, d, 100 * s_beats, 100 * s_care))
                    be_rate = 100 * (economics.boost_beats_care_save_rate(p_eff, s_care, v, d) - s_care)
                    vs_held = economics.break_even_drop_points(p_eff, v, d, f)  # care plus boost against held back: 100 [f + (1 - p_eff) d] / (V - d), Part 4 s_boost*
            rows.append({"comparison": name, "stratum": stratum, "arm_a": a, "arm_b": b, "n_a": r2(n_a), "n_b": r2(n_b), "scenario": scenario, "base_churn": r4(p0),
                         "base_churn_source": source, "p_eff": r4(p_eff), "detectable_drop_points": r2(drop), "detectable_save_rate_pct": r2(save_rate), "break_even_item": item,
                         "break_even_points": r2(be_points), "break_even_save_rate_pct": r2(be_rate), "break_even_arm_a_vs_held_back_points": r2(vs_held), "can_detect_break_even": bool(drop <= be_points),
                         "calls_per_month": calls if calls is not None else float(cfg["facts"]["call_cap_per_month"]["value"]), "basis": "estimated (the two-proportion formula on the planned cells)",
                         "note": "80%% power, two-sided 5%%: (z_0.975 + z_0.80) x sqrt(p(1-p)(1/n_a + 1/n_b))%s; the detectable drop as a save rate = drop / p_eff; reach dilution is inside the save rate "
                                 "(Part 4 defines s per contacted customer)" % (" with each group's own measured rate" if kind == "winback" else "")})
    return pd.DataFrame(rows, columns=POWER_COLUMNS)


def power_paragraph(power: pd.DataFrame) -> str:
    """What the pilot can and cannot tell Vivian at these sizes, from the planning-base rows."""
    p = power[power["scenario"] == PLANNING]
    if not len(p):
        return ""
    parts = []
    for _, r in p.iterrows():
        can = "can" if bool(r["can_detect_break_even"]) else "cannot"
        parts.append("%s: a drop of %.2f points is detectable and the break-even is %.2f points, so the pilot %s show the break-even effect" % (
            r["comparison"], float(r["detectable_drop_points"]), float(r["break_even_points"]), can))
    boost = p[p["arm_a"] == "care_boost"]
    care = p[p["arm_a"] == "care_only"]
    close = ("At these sizes the pilot can detect the effect that makes the Data boost worth paying for%s, and no stratum can detect the tiny drop at which a care contact alone pays "
             "(%s points): the pilot can show that the care contact pays clearly, or it cannot rule out that it pays a little. We say both plainly." % (
                 " in the call stratum" if len(boost) and bool(boost.iloc[0]["can_detect_break_even"]) else "",
                 ", ".join("%.2f" % float(v) for v in care["break_even_points"])))
    return "; ".join(parts) + ". " + close
