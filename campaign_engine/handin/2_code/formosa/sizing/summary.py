"""The page-one table, the value claims and the one-page markdown (04_sizing_summary.md), every number read from the tables.

page_one(reg, g1, g2, g3, cfg) -> one row per goal (04_page_one.csv): goal, action, low_twd, base_twd, high_twd,
    horizon, measured_or_estimated, flip_assumption, break_even, how_pilot_proves_it, when_proved.
value_claims(reg, g1, g2, g3, tables, cfg) -> one row per goal (04_value_claims.csv): goal, action, owner_role,
    baseline, baseline_value, pnl_line, date_to_prove_day90, date_to_prove_credit, measured_or_estimated, note.
markdown(page, claims, overlap, reg, g1, g2, g3, tables, cfg) -> the one-page text: the page-one table; per goal
    three lines (what to do; what it is worth; the assumption that flips it); the representativeness note; what is
    measured against held-back groups and what is estimated.
"""
import pandas as pd

from formosa.sizing import goal1, goal2, goal3

PAGE_COLUMNS = ["goal", "action", "low_twd", "base_twd", "high_twd", "horizon", "measured_or_estimated", "flip_assumption", "break_even",
                "how_pilot_proves_it", "when_proved"]
CLAIM_COLUMNS = ["goal", "action", "owner_role", "baseline", "baseline_value", "pnl_line", "date_to_prove_day90", "date_to_prove_credit",
                 "measured_or_estimated", "note"]
PER_YEAR = "per year, a run-rate of six-month credits (margin net of all costs)"
ACTIONS = {
    goal1.GOAL: "call every postpaid customer whose note says they may leave (a care call first), then offer the Data boost where it fits",
    goal2.GOAL: "stop broad roaming pushes and broad data add-on sends; send the Plan upgrade only to eligible basic customers without a leave signal",
    goal3.GOAL: "keep win-back with the Comeback offer; hold paid spend and run a held-back test on Google Search before moving budget",
}
OWNERS = {goal1.GOAL: "retention lead (proposed; Vivian named no owners)", goal2.GOAL: "the CRM marketer who owns upsell sends (proposed)",
          goal3.GOAL: "the acquisition and media lead (proposed)"}


def _pilot_dates(cfg: dict) -> tuple:
    today = pd.Timestamp(cfg["facts"]["today"]["value"])
    days = int(cfg["facts"]["pilot_days"]["value"])
    months = int(cfg["facts"]["credit_months"]["value"])
    day90 = today + pd.Timedelta(days=days - 1)
    credit_end = (day90.to_period("M") + (months - 1)).to_timestamp(how="end").normalize()
    return day90.strftime("%Y-%m-%d"), credit_end.strftime("%Y-%m-%d")


