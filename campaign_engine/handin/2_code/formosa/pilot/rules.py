"""Stop rules, the harm boundary, the calendar, the risks and the test card (Part 6, step G).

harm_boundary(cells, base_churn, cfg) -> (06_harm_boundary.csv rows, {arm: z boundary}, achieved false-alarm rate):
    a seeded numpy simulation of [pilot] harm_simulation_runs runs of the planned retention cells under no effect
    (the planning base churn as a constant daily hazard; weekly assignment cohorts over the send window; weekly
    looks from [pilot] harm_first_look_week to day 90, each on everything assigned so far). Per arm the boundary is
    the quantile of the maximum z over looks that gives at most 1/arms of the family-wise false-alarm budget
    (Bonferroni across arms); the achieved rate (any arm, any look) is reported and must stay at or under the budget.
stop_rules(cfg, budget, boundary, false_alarm, cells, dates) -> 06_stop_rules.csv rows (section 5.4 of the plan).
calendar(cfg, dates) -> 06_calendar.csv rows: day, date, what happens, what data exists then.
risks(cfg, power, boundary) -> 06_risks.csv rows.
test_card(...) -> the one-page pre-registration (06_test_card.md), every number read from the tables.
pilot_dates(cfg, campaigns) -> {day1, first_send, last_send, day90, credit_read, send_window_days}.
"""
import datetime as dt

import numpy as np
import pandas as pd

from formosa.analysis.common import r2, r4
from formosa.engine import arms

HARM_COLUMNS = ["arm", "stratum", "held_back_cell", "look", "week", "day", "date", "assigned_by_look_arm", "assigned_by_look_held", "boundary_z", "threshold_points",
                "false_alarm_budget_arm", "simulated_false_alarm_arm", "simulated_false_alarm_any", "runs", "basis", "note"]
STOP_COLUMNS = ["rule_no", "rule", "trigger", "threshold", "simulated_false_alarm_rate", "cadence", "data_source_and_timing", "action", "where_freed_money_goes", "basis", "note"]
CALENDAR_COLUMNS = ["day", "date", "what_happens", "what_data_exists", "owner"]
RISK_COLUMNS = ["risk", "how_likely", "what_it_would_do", "mitigation", "owner", "stop_rule_that_catches_it"]
OWNERS = {"call": "the call-centre lead (daily call list and call log)", "manager": "a campaign manager in Vivian's team (the pilot, the Monday review, the brand check of every send)",
          "finance": "finance (the readout draw of about 20 records a month, the definitions, the six-month credit)", "vivian": "Vivian (approves the test card and any move above the stop rules)"}
REPORTING = ("daily from Formosa's own channels: sent and delivered, opens on LINE, email and app push only, clicks or replies, call conversations; offer acceptances and cancellations "
             "daily for contacted and held-back customers alike; the ad platforms daily; retail weekly; an owned send's full 30-day result about a month after it; the six-month credit "
             "after six months (client answers, rounds 2 and 3)")


