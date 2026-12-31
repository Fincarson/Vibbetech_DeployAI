"""The one-page opening of Part 6 (06_pilot_summary.md): the case's six headings, the one ask, and what starts at once.

markdown(tables, cfg) -> str. tables: past, harm, cells, budget, power, impact, stop, calendar, risks, goal2 (04_goal2_upsell),
    campaigns (05_campaigns), dates, power_text. Every number is read from a 06_ table or the named Part 4 and 5 tables;
    measured, estimated and credited are labelled.
HEADINGS: the exact headings the case wording for Part 6 asks for, in order, then the ask and the "starts at once" list.
"""

HEADINGS = ["What past campaigns really earned", "The 90-day pilot: what it costs", "Expected NT$ impact", "Break-even", "Risks", "How we will measure it",
            "The one decision we ask Vivian to make", "What starts at once without the pilot"]


def _n(value) -> str:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    if v != v:
        return "n/a"
    return ("minus NT$" if v < 0 else "NT$") + "{:,}".format(int(round(abs(v))))


def _c(value, digits=1) -> str:
    v = float(value)
    return ("{:,.%df}" % digits).format(v) if v == v else "n/a"


def markdown(t: dict, cfg: dict) -> str:
    past, harm, cells, budget, power, impact, stop, cal, risks = (t[k] for k in ("past", "harm", "cells", "budget", "power", "impact", "stop", "calendar", "risks"))
    dates = t["dates"]
    pilot_budget = float(cfg["facts"]["pilot_budget_twd"]["value"])
    all_row = past[(past["pool_kind"] == "all")].iloc[0]
    complete = past[past["pool"] == "window complete only"].iloc[0]
    by_obj = past[past["pool_kind"] == "objective"].set_index("pool")
    by_offer = past[past["pool_kind"] == "offer"].set_index("pool")
    elig = past[past["pool_kind"] == "eligible"].iloc[0]
    paid = past[past["pool_kind"] == "paid"]
    h = harm[harm["objective"] == "all"].iloc[0]
    b = budget.set_index(["campaign_id", "line", "scenario"])
    total = float(b.loc[("zz_pilot", "total", "reserved"), "amount_twd"])
    unreserved = float(b.loc[("zz_pilot", "unreserved", "remainder"), "amount_twd"])
    calls = float(b.loc[("zz_pilot", "calls per month", "reserved"), "amount_twd"])
    sup = float(b.loc[("zz_pilot", "suppression cost", "measured overlaps"), "amount_twd"])
    camp_totals = budget[(budget["line"] == "total") & (budget["scenario"] == "reserved") & (budget["campaign_id"] != "zz_pilot")]
    sens_total = budget[(budget["campaign_id"] == "zz_pilot") & (budget["line"] == "total") & (budget["scenario"] != "reserved")]
    imp_total = impact[impact["arm"] == "pilot total"].iloc[0]
    imp_camp = impact[impact["arm"] == "campaign total"].set_index("campaign_id")
    grid_cols = [c for c in impact.columns if c.startswith("value_at_save_rate_")]
    planning = power[power["scenario"] == "planning base"].set_index("comparison")
    ret_cells = cells[cells["stratum"].isin(["call", "message"])]
    wb_cells = cells[cells["stratum"] == "win-back"]
    goal2 = t["goal2"]
    camps = t["campaigns"].set_index("campaign_id")
    regular = camps[camps["funding"] == "regular"]
    harm_rule = stop[stop["rule_no"] == 1].iloc[0]
    sign_total = "we cannot rule out break-even on the total" if float(all_row["caused_profit_low_twd"]) <= 0 <= float(all_row["caused_profit_high_twd"]) else (
        "the total is a loss on the whole range" if float(all_row["caused_profit_high_twd"]) < 0 else "the total is a gain on the whole range")
    roaming = by_obj.loc["roaming"]
    roaming_clear = "roaming clearly lost" if float(roaming["caused_profit_high_twd"]) < 0 else "roaming's range reaches zero"

    L = ["# Part 6: what past campaigns really earned, and the 90-day pilot (one page)", "",
         "Every number here is read from a table in this folder (06_*.csv, and the Part 3 to 5 tables they name). Measured means against a random held-back group; "
         "estimated means a model on measured inputs; credited means the campaign tool's figure with no control group.", ""]
    L += ["## " + HEADINGS[0], "",
          "Measured on the %d owned campaigns with a random held-back group (from July 2025): %s of %s contacted customers converted within 30 days (%.4f%%) against %s of %s held back (%.4f%%), "
          "a lift of %.4f points (95%% range %.4f to %.4f). So %.2f%% of the credited conversions were caused (range %.2f%% to %.2f%%, a customer-cluster bootstrap of %d resamples); "
          "window-complete contacts only: lift %.4f, %.2f%% caused (06_past_earned.csv)." % (
              int(all_row["campaigns"]), "{:,}".format(int(all_row["conv_treated"])), "{:,}".format(int(all_row["rows_treated"])), float(all_row["rate_treated_pct"]),
              "{:,}".format(int(all_row["conv_held"])), "{:,}".format(int(all_row["rows_held"])), float(all_row["rate_held_pct"]), float(all_row["lift_points"]), float(all_row["range_low"]),
              float(all_row["range_high"]), float(all_row["caused_share_pct"]), float(all_row["caused_share_low_pct"]), float(all_row["caused_share_high_pct"]), int(all_row["bootstrap_resamples"]),
              float(complete["lift_points"]), float(complete["caused_share_pct"])),
          "",
          "In money: spend %s; credited six-month profit %s; caused %s (range %s to %s); %d of %d campaigns lose money on credited figures, %d on caused. By objective, caused six-month profit: "
          "roaming %s (%d campaigns; range %s to %s), upsell %s (%d), win-back %s (%d). By offer: Plan upgrade %s, Data add-on %s, Comeback %s. In words: %s; %s." % (
              _n(all_row["spend_twd"]), _n(all_row["credited_profit_6m_twd"]), _n(all_row["caused_profit_6m_twd"]), _n(all_row["caused_profit_low_twd"]), _n(all_row["caused_profit_high_twd"]),
              int(all_row["campaigns_losing_credited"]), int(all_row["campaigns"]), int(all_row["campaigns_losing_caused"]),
              _n(roaming["caused_profit_6m_twd"]), int(roaming["campaigns"]), _n(roaming["caused_profit_low_twd"]), _n(roaming["caused_profit_high_twd"]),
              _n(by_obj.loc["upsell", "caused_profit_6m_twd"]), int(by_obj.loc["upsell", "campaigns"]), _n(by_obj.loc["winback", "caused_profit_6m_twd"]), int(by_obj.loc["winback", "campaigns"]),
              _n(by_offer.loc["plan_upgrade", "caused_profit_6m_twd"]), _n(by_offer.loc["data_add_on", "caused_profit_6m_twd"]), _n(by_offer.loc["comeback_offer", "caused_profit_6m_twd"]),
              sign_total, roaming_clear),
          "",
          "Plan upgrade among eligible customers: %.4f%% against %.4f%%, lift %.4f points (%.4f to %.4f), so about %.1f%% of eligible takers were caused and the rest received the discount for an "
          "upgrade they would have made. Contact did not raise churn: %.2f%% of contacted customers left within 90 days against %.2f%% held back, a difference of %+.2f points (range %+.2f to %+.2f, "
          "06_harm_check.csv); no harm detected, and a rise below about %.1f points cannot be ruled out. Paid acquisition (%d campaigns, %s spend) is credited only, with no held-back group, so it is "
          "not in this measure; the Google Search held-back test is how it gets measured." % (
              float(elig["rate_treated_pct"]), float(elig["rate_held_pct"]), float(elig["lift_points"]), float(elig["range_low"]), float(elig["range_high"]), float(elig["caused_share_pct"]),
              float(h["rate_treated_pct"]), float(h["rate_held_pct"]), float(h["difference_points"]), float(h["range_low"]), float(h["range_high"]), float(h["range_high"]),
              int(paid.iloc[0]["campaigns"]) if len(paid) else 0, _n(paid.iloc[0]["spend_twd"]) if len(paid) else "n/a"),
          "",
          "What stopped the team from knowing this: results were judged on credited figures, and the held-back groups Formosa has drawn since July 2025 were never read. Nobody failed; the "
          "comparison was simply never run.", ""]
    L += ["## " + HEADINGS[1], "",
          "One retention pilot measures the save rate against held-back groups in two contact strata, with a small win-back arm measured the same way (06_pilot_cells.csv):", ""]
    L.append("| Campaign | Stratum | Channel | Selected at scale | Held back | Contacted | Reserved |")
    L.append("|---|---|---|---:|---:|---:|---:|")
    for cid, sub in cells.groupby("campaign_id", sort=True):
        res = float(camp_totals.loc[camp_totals["campaign_id"] == cid, "amount_twd"].iloc[0])
        L.append("| %s | %s | %s | %s | %s | %s | %s |" % (cid, sub.iloc[0]["stratum"], sub.iloc[0]["channel"], _c(sub["selected"].sum()), _c(sub.loc[sub["arm"] == "held_back", "selected"].sum()),
                                                          _c(sub["contacted"].sum()), _n(res)))
    L += ["", "The pilot reserves %s of %s all in (06_pilot_budget.csv: calls at the high call cost, the Data boost at 100%% take-up, Comeback at the upper end of its measured take-up, "
          "creative from named campaigns, media %s, our fee %s). %s stays unreserved for moves under the stop rule (a ceiling, not a target). Calls: %s a month, the whole "
          "capacity, including care call-backs; at %s calls a month the pilot would reserve %s. The suppression of pilot customers from other retention and upsell sends costs "
          "%s at measured values (the overlaps are counted, not assumed)." % (
              _n(total), _n(pilot_budget), _n(b.loc[("zz_pilot", "media", "reserved"), "amount_twd"]), _n(b.loc[("zz_pilot", "fee", "reserved"), "amount_twd"]), _n(unreserved),
              "{:,}".format(int(round(calls))), "{:,}".format(int(cfg["pilot"]["call_cap_sensitivity"])), _n(sens_total.iloc[0]["amount_twd"]) if len(sens_total) else "n/a", _n(sup)), ""]
    grid_txt = "; ".join("%s%% save rate %s" % (c.split("_")[4], _n(imp_total[c])) for c in grid_cols)
    L += ["## " + HEADINGS[2], "",
          "Estimated, as a range over save rates and never one assumed rate (06_expected_impact.csv; the six-month-credit margin net of every cost for the customers the pilot treats in 90 days): "
          "%s; at the Part 4 low, base and high inputs %s, %s and %s. The expected loss at the low end is %s, and what it buys is written per cell: the save rate of a care contact on each "
          "channel, whether the Data boost pays, and the caused share of win-back returns. The full-scale annual value stays in Part 4's own column (Goal 1 %s to %s a year, base %s) and is never "
          "added to the pilot's figure." % (
              grid_txt, _n(imp_total["part4_low_twd"]), _n(imp_total["part4_base_twd"]), _n(imp_total["part4_high_twd"]), _n(imp_total["expected_loss_at_low_twd"]),
              _n(imp_camp.loc[imp_camp.index[0], "full_scale_annual_part4_low_twd"]), _n(imp_camp.loc[imp_camp.index[0], "full_scale_annual_part4_high_twd"]), _n(imp_camp.loc[imp_camp.index[0], "full_scale_annual_part4_base_twd"])), ""]
    L += ["## " + HEADINGS[3], ""]
    L.append("| Comparison | n each side | Detectable drop (points, 80% power) | Break-even (points) | Break-even save rate | Can the pilot detect it |")
    L.append("|---|---:|---:|---:|---:|---|")
    for name, r in planning.iterrows():
        L.append("| %s | %s against %s | %.2f | %.2f | %s | %s |" % (name, _c(r["n_a"]), _c(r["n_b"]), float(r["detectable_drop_points"]), float(r["break_even_points"]),
                                                                    ("%.2f%%" % float(r["break_even_save_rate_pct"])) if float(r["break_even_save_rate_pct"]) == float(r["break_even_save_rate_pct"]) else "n/a",
                                                                    "yes" if bool(r["can_detect_break_even"]) else "no"))
    L += ["", "Break-evens are the Part 4 formulas restated in churn points at the pilot's own planning base churn (06_power.csv, 06_base_churn.csv). %s" % t["power_text"], ""]
    L += ["## " + HEADINGS[4], ""]
    for _, r in risks.head(6).iterrows():
        L.append("- %s: %s. Caught by stop rule %s." % (r["risk"], r["mitigation"], r["stop_rule_that_catches_it"]))
    L += ["- The full list of %d risks, with how likely each is and its owner, is in 06_risks.csv." % len(risks), ""]
    L += ["## " + HEADINGS[5], "",
          "Held-back groups in every cell, drawn before the send with a stable hash and the run seed; the primary metric is churn to day 90 by assigned arm (intention to treat), win-back "
          "returns within 30 days; the save rate is (churn held back minus churn treated) / churn held back. Stop rules written before launch (06_stop_rules.csv): harm (weekly from week %d, "
          "a simulated boundary with a %.1f%% false-alarm rate across all arms and looks), group sizes, budget (daily), calls, no early success, day 90, and where freed money goes. "
          "Readout dates: first sends %s, last contact %s, the decision read on day %d (%s), the six-month credit on %s (06_calendar.csv). Owners (proposed, Formosa named none): the "
          "call-centre lead owns the daily call list, a campaign manager owns the pilot and the Monday review, finance owns the readout draw and the six-month credit, Vivian approves the "
          "test card (06_test_card.md). The readout tool (`python run.py pilot-readout OUTCOMES.csv`) turns the daily records into the weekly scorecard and the day-90 readout; "
          "06_readout_demo_SIMULATED.md shows the format on simulated data only." % (
              int(cfg["pilot"]["harm_first_look_week"]), 100 * float(harm_rule["simulated_false_alarm_rate"]), dates["first_send"], dates["last_send"], int(dates["pilot_days"]), dates["day90"],
              dates["credit_read"]), ""]
    call_cells, msg_cells = ret_cells[ret_cells["stratum"] == "call"], ret_cells[ret_cells["stratum"] == "message"]
    L += ["## " + HEADINGS[6], "",
          "Approve the pilot as written in the test card: %s reserved of %s, %s postpaid customers selected in the call stratum and %s in the message stratum (%s and %s of them held back) and "
          "%s former customers in the win-back arm (%s held back), %s calls a month, first sends %s, the decision read on %s, with tracking of the first wave to %s for the six-month credit." % (
              _n(total), _n(pilot_budget), _c(call_cells["selected"].sum()), _c(msg_cells["selected"].sum()), _c(call_cells.loc[call_cells["arm"] == "held_back", "selected"].sum()),
              _c(msg_cells.loc[msg_cells["arm"] == "held_back", "selected"].sum()), _c(wb_cells["selected"].sum()), _c(wb_cells.loc[wb_cells["arm"] == "held_back", "selected"].sum()),
              "{:,}".format(int(round(calls))), dates["first_send"], dates["day90"], dates["credit_read"]), ""]
    stops = goal2[goal2["item"].str.startswith("stop") & (goal2["scenario"] == "base")]
    stop_txt = "; ".join("%s: %s a year (measured against held-back groups)" % (r["item"], _n(r["value_twd"])) for _, r in stops.iterrows())
    L += ["## " + HEADINGS[7], "",
          "From day 1, with no pilot money: %s (04_goal2_upsell.csv). The Plan upgrade goes only to eligible basic customers (%s: %s contacts, %s reserved from the regular budget, "
          "Formosa's usual 20%% held back; its lift is measured already). The Google Search held-back test runs on existing search spend (%s: alternate weeks on and off, fixed before launch, "
          "%s reserved from the regular budget), because paid results today are credited only. Each keeps the engine's checks and a held-back group." % (
              stop_txt, "B2" if "B2_upsell_plan_upgrade" in regular.index else "n/a", _c(regular.loc["B2_upsell_plan_upgrade", "contacts"], 0) if "B2_upsell_plan_upgrade" in regular.index else "n/a",
              _n(regular.loc["B2_upsell_plan_upgrade", "reserved_total_twd"]) if "B2_upsell_plan_upgrade" in regular.index else "n/a",
              "B4" if "B4_acquire_google_test" in regular.index else "n/a", _n(regular.loc["B4_acquire_google_test", "reserved_total_twd"]) if "B4_acquire_google_test" in regular.index else "n/a"), ""]
    return "\n".join(L)