def page_one(reg, g1: dict, g2: dict, g3: dict, cfg: dict) -> pd.DataFrame:
    h1, h2, h3 = g1["headline"], g2["headline"], g3["headline"]
    day90, credit = _pilot_dates(cfg)
    rows = [
        {"goal": goal1.GOAL, "action": ACTIONS[goal1.GOAL], "low_twd": round(h1["low"], 2), "base_twd": round(h1["base"], 2), "high_twd": round(h1["high"], 2), "horizon": PER_YEAR,
         "measured_or_estimated": "estimated (sample x 130; the save rates are team assumptions until the pilot measures them)",
         "flip_assumption": "the save rate: the Data boost pays only if it lifts the save rate about %.0f points above the care call alone (s_care* %.2f%%, s_boost* %.2f%%)"
                            % (100 * (h1["boost_beats_care"] - float(reg.base("g1_s_care"))), 100 * h1["s_care_break_even"], 100 * h1["s_boost_break_even"]),
         "break_even": "s_care* %.4f; s_boost* %.4f; boost beats care above %.4f" % (h1["s_care_break_even"], h1["s_boost_break_even"], h1["boost_beats_care"]),
         "how_pilot_proves_it": "three arms (held back; care only; care plus Data boost) read against the held-back group: churn and offer take-up per arm",
         "when_proved": "pilot day 90 (%s) for churn; the six-month credit on %s" % (day90, credit)},
        {"goal": goal2.GOAL, "action": ACTIONS[goal2.GOAL], "low_twd": round(h2["low"], 2), "base_twd": round(h2["base"], 2), "high_twd": round(h2["high"], 2), "horizon": PER_YEAR,
         "measured_or_estimated": "measured (held-back groups) for the two stops; estimated for the eligible-only Plan upgrade",
         "flip_assumption": "the Plan upgrade lift among eligible customers: break-even %.4f points by SMS against a measured %.4f (range %.4f to %.4f); the waves a year set the range"
                            % (100 * h2["pu_break_even_lift_sms"], 100 * float(reg.base("g2_pu_lift_eligible")), 100 * float(reg.low("g2_pu_lift_eligible")), 100 * float(reg.high("g2_pu_lift_eligible"))),
         "break_even": "Plan upgrade lift %.4f points by SMS" % (100 * h2["pu_break_even_lift_sms"]),
         "how_pilot_proves_it": "the two stops need no pilot (measured already); the eligible-only Plan upgrade wave keeps a held-back group and reads its lift",
         "when_proved": "pilot day 90 (%s) for take-up; the six-month credit on %s" % (day90, credit)},
        {"goal": goal3.GOAL, "action": ACTIONS[goal3.GOAL], "low_twd": round(h3["low"], 2), "base_twd": round(h3["base"], 2), "high_twd": round(h3["high"], 2), "horizon": PER_YEAR,
         "measured_or_estimated": "estimated from a measured caused share (win-back); paid channels are credited only, shown as scenarios",
         "flip_assumption": "the caused share of win-back revenue (break-even %.2f%% against a measured %.2f%%); for paid spend, incrementality (Google Search pays back only above %.1f%%)"
                            % (100 * h3["winback_break_even_share"], 100 * float(reg.base("g3_winback_caused_share")), 100 * h3["google_break_even_incrementality"]),
         "break_even": "win-back caused share %.4f; Google Search incrementality %.4f" % (h3["winback_break_even_share"], h3["google_break_even_incrementality"]),
         "how_pilot_proves_it": "a win-back arm with a held-back group; a held-back share of Google Search spend to read incrementality",
         "when_proved": "pilot day 90 (%s) for returns and lines; the six-month credit on %s" % (day90, credit)},
    ]
    return pd.DataFrame(rows, columns=PAGE_COLUMNS)


def value_claims(reg, g1: dict, g2: dict, g3: dict, tables: dict, cfg: dict) -> pd.DataFrame:
    h2, h3 = g2["headline"], g3["headline"]
    day90, credit = _pilot_dates(cfg)
    monthly = tables["monthly_churn"]
    post = monthly[monthly["plan_group"] == "postpaid"]
    churn_mean = float(post["rate_pct"].astype(float).mean())
    rows = [
        {"goal": goal1.GOAL, "action": ACTIONS[goal1.GOAL], "owner_role": OWNERS[goal1.GOAL],
         "baseline": "churn of the flagged postpaid stratum within %d days of the base cutoff; postpaid churn a month overall" % int(cfg["sizing"]["p_windows_days"]["base"]),
         "baseline_value": "%.2f%% of flagged customers; %.2f%% a month overall" % (100 * float(reg.base("g1_p")), churn_mean),
         "pnl_line": "service revenue kept, at the 60% margin on the six-month credit, net of the Data boost and the call cost",
         "date_to_prove_day90": day90, "date_to_prove_credit": credit, "measured_or_estimated": "estimated until the pilot measures the save rate against its held-back group",
         "note": "the baseline is written before go-live from the same cutoff method; the pilot reads churn per arm daily and at day 90"},
        {"goal": goal2.GOAL, "action": ACTIONS[goal2.GOAL], "owner_role": OWNERS[goal2.GOAL],
         "baseline": "today's caused six-month profit of each campaign type (roaming, data add-on, plan upgrade), held-back campaigns Jul 2025 to Jun 2026",
         "baseline_value": "roaming %s; data add-on %s; plan upgrade %s a year" % (_money(-h2["roaming_saving"]), _money(-h2["data_add_on_saving"]), _money(h2["pu_today"])),
         "pnl_line": "marketing spend avoided (the two stops) and service revenue at the 60% margin net of the NT$400 discount and send cost (the eligible-only Plan upgrade)",
         "date_to_prove_day90": day90, "date_to_prove_credit": credit, "measured_or_estimated": "measured (the stops); estimated (the eligible-only send) until its held-back read",
         "note": "the stops start at once; the eligible-only wave keeps one in five held back"},
        {"goal": goal3.GOAL, "action": ACTIONS[goal3.GOAL], "owner_role": OWNERS[goal3.GOAL],
         "baseline": "win-back caused share of credited revenue; paid credited cost per new line",
         "baseline_value": "caused share %.2f%%; NT$%.2f per credited paid line" % (100 * float(reg.base("g3_winback_caused_share")), float(reg.base("g3_paid_cost_per_line"))),
         "pnl_line": "service revenue of returning customers at the 60% margin net of the Comeback offer and send cost; paid media spend (held, cut only after the test)",
         "date_to_prove_day90": day90, "date_to_prove_credit": credit, "measured_or_estimated": "estimated from a measured caused share; paid incrementality unmeasured until the Google Search test",
         "note": "Google Search break-even incrementality %.1f%%" % (100 * h3["google_break_even_incrementality"])},
    ]
    return pd.DataFrame(rows, columns=CLAIM_COLUMNS)