def pilot_dates(cfg: dict, campaigns: pd.DataFrame) -> dict:
    day1 = cfg["facts"]["today"]["value"]
    days = int(cfg["facts"]["pilot_days"]["value"])
    pilot = campaigns[campaigns["funding"] == "pilot"]
    first = min(pilot["first_send"]) if len(pilot) else (day1 + dt.timedelta(days=int(cfg["engine"]["setup_lead_days"]))).isoformat()
    last = max(pilot["last_send"]) if len(pilot) else first
    day90 = day1 + dt.timedelta(days=days - 1)
    months = int(cfg["facts"]["credit_months"]["value"])
    year, month = day90.year, day90.month + months - 1
    year, month = year + (month - 1) // 12, (month - 1) % 12 + 1
    first_next = dt.date(year + (month // 12), month % 12 + 1, 1)
    return {"day1": day1.isoformat(), "first_send": first, "last_send": last, "day90": day90.isoformat(), "credit_read": (first_next - dt.timedelta(days=1)).isoformat(),
            "send_window_days": arms.send_window_days(first, last), "pilot_days": days}


def _day(dates: dict, iso: str) -> int:
    return (dt.date.fromisoformat(iso) - dt.date.fromisoformat(dates["day1"])).days + 1


def mondays(dates: dict) -> list:
    """Every Monday from day 1 to day 90 as (day number, date)."""
    start, end = dt.date.fromisoformat(dates["day1"]), dt.date.fromisoformat(dates["day90"])
    out = []
    d = start + dt.timedelta(days=(7 - start.weekday()) % 7)
    while d <= end:
        out.append(((d - start).days + 1, d.isoformat()))
        d += dt.timedelta(days=7)
    return out


def harm_arms(cells: pd.DataFrame) -> list:
    """[(arm label, stratum, held-back cell, n_arm, n_held)] for the retention arms the weekly harm check covers."""
    out = []
    for stratum in ("call", "message"):
        sub = cells[cells["stratum"] == stratum]
        if not len(sub):
            continue
        care = float(sub.loc[sub["arm"] == "care_only", "selected"].sum())
        held = float(sub.loc[sub["arm"] == "held_back", "selected"].sum())
        boost = float(sub.loc[(sub["arm"] == "care_boost") & (sub["eligibility"] == arms.ELIGIBLE), "selected"].sum())
        held_e = float(sub.loc[(sub["arm"] == "held_back") & (sub["eligibility"] == arms.ELIGIBLE), "selected"].sum())
        out.append(("%s_care_only" % stratum, stratum, "all held back", care, held))
        out.append(("%s_care_boost" % stratum, stratum, "held back, boost-eligible cell", boost, held_e))
    return out


def harm_boundary(cells: pd.DataFrame, base_churn_p0: float, cfg: dict, dates: dict) -> tuple:
    runs = int(cfg["pilot"]["harm_simulation_runs"])
    alpha = float(cfg["pilot"]["harm_false_alarm_max"])
    first_week = int(cfg["pilot"]["harm_first_look_week"])
    rng = np.random.default_rng(int(cfg["run"]["seed"]))
    window = int(dates["send_window_days"])
    first_day = _day(dates, dates["first_send"])
    cohort_days = list(range(first_day, first_day + window, 7))  # weekly assignment cohorts over the send window
    looks = [(day, date) for day, date in mondays(dates) if day >= 7 * (first_week - 1) + 1 and day > first_day]
    if not looks or looks[-1][0] != int(dates["pilot_days"]):
        looks.append((int(dates["pilot_days"]), dates["day90"]))
    hazard = 1.0 - (1.0 - float(base_churn_p0)) ** (1.0 / float(cfg["pilot"]["planning_window_days"]))
    arm_list = harm_arms(cells)
    per_arm_alpha = alpha / len(arm_list) if arm_list else alpha

    def simulate(n_total: float) -> tuple:
        """Cumulative churned (runs x looks) and assigned (looks,) for a group of n_total customers in weekly cohorts."""
        sizes = np.full(len(cohort_days), n_total / len(cohort_days))
        churned = np.zeros((runs, len(looks)))
        assigned = np.zeros(len(looks))
        for size, a_day in zip(sizes, cohort_days):
            n = int(round(size))
            alive = np.full(runs, n)
            done = np.zeros(runs, dtype=np.int64)
            prev = 0
            for k, (day, _) in enumerate(looks):
                exposure = max(0, day - a_day)
                if day >= a_day:
                    assigned[k] += n
                q = 1.0 - (1.0 - hazard) ** (exposure - prev) if exposure > prev else 0.0
                new = rng.binomial(alive, q) if q > 0 else np.zeros(runs, dtype=np.int64)
                done = done + new
                alive = alive - new
                prev = max(prev, exposure)
                churned[:, k] += done
        return churned, assigned

    rows = []
    boundaries = {}
    max_z = {}
    for label, stratum, held_cell, n_arm, n_held in arm_list:
        c_t, a_t = simulate(n_arm)
        c_h, a_h = simulate(n_held)
        with np.errstate(divide="ignore", invalid="ignore"):
            p_t = c_t / np.maximum(a_t, 1)
            p_h = c_h / np.maximum(a_h, 1)
            pooled = (c_t + c_h) / np.maximum(a_t + a_h, 1)
            se = np.sqrt(pooled * (1 - pooled) * (1 / np.maximum(a_t, 1) + 1 / np.maximum(a_h, 1)))
            z = np.where(se > 0, (p_t - p_h) / np.where(se > 0, se, 1), 0.0)
        zmax = z.max(axis=1)
        boundary = float(np.quantile(zmax, 1 - per_arm_alpha))
        boundaries[label] = boundary
        max_z[label] = zmax
        arm_rate = float((zmax > boundary).mean())
        for k, (day, date) in enumerate(looks):
            p0 = min(1.0, 1 - (1 - hazard) ** max(1, day - first_day))
            se_k = np.sqrt(p0 * (1 - p0) * (1 / max(a_t[k], 1) + 1 / max(a_h[k], 1)))
            rows.append({"arm": label, "stratum": stratum, "held_back_cell": held_cell, "look": k + 1, "week": (day - 1) // 7 + 1, "day": day, "date": date,
                         "assigned_by_look_arm": r2(a_t[k]), "assigned_by_look_held": r2(a_h[k]), "boundary_z": r4(boundary), "threshold_points": r2(100 * boundary * se_k),
                         "false_alarm_budget_arm": r4(per_arm_alpha), "simulated_false_alarm_arm": r4(arm_rate), "simulated_false_alarm_any": float("nan"), "runs": runs,
                         "basis": "simulated under no effect", "note": ""})
    any_rate = float(np.mean(np.any(np.stack([max_z[k] > boundaries[k] for k in boundaries], axis=1), axis=1))) if boundaries else float("nan")
    for r in rows:
        r["simulated_false_alarm_any"] = r4(any_rate)
        r["note"] = ("stop the arm at a look when z = (churn arm - churn held back) / its standard error exceeds the boundary; threshold_points is the same boundary in churn "
                     "points at the expected counts of that look; %d runs, planning base churn %.4f as a constant daily hazard, weekly cohorts over the %d-day send window, "
                     "Bonferroni across %d arms (budget %.4f each); any-arm false-alarm rate %.4f against the %.2f allowed" % (
                         runs, float(base_churn_p0), window, len(arm_list), per_arm_alpha, any_rate, alpha))
    return pd.DataFrame(rows, columns=HARM_COLUMNS), boundaries, any_rate


def stop_rules(cfg: dict, budget: pd.DataFrame, boundaries: dict, false_alarm: float, dates: dict, campaigns: pd.DataFrame) -> pd.DataFrame:
    pilot_budget = float(cfg["facts"]["pilot_budget_twd"]["value"])
    call_cap = int(cfg["facts"]["call_cap_per_month"]["value"])
    total = budget[(budget["campaign_id"] == "zz_pilot") & (budget["line"] == "total") & (budget["scenario"] == "reserved")]
    reserved = float(total.iloc[0]["amount_twd"]) if len(total) else float("nan")
    unreserved = pilot_budget - reserved
    per_camp = "; ".join("%s NT$%s" % (r["campaign_id"], "{:,}".format(int(round(float(r["reserved_total_twd"]))))) for _, r in campaigns[campaigns["funding"] == "pilot"].iterrows())
    bz = "; ".join("%s z > %.2f" % (k, v) for k, v in boundaries.items())
    mismatch_p = float(cfg["pilot"]["sample_ratio_mismatch_p"])
    from formosa.pilot.budget import FREED_MONEY_ORDER

    rows = [
        {"rule_no": 1, "rule": "harm", "trigger": "an arm's churn exceeds its held-back group's by more than the boundary", "threshold": bz,
         "simulated_false_alarm_rate": r4(false_alarm), "cadence": "weekly from week %d, at the Monday review" % int(cfg["pilot"]["harm_first_look_week"]),
         "data_source_and_timing": "daily cancellation records for contacted and held-back customers (client round 2, answer 5); every look uses everyone assigned so far",
         "action": "pause that arm's sends; the held-back comparison continues for the customers already assigned", "where_freed_money_goes": FREED_MONEY_ORDER,
         "basis": "simulated boundary (06_harm_boundary.csv)", "note": "the boundary comes from a seeded simulation of the planned cells under no effect so the chance of any false stop across all arms and looks is at most %.0f%%; "
                                                                        "a stop for harm is the one early stop that protects customers" % (100 * float(cfg["pilot"]["harm_false_alarm_max"]))},
        {"rule_no": 2, "rule": "group sizes", "trigger": "a sample-ratio mismatch on the assigned counts against the planned weights", "threshold": "chi-square p below %s" % mismatch_p,
         "simulated_false_alarm_rate": float("nan"), "cadence": "weekly", "data_source_and_timing": "the assignment file (sub_id, campaign, stratum, cell, arm), daily",
         "action": "halt the readout until the assignment is checked; no result is read on a mismatched cell", "where_freed_money_goes": "nothing moves",
         "basis": "chi-square goodness of fit", "note": "a mismatch means the draw or the send list is broken, not that the campaign failed"},
        {"rule_no": 3, "rule": "budget", "trigger": "committed cost (calls made, sends, offers booked) reaches a campaign's reservation, or the pilot reaches NT$%s" % "{:,}".format(int(pilot_budget)),
         "threshold": "per campaign: %s; pilot: NT$%s reserved, NT$%s unreserved" % (per_camp, "{:,}".format(int(round(reserved))), "{:,}".format(int(round(unreserved)))),
         "simulated_false_alarm_rate": float("nan"), "cadence": "daily", "data_source_and_timing": "the call log, the send log and the booked offers, daily",
         "action": "stop offers in that campaign at its reservation (care contacts may continue, they cost only the send); the whole pilot stops at NT$%s (above that, the CFO decides)" % "{:,}".format(int(pilot_budget)),
         "where_freed_money_goes": "n/a (the cap)", "basis": "fact sheet: NT$2.5 million all in", "note": "offers are reserved at 100%% take-up for the Data boost, so the budget trigger is unlikely to fire before the plan ends"},
        {"rule_no": 4, "rule": "calls", "trigger": "calls a month, including care call-backs, reach the call centre's cap", "threshold": "%s calls a month" % "{:,}".format(call_cap),
         "simulated_false_alarm_rate": float("nan"), "cadence": "weekly", "data_source_and_timing": "the call log, daily", "action": "the call list for the rest of the month is cut to the cap; nobody assigned is dropped (intention to treat)",
         "where_freed_money_goes": "n/a", "basis": "fact sheet: about 2,000 outbound calls a month, including care call-backs", "note": "the %s-call sensitivity in 06_pilot_budget.csv and 06_power.csv shows the pilot if call-backs need a quarter" % "{:,}".format(int(cfg["pilot"]["call_cap_sensitivity"]))},
        {"rule_no": 5, "rule": "no early success", "trigger": "never: success and no effect are judged only at day 90 on closed cohorts", "threshold": "n/a",
         "simulated_false_alarm_rate": float("nan"), "cadence": "day 90 (%s)" % dates["day90"], "data_source_and_timing": "cancellations and booked offers to day 90; returns within 30 days of each send",
         "action": "a weekly look never declares a winner and never moves money towards an arm that looks good", "where_freed_money_goes": "n/a", "basis": "pre-registered decision rule",
         "note": "weekly checks with ordinary p-values would raise false alarms many times over; harm and budget can stop early, success cannot"},
        {"rule_no": 6, "rule": "maximum run time", "trigger": "day %d" % int(dates["pilot_days"]), "threshold": "last contact %s; decision read %s" % (dates["last_send"], dates["day90"]),
         "simulated_false_alarm_rate": float("nan"), "cadence": "once", "data_source_and_timing": "the calendar", "action": "no new assignment after the last send; the day-90 read closes the pilot; the first wave is followed to %s for the six-month credit" % dates["credit_read"],
         "where_freed_money_goes": "unspent reserve is released", "basis": "the 90-day pilot", "note": "every contact's 30-day window closes before day 90"},
        {"rule_no": 7, "rule": "freed money", "trigger": "a paused arm (rule 1) or an unspent reservation", "threshold": "inside NT$%s" % "{:,}".format(int(pilot_budget)),
         "simulated_false_alarm_rate": float("nan"), "cadence": "when a stop fires", "data_source_and_timing": "the ledger (06_pilot_budget.csv)",
         "action": "the money moves without new approval to a named approved campaign", "where_freed_money_goes": "first %s" % FREED_MONEY_ORDER,
         "basis": "client round 2, answer 2", "note": "written before launch so the move needs no new approval; spending above NT$%s needs the CFO" % "{:,}".format(int(pilot_budget))},
    ]
    return pd.DataFrame(rows, columns=STOP_COLUMNS)


def calendar(cfg: dict, dates: dict) -> pd.DataFrame:
    rows = [{"day": 1, "date": dates["day1"], "what_happens": "setup: the test card is signed, the daily audience refresh starts, the send lists and the suppression list are built, the brand check of every send",
             "what_data_exists": "the data pull of 1 Jul 2026; no pilot outcome yet", "owner": OWNERS["manager"] + "; " + OWNERS["vivian"]},
            {"day": _day(dates, dates["first_send"]), "date": dates["first_send"], "what_happens": "first sends and first calls (the %d-day setup lead time); assignment by cell and arm, recorded with the seed" % int(cfg["engine"]["setup_lead_days"]),
             "what_data_exists": "the assignment file; daily sends, deliveries, conversations, acceptances and cancellations from this day", "owner": OWNERS["call"] + "; " + OWNERS["manager"]}]
    first_look = int(cfg["pilot"]["harm_first_look_week"])
    for day, date in mondays(dates):
        if day < _day(dates, dates["first_send"]):
            continue
        week = (day - 1) // 7 + 1
        what = "Monday 30-minute pilot review: group sizes (rule 2), spend against reservation (rule 3), calls used (rule 4), data delays"
        if week >= first_look:
            what += "; the harm check (rule 1)"
        if day == int(dates["pilot_days"]):
            what = "day 90: the decision read on closed cohorts (the pre-registered rule); the Monday review"
        rows.append({"day": day, "date": date, "what_happens": what, "what_data_exists": "daily records to the day before; an owned send's full 30-day result only for contacts at least 30 days old",
                     "owner": OWNERS["manager"] + ("; " + OWNERS["finance"] if day == int(dates["pilot_days"]) else "")})
    rows.append({"day": _day(dates, dates["last_send"]), "date": dates["last_send"], "what_happens": "last contact: every 30-day window closes before day 90", "what_data_exists": "as above",
                 "owner": OWNERS["call"] + "; " + OWNERS["manager"]})
    rows.append({"day": int(dates["pilot_days"]), "date": dates["day90"], "what_happens": "the decision read: care against held back per stratum, boost against care, win-back returns; the one decision for Vivian",
                 "what_data_exists": "cancellations to day 90 for every assigned customer; returns within 30 days of every send; booked offers", "owner": OWNERS["finance"] + "; " + OWNERS["vivian"]})
    credit_day = _day(dates, dates["credit_read"])
    rows.append({"day": credit_day, "date": dates["credit_read"], "what_happens": "the six-month credit read on the first wave and its held-back group (a projection until then)",
                 "what_data_exists": "six calendar months of revenue from each kept customer, net of reversals", "owner": OWNERS["finance"]})
    return pd.DataFrame(rows, columns=CALENDAR_COLUMNS).sort_values(["day", "what_happens"], kind="mergesort").reset_index(drop=True)


def risks(cfg: dict, power: pd.DataFrame, impact: pd.DataFrame) -> pd.DataFrame:
    planning = power[power["scenario"].str.startswith("planning base")]
    care_be = ", ".join("%.2f" % float(v) for v in planning.loc[planning["arm_a"] == "care_only", "break_even_points"])
    loss = impact[impact["arm"] == "pilot total"]
    loss_txt = "minus NT$%s" % "{:,}".format(int(round(abs(float(loss.iloc[0]["expected_loss_at_low_twd"]))))) if len(loss) else "n/a"
    sens = "{:,}".format(int(cfg["pilot"]["call_cap_sensitivity"]))
    rows = [
        ("the save rate is near zero (the pilot's whole point)", "unknown: Formosa has never run retention; the fact sheet says the save rate is unknown",
         "the care arms churn like the held-back group; the expected loss at the Part 4 low end is %s (06_expected_impact.csv) and the care-only break-even of %s points cannot be detected" % (loss_txt, care_be),
         "the day-90 read says what the pilot rules out; a null result is a result (what we learn is written per cell); the money is reserved, not spent", OWNERS["manager"], "5 (judged at day 90)"),
        ("the contact harms (a call or message pushes a wavering customer out)", "possible: a plan-upgrade call raised churn in a published field test; past Formosa contacts showed no harm (06_harm_check.csv)",
         "more churn in a contacted arm than in its held-back group", "weekly harm check against a simulated boundary; pause the arm", OWNERS["manager"], "1 (harm)"),
        ("Data boost take-up exhausts the budget", "unlikely: the boost is reserved at 100% take-up", "offers booked beyond the reservation", "committed cost tracked daily; offers stop at the reservation", OWNERS["finance"], "3 (budget)"),
        ("care call-backs share the 2,000 calls", "likely in part: the fact sheet counts call-backs in the cap", "fewer pilot calls than planned; the call stratum shrinks",
         "the %s-call sensitivity is pre-computed (cells, budget, power); the message stratum takes the overflow" % sens, OWNERS["call"], "4 (calls)"),
        ("contamination: renewal pushes or reactive offers reach held-back customers", "possible: broad renewal pushes run outside campaigns.csv; support may offer a deal when a customer calls",
         "the held-back group gets some care, which shrinks the measured effect (never inflates it)", "the suppression list covers both groups for 90 days; intention to treat; reactive offers are logged and reported",
         OWNERS["manager"], "none (reported at day 90)"),
        ("non-payment churn dilutes the effect", "certain in part: the data do not split voluntary from non-payment churn (client round 1)", "a care contact cannot keep a non-payer, so the measured drop is smaller",
         "shown at 0% and 20% non-payment in Part 4; the pilot measures the blend", OWNERS["finance"], "none (a stated assumption)"),
        ("seasonality and regression to the mean", "certain: customers picked on a recent note change on their own; no July to September history exists", "a before-and-after comparison would mislead",
         "only the concurrent held-back group handles both; no before-and-after figure is ever quoted", OWNERS["finance"], "none (the design)"),
        ("the 30-day reporting delay", "certain: an owned send's full result is known about a month later (client round 3)", "an early look reads unfinished windows",
         "cohorts are read only when closed; the harm look uses churn to date for both groups alike", OWNERS["manager"], "5 (no early success)"),
        ("latest-value contract_end (renewal eligibility unreliable)", "certain: 221 impossible values; blanks count as out of contract", "a wrong offer on the call", "the Data boost needs no contract check; renewal eligibility is confirmed on the call if ever offered",
         OWNERS["call"], "none (eligibility in code)"),
        ("no per-customer consent flags", "certain: the fact sheet gives channel shares only", "a message reaches someone without consent", "check Formosa's consent list at send time (on every send list)", OWNERS["manager"], "none (operational)"),
        ("win-back's past evidence rests on 1 held-back conversion", "certain: the Comeback lift range spans a loss", "the win-back arm may lose money", "its own held-back group (one in five) measures it; expected loss shown", OWNERS["manager"], "3 (budget)"),
        ("fairness of holding customers back", "a question Vivian or finance may raise", "a held-back customer who would have stayed with a call leaves",
         "held back only while it is genuinely uncertain whether contact helps; bill complaints and life events get care, never a hold on service; released once the evidence is clear", OWNERS["vivian"], "5 and 6 (the plan ends)"),
        ("Taiwan's marketing-message rules are not checked by the code", "certain: the code checks the brand guide and the fact sheet only", "a send that breaks a rule", "the brand check by Vivian's team before every send; legal reviews the footer and the consent list",
         OWNERS["manager"], "none (operational)"),
    ]
    return pd.DataFrame([dict(zip(RISK_COLUMNS, r)) for r in rows], columns=RISK_COLUMNS)


def _n(value) -> str:
    v = float(value)
    return ("minus NT$" if v < 0 else "NT$") + "{:,}".format(int(round(abs(v))))


def test_card(cfg: dict, dates: dict, cells: pd.DataFrame, budget: pd.DataFrame, power: pd.DataFrame, stop: pd.DataFrame, impact: pd.DataFrame, break_evens: pd.DataFrame,
              past: pd.DataFrame, boundaries: dict) -> str:
    pilot_budget = float(cfg["facts"]["pilot_budget_twd"]["value"])
    total = float(budget[(budget["campaign_id"] == "zz_pilot") & (budget["line"] == "total") & (budget["scenario"] == "reserved")].iloc[0]["amount_twd"])
    unreserved = float(budget[(budget["campaign_id"] == "zz_pilot") & (budget["line"] == "unreserved") & (budget["scenario"] == "remainder")].iloc[0]["amount_twd"])
    calls = float(budget[(budget["campaign_id"] == "zz_pilot") & (budget["line"] == "calls per month")].iloc[0]["amount_twd"])
    planning = power[power["scenario"] == "planning base"]
    be = {str(r["item"]): float(r["break_even"]) for _, r in break_evens[break_evens["scenario"] == "base"].iterrows()}
    s_care = be.get("care-only break-even save rate s_care*", float("nan"))
    s_boost = be.get("care plus Data boost break-even save rate s_boost*", float("nan"))
    wb = be.get("win-back break-even caused share of credited revenue", float("nan"))
    lines = ["# Pilot test card (pre-registration): the 90-day retention pilot", "",
             "Plan fixed on %s (day 1 of the pilot), before any send. Every number is read from the 06_ tables in this folder." % dates["day1"], "",
             "## Hypothesis", "",
             "A care contact keeps postpaid customers whose support notes say they may leave, and adding the Data boost keeps enough more to pay for it. The save rate is unknown "
             "(the fact sheet), so the pilot measures it against held-back groups in two contact strata (call, message), with a small win-back arm measured the same way.", "",
             "## Population and cells", ""]
    lines.append("| Campaign | Stratum | Channel | Eligibility cell | Arm | Selected at scale | Contacted at scale | Sample |")
    lines.append("|---|---|---|---|---|---:|---:|---:|")
    for _, c in cells.iterrows():
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %d |" % (c["campaign_id"], c["stratum"], c["channel"], c["eligibility"], c["arm"], "{:,.1f}".format(float(c["selected"])),
                                                                 "{:,.1f}".format(float(c["contacted"])), int(c["selected_sample"])))
    lines += ["", "Every flagged customer enters once, on the first day the audience rule picks them (active postpaid, a labelled leave note in the last 90 days, no family or business, "
              "prepaid out). The call centre's capacity takes the newest notes first; the rest with message consent form the message stratum; a customer is in one stratum only. "
              "Eligibility (boost-eligible or not: unlimited or unknown allowance, or a bill complaint) is fixed before randomization. Arms are drawn inside each cell with a stable "
              "hash of the customer id, the campaign id and the run seed, with equal weights (a held-back customer costs nothing, so the larger held-back group buys power for free); "
              "the win-back arm keeps one in five held back. Sends run %s to %s (%d days); the decision read is day %d, %s." % (
                  dates["first_send"], dates["last_send"], int(dates["send_window_days"]), int(dates["pilot_days"]), dates["day90"]), "",
              "## Primary metric and window", "",
              "Retention: left Formosa (a cancellation record, daily) between assignment and day 90, by assigned arm (intention to treat: everyone assigned counts, called or not, "
              "offer taken or not). Win-back: a returning contract within 30 days of the contact. Save rate, defined once: s = (churn held back minus churn treated) / churn held back, "
              "in the same cell and cohort.", "",
              "## Secondary metrics and guardrails", "",
              "Secondary: Data boost acceptance, churn among those who declined, care contacts, downgrades. Guardrails: churn of a contacted arm above its held-back group (harm), "
              "budget burn against reservation, calls a month, group sizes.", "",
              "## Analysis", "",
              "Intention to treat, by assigned arm, within each channel x eligibility x weekly-cohort cell, combined across cohorts with the Mantel-Haenszel risk difference (cohort "
              "weights fixed in advance), with Newcombe 95% intervals on the differences. Arms are compared inside a stratum only; call against message is descriptive, not randomized. "
              "Nothing recorded after the contact is adjusted for.", "",
              "## Decision rule (day %d)" % int(dates["pilot_days"]), "",
              "- Roll out care contacts on a channel if that stratum's care arm churns below its held-back group (the 95%% interval of the difference below zero) and the point "
              "estimate implies a save rate above s_care* = %.2f%%." % (100 * s_care),
              "- Add the Data boost only if care plus boost beats care alone by at least the boost break-even in churn points (the interval's lower end above zero for \"the boost "
              "helps\", the point estimate above the break-even for \"the boost pays\"); otherwise care only. s_boost* = %.2f%%." % (100 * s_boost),
              "- Continue win-back if the return lift's interval excludes zero and the implied caused share is above the break-even %.2f%%." % (100 * wb),
              "- A null result is a result: the readout says what each comparison rules out.", ""]
    lines += ["## Power at these sizes", "", "| Comparison | n each side | Detectable drop (points) | Break-even (points) | Can detect the break-even |", "|---|---:|---:|---:|---|"]
    for _, r in planning.iterrows():
        lines.append("| %s | %s against %s | %.2f | %.2f | %s |" % (r["comparison"], "{:,.1f}".format(float(r["n_a"])), "{:,.1f}".format(float(r["n_b"])), float(r["detectable_drop_points"]),
                                                                   float(r["break_even_points"]), "yes" if bool(r["can_detect_break_even"]) else "no"))
    lines += ["", "## Stop rules (written before launch)", ""]
    for _, r in stop.iterrows():
        lines.append("%d. %s: %s. Threshold: %s. Cadence: %s. Action: %s." % (int(r["rule_no"]), r["rule"], r["trigger"], r["threshold"], r["cadence"], r["action"]))
    lines += ["", "## Decision dates", "",
              "- Day 1 (%s): plan fixed. First sends day %d (%s). Last contact %s. Day %d (%s): the decision read. %s: the six-month credit read on the first wave (a projection until then)."
              % (dates["day1"], _day(dates, dates["first_send"]), dates["first_send"], dates["last_send"], int(dates["pilot_days"]), dates["day90"], dates["credit_read"]), "",
              "## Owners (proposed; Formosa named none)", ""]
    lines += ["- " + v for v in OWNERS.values()]
    lines += ["", "## Measurement contract with finance", "",
              "Count only outcomes the source system confirms (cancellation records, booked offers), net of reversals within 30 days; label every figure measured, estimated or "
              "credited; finance draws about 20 random records a month and traces them to the source system; the definitions above are agreed before launch.", "",
              "## Assumptions (stated, because the client did not answer)", "",
              "Tracking continues past day 90 to month 6 for the first wave (asked for in the ask); a kept customer for the six-month credit is an offer taker who stayed, with the "
              "everyone-retained sensitivity; the non-payment share of churn is shown at 0%% and 20%%; the 2,000 calls are all available to the pilot (sensitivity at %s); one dialled "
              "customer is one call; broad renewal pushes honour the suppression list; voluntary and non-payment churn are not split." % "{:,}".format(int(cfg["pilot"]["call_cap_sensitivity"])), "",
              "## Budget", "",
              "Reserved %s of %s (a card hold on the most the pilot could cost: offers at 100%% take-up, calls at the high call cost); %s stays unreserved for moves under stop rule 7; "
              "%s calls a month of the call centre's %s. Our fee is NT$0; the pilot buys no media." % (
                  _n(total), _n(pilot_budget), _n(unreserved), "{:,}".format(int(round(calls))), "{:,}".format(int(cfg["facts"]["call_cap_per_month"]["value"]))), "",
              "## Signatures", "",
              "- Approver: Vivian Hsu, CMO. Signature: ____________________  Date: __________",
              "- Owner: the campaign manager. Signature: ____________________  Date: __________",
              "- Finance: ____________________  Date: __________", "",
              "Plan fixed on %s. Changing a rule after this date is a new plan, not an amendment." % dates["day1"], ""]
    return "\n".join(lines)