def _money(value) -> str:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "n/a"
    if v != v:
        return "n/a"
    sign = "minus " if v < 0 else ""
    return "%sNT$%s" % (sign, "{:,}".format(int(round(abs(v)))))


def _pct(value, digits=1) -> str:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "n/a"
    if v != v:
        return "n/a"
    return ("%." + str(digits) + "f%%") % (100 * v)


def _money2(value) -> str:
    """NT$ with two decimals, for per-customer values."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "n/a"
    if v != v:
        return "n/a"
    sign = "minus " if v < 0 else ""
    return "%sNT$%s" % (sign, "{:,.2f}".format(abs(v)))


def markdown(page: pd.DataFrame, claims: pd.DataFrame, overlap: pd.DataFrame, reg, g1: dict, g2: dict, g3: dict, tables: dict, cfg: dict) -> str:
    h1, h2, h3 = g1["headline"], g2["headline"], g3["headline"]
    ratio = int(reg.base("sample_ratio"))
    seg = tables["segments"].set_index("segment_id")
    t1 = g1["table"]
    base_mix = t1[(t1["scenario"] == "base") & (t1["arm"] == goal1.MIX)].iloc[0]
    lines = ["# Part 4: each goal sized in NT$ at full scale (one page)", "",
             "Every number here is read from a table in this folder (04_*.csv). Values are annual run-rates of finance's six-month credit at the 60%% margin, "
             "net of offer, send and call costs, for customers active on 1 Jul 2026 (sample x %d). Measured means read against a random held-back group; "
             "estimated means a model on measured inputs; credited means the campaign tool with no control group." % ratio, "",
             "## Page one: one row per goal", "",
             "| Goal | What to do | Low | Base | High | Measured or estimated | The assumption that flips it | Break-even | How and when the pilot proves it |",
             "|---|---|---:|---:|---:|---|---|---|---|"]
    for _, r in page.iterrows():
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s; %s |" % (r["goal"], r["action"], _money(r["low_twd"]), _money(r["base_twd"]), _money(r["high_twd"]),
                                                                    r["measured_or_estimated"], r["flip_assumption"], r["break_even"], r["how_pilot_proves_it"], r["when_proved"]))
    total_base = float(page["base_twd"].sum())
    lines += ["", "The three ranges may be added only after the one-offer rules in 04_overlap.csv (a leave-flagged customer is Goal 1 only; family, business and prepaid are "
              "in no retention pool; win-back counts once; family and business paid lines are flagged). After them the bases sum to %s a year; the ranges are not independent, "
              "so their ends are not added." % _money(total_base), "",
              "## Goal 1: keep postpaid customers whose notes say they may leave", "",
              "- What to do: %s. Today's audience is %s postpaid customers in the sample (%s at scale); about %s newly flagged customers a month at scale join it, "
              "%s a year who may be called. The stock and the flow overlap and are never added." % (ACTIONS[goal1.GOAL], _n(reg.base("g1_stock_sample")), _n(reg.base("g1_stock_at_scale")),
                                                                                              _n(reg.base("g1_flow_per_month_sample") * ratio), _n(reg.base("g1_flow_with_call_consent"))),
              "- What it is worth: %s to %s a year, base %s, at %s calls a year (the pilot's call cap x 12; the high case needs %s calls a year, more call-centre capacity than "
              "the pilot's, whose cost is not in the data). Per contacted customer at base: care only %s, care plus boost %s, the plan mix %s. Retained revenue (growth, not margin) "
              "at base: %s a year." % (_money(h1["low"]), _money(h1["high"]), _money(h1["base"]), _n(reg.base("g1_contacts_per_year")), _n(reg.high("g1_contacts_per_year")),
                                      _money2(h1["care_only_per_contact"]), _money2(h1["boost_per_contact"]), _money2(h1["mix_per_contact"]), _money(h1["retained_revenue"])),
              "- The assumption that flips it: the save rate, which nobody knows (the fact sheet says so). At base a care call alone pays above a %s save rate and carries the value "
              "(%s a year if every contacted customer got care only); the Data boost pays above %s and beats a %s care-only save rate only above %s, so the boost pays only if it "
              "lifts the save rate by about %.0f points more than the call alone. The pilot's arms (care only against care plus boost) measure exactly that. The chance a flagged "
              "postpaid customer leaves without contact is %s (measured at the %s cutoff, %d days; %s to %s across cutoffs) and %s of postpaid leavers gave %d or more days of "
              "warning. Renewal discount (NT$1,200) and Device credit (NT$3,000) do not pay back on the six-month credit for this stratum at any scenario save rate (break-evens in "
              "04_break_evens.csv)." % (_pct(h1["s_care_break_even"], 2), _money(h1["care_everyone_annual"]), _pct(h1["s_boost_break_even"], 2), _pct(reg.base("g1_s_care"), 0),
                                        _pct(h1["boost_beats_care"], 2), 100 * (h1["boost_beats_care"] - float(reg.base("g1_s_care"))), _pct(reg.base("g1_p"), 2),
                                        reg.rows["g1_p"].name.split("base: ")[1].split(",")[0], int(cfg["sizing"]["p_windows_days"]["base"]), _pct(reg.low("g1_p"), 2),
                                        _pct(reg.high("g1_p"), 2), _pct(reg.base("g1_tau"), 2), int(cfg["sizing"]["lead_time_min_days"])),
              "", "## Goal 2: earn more from current customers", "",
              "- What to do: %s." % ACTIONS[goal2.GOAL],
              "- What it is worth against today: %s to %s a year, base %s. Measured parts: stopping broad roaming pushes saves %s a year (spend %s, caused revenue near zero) and "
              "stopping broad data add-on sends saves %s. The Plan upgrade as run today earns %s a year of caused profit; sent only to the %s eligible basic customers at scale "
              "(%s SMS contacts a wave) it is worth %s per contact and %s a wave at the measured lift of %s points. The base case is one wave a year; the high case two, "
              "which sets the range." % (_money(h2["low"]), _money(h2["high"]), _money(h2["base"]), _money(h2["roaming_saving"]), _money(reg.base("g2_roaming_spend")),
                                          _money(h2["data_add_on_saving"]), _money(h2["pu_today"]), _n(reg.base("g2_pu_pool_at_scale")),
                                          _n(reg.base("g2_pu_pool_at_scale") * reg.base("g2_consent_sms")), _money2(h2["pu_eligible_per_contact"]),
                                          _money(h2["pu_eligible_per_year"] / reg.base("g2_waves_per_year")), "%.4f" % (100 * reg.base("g2_pu_lift_eligible"))),
              "- The assumption that flips it: the Plan upgrade lift among eligible customers. Break-even is %s points by SMS; the measured lift is %s points with a 95%% range of "
              "%s to %s, so the low end loses money. Data add-on and roaming offers aimed at customers whose notes show the need (%s and %s customers at scale) are tests for "
              "the pilot, not sized." % ("%.4f" % (100 * h2["pu_break_even_lift_sms"]), "%.4f" % (100 * reg.base("g2_pu_lift_eligible")), "%.4f" % (100 * reg.low("g2_pu_lift_eligible")),
                                         "%.4f" % (100 * reg.high("g2_pu_lift_eligible")), _n(reg.base("g2_more_data_audience_sample") * ratio), _n(reg.base("g2_travel_audience_sample") * ratio)),
              "", "## Goal 3: win new customers", "",
              "- What to do: %s." % ACTIONS[goal3.GOAL],
              "- What it is worth: win-back %s to %s a year, base %s (spend %s a year, %s returns, credited revenue %s, of which the held-back campaigns show %s was caused). "
              "Paid acquisition (%s a year credited) makes %s at credited value if every line was caused; cutting the three channels below break-even would change that by %s "
              "at the mid incrementality of %s, a decision the Google Search test informs (04_goal3_new_customers.csv)." % (
                  _money(h3["low"]), _money(h3["high"]), _money(h3["base"]), _money(reg.base("g3_winback_spend_per_year")), _n(reg.base("g3_winback_returns_per_year")),
                  _money(reg.base("g3_winback_revenue_per_year")), _pct(reg.base("g3_winback_caused_share"), 2), _money(reg.base("g3_paid_all_paid_spend_per_year")),
                  _money(h3["hold_profit_credited"]), _money(h3["cut_three_change_mid"]), _pct(reg.base("g3_paid_incrementality"), 0)),
              "- The assumption that flips it: the caused share of win-back revenue (break-even %s against a measured %s) and, for paid spend, incrementality: Google Search pays "
              "back on the six-month credit only if at least %s of its credited lines were caused. Six months of a prepaid line earns %s of margin, below the %s a paid line costs, "
              "while a basic line earns %s and a premium line %s: the plan mix of acquired lines decides whether paid acquisition creates value (estimate)." % (
                  _pct(h3["winback_break_even_share"], 2), _pct(reg.base("g3_winback_caused_share"), 2), _pct(h3["google_break_even_incrementality"], 1),
                  _money(reg.base("g3_new_line_margin_prepaid")), _money(reg.base("g3_paid_cost_per_line")), _money(reg.base("g3_new_line_margin_postpaid_basic")),
                  _money(reg.base("g3_new_line_margin_postpaid_premium"))),
              "", "## Representativeness", "",
              "- The customer files are a 1-in-%d sample; sent / treated sample contacts per owned campaign runs close to %d on every campaign, so counts scale x %d and rates "
              "transfer unscaled. Every count at scale carries an exact Poisson 95%% range (04_assumptions.csv)." % (ratio, ratio, ratio),
              "- The sizing base is customers active on 1 Jul 2026 (%s in the sample, %s at scale; %s postpaid), not the 6.5 million served from January to June, who include "
              "leavers." % (_n(seg.loc["S01", "customers_sample"]), _n(seg.loc["S01", "customers_at_scale"]), _n(seg.loc["S02", "customers_at_scale"])),
              "- campaigns.csv covers the whole base and is never scaled; its 24 months are divided into years. Small segments (the leave-note stock, the travel and more-data "
              "audiences) carry wide Poisson ranges.",
              "- Customer columns hold their 1 Jul values; the chance of leaving was measured at past cutoffs from notes dated before them, with the plan as of 1 Jul.",
              "", "## Measured against held-back groups, and estimated", "",
              "- Measured: the savings from stopping roaming pushes and data add-on sends; the Plan upgrade as run today; the Plan upgrade lift among eligible customers; "
              "the win-back caused share (few held-back conversions, wide range); the chance a flagged customer leaves and the timing share (out-of-time cutoffs, not held-back groups).",
              "- Estimated: every Goal 1 value (the save rates are scenarios around the break-evens until the pilot measures them); the eligible-only Plan upgrade at scale; "
              "the win-back value at the measured caused share.",
              "- Credited only (campaign tool, no control group): paid acquisition; shown as spend scenarios at three incrementality values, never as value.",
              "- Owner, baseline, P&L line and date to prove for each goal: 04_value_claims.csv. Every input with its range, type and source: 04_assumptions.csv; "
              "a finance reader can change a save rate or a cost in 04_sizing_workbook.xlsx (Calculator sheet).", ""]
    return "\n".join(lines)


def _n(value) -> str:
    try:
        return "{:,}".format(int(round(float(value))))
    except (TypeError, ValueError):
        return "n/a"
