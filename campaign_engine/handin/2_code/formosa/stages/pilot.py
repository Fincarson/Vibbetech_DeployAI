"""Stage pilot (Part 6): what past campaigns really earned, with ranges, and the 90-day pilot.

Reads:  ctx.tables clean.customers, clean.campaigns, clean.contacts, notes.read, analysis.campaign_lift,
        analysis.campaign_money, analysis.contact_harm, analysis.acquisition_channels, sizing.register,
        sizing.break_evens, sizing.summary, sizing.goal2, engine.campaigns, engine.cells, engine.members.
Writes: ctx.tables pilot.past, pilot.cells, pilot.budget, pilot.power, pilot.impact, pilot.stop_rules, pilot.plan.
Files (prefix 06_): past_earned, pooling_check, harm_check, pilot_cells, balance_sample, pilot_budget, base_churn,
        power, expected_impact, harm_boundary, stop_rules, calendar, risks, test_card.md, pilot_plan.json,
        readout_demo_SIMULATED_outcomes.csv, readout_demo_SIMULATED_scorecard.csv, readout_demo_SIMULATED.csv,
        readout_demo_SIMULATED.md, pilot_summary.md, checks, and the charts chart_credited_vs_caused,
        chart_pilot_budget, chart_power, chart_pilot_timeline.
Headline numbers: pilot.reserved_twd, pilot.unreserved_twd, pilot.calls_per_month, pilot.selected_retention_at_scale,
        pilot.held_back_retention_at_scale, pilot.mde_call_boost_vs_care_points, pilot.breakeven_boost_over_care_points,
        past.caused_share_pct (and _low, _high), past.caused_profit_twd (and _low, _high), checks.part6_fail.
"""
import pandas as pd

from formosa.analysis import campaigns as camp_mod
from formosa.cleaning import rules as clean_rules
from formosa.cleaning.crosschecks import CHECK_COLUMNS, FAIL, INFO, PASS
from formosa.engine import arms
from formosa.pilot import budget as budget_mod
from formosa.pilot import design, impact, past, power, readout, rules
from formosa.pilot import summary as summary_mod
from formosa.report.charts import bar_chart, grouped_bar_chart, timeline_chart

READS = ("clean.customers", "clean.campaigns", "clean.contacts", "notes.read", "analysis.campaign_lift", "analysis.campaign_money", "analysis.contact_harm",
         "analysis.acquisition_channels", "sizing.register", "sizing.break_evens", "sizing.summary", "sizing.goal2", "engine.campaigns", "engine.cells", "engine.members")
WRITES = ("pilot.past", "pilot.cells", "pilot.budget", "pilot.power", "pilot.impact", "pilot.stop_rules", "pilot.plan")
STAGE = "pilot"
SOURCE_FOOT = "Source: 06_*.csv in this folder"


def run(ctx) -> dict:
    cfg = ctx.config
    T = ctx.tables
    customers, campaigns_clean, contacts, read = T["clean.customers"], T["clean.campaigns"], T["clean.contacts"], T["notes.read"]
    lift, money, harm_t, acq = T["analysis.campaign_lift"], T["analysis.campaign_money"], T["analysis.contact_harm"], T["analysis.acquisition_channels"]
    register, break_evens, page_one, goal2 = T["sizing.register"], T["sizing.break_evens"], T["sizing.summary"], T["sizing.goal2"]
    campaigns, cells_engine, members = T["engine.campaigns"], T["engine.cells"], T["engine.members"]

    # B. what past campaigns really earned, with ranges
    held = camp_mod.with_customers(camp_mod.held_back_rows(contacts, campaigns_clean), customers, ctx, "held-back rows to customers (pilot)")
    past_t, boots = past.past_earned(held, campaigns_clean, lift, money, acq, cfg)
    pooling_t = past.pooling_check(held, lift)
    harm_check_t = past.harm_check(harm_t)

    # C. cells, balance, suppression
    dates = rules.pilot_dates(cfg, campaigns)
    cells = design.pilot_cells(cells_engine, campaigns, cfg)
    balance = design.balance_sample(members, customers, cells, cfg, merge=ctx.merge)
    suppression = design.suppression_cost(members, campaigns, lift, campaigns_clean, cfg, register)

    # D. budget
    budget_t = budget_mod.budget_table(campaigns, cells, lift, register, suppression, cfg)

    # E. power
    base = power.base_churn(customers, read, cfg)
    p0 = float(base[base["planning_base"].astype(str) == "True"].iloc[0]["churn_pct"]) / 100
    cells_sens = _cells_at_call_cap(cells, campaigns, register, cfg)
    power_t = power.power_table(cells, base, register, break_evens, lift, cfg, cells_sens)
    power_text = power.power_paragraph(power_t)

    # F. impact
    impact_t = impact.impact_table(cells, campaigns, register, page_one, cfg)

    # G. stop rules, calendar, risks, test card
    harm_b, boundaries, any_rate = rules.harm_boundary(cells, p0, cfg, dates)
    stop_t = rules.stop_rules(cfg, budget_t, boundaries, any_rate, dates, campaigns)
    cal_t = rules.calendar(cfg, dates)
    risk_t = rules.risks(cfg, power_t, impact_t)
    card = rules.test_card(cfg, dates, cells, budget_t, power_t, stop_t, impact_t, break_evens, past_t, boundaries)

    # H. the plan file and the simulated demo
    plan = readout.plan_from_tables(cells, campaigns, register, break_evens, lift, boundaries, dates, cfg)
    demo = readout.generate_demo(plan, p0, cfg)
    demo_clean, _ = readout.clean_outcomes(demo)
    demo_score = readout.scorecard(demo_clean, plan, dates["day90"], 0, simulated=True)
    demo_read = readout.readout(demo_clean, plan, dates["day90"], simulated=True)
    demo_md = readout.markdown(demo_score, demo_read, dates["day90"], True, pd.DataFrame(columns=["reason"]))

    # I. summary, checks, files
    tables = {"past": past_t, "harm": harm_check_t, "cells": cells, "budget": budget_t, "power": power_t, "impact": impact_t, "stop": stop_t, "calendar": cal_t, "risks": risk_t,
              "goal2": goal2, "campaigns": campaigns, "dates": dates, "power_text": power_text}
    text = summary_mod.markdown(tables, cfg)
    checks = run_checks(ctx, past_t, lift, money, budget_t, cells, members, customers, balance, campaigns, harm_b, any_rate, demo, demo_score, demo_read, demo_md, card, text, cfg)

    for key, df in (("past", past_t), ("cells", cells), ("budget", budget_t), ("power", power_t), ("impact", impact_t), ("stop_rules", stop_t)):
        T["pilot." + key] = df
    T["pilot.plan"] = pd.DataFrame([{"key": k, "value": str(v)} for k, v in plan.to_dict().items() if k not in ("campaigns", "demo")])
    ctx.write_table("past_earned", past_t, sort_by=["pool_kind", "pool"])
    ctx.write_table("pooling_check", pooling_t, sort_by=["pool_kind", "pool"])
    ctx.write_table("harm_check", harm_check_t, sort_by="objective")
    ctx.write_table("pilot_cells", cells, sort_by=["campaign_id", "eligibility", "arm"])
    ctx.write_table("balance_sample", balance, sort_by=["campaign_id", "eligibility", "row_kind", "arm"])
    ctx.write_table("pilot_budget", budget_t, sort_by=["campaign_id", "line", "scenario"])
    ctx.write_table("base_churn", base, sort_by=["cutoff", "window_days"])
    ctx.write_table("power", power_t, sort_by=["scenario", "comparison"])
    ctx.write_table("expected_impact", impact_t, sort_by=["campaign_id", "eligibility", "arm"])
    ctx.write_table("harm_boundary", harm_b, sort_by=["arm", "look"])
    ctx.write_table("stop_rules", stop_t, sort_by="rule_no")
    ctx.write_table("calendar", cal_t, sort_by=["day", "what_happens"])
    ctx.write_table("risks", risk_t, sort_by="risk")
    ctx.write_markdown("test_card", card)
    ctx.write_data_json("pilot_plan", plan.to_dict())
    ctx.write_table("readout_demo_SIMULATED_outcomes", demo, sort_by=["campaign_id", "sub_id"])
    ctx.write_table("readout_demo_SIMULATED_scorecard", demo_score, sort_by="campaign_id")
    ctx.write_table("readout_demo_SIMULATED", demo_read, sort_by=["campaign_id", "comparison"])
    ctx.write_markdown("readout_demo_SIMULATED", demo_md)
    ctx.write_markdown("pilot_summary", text)
    ctx.write_table("checks", checks, sort_by=["table", "check"])
    write_charts(ctx, past_t, budget_t, power_t, cal_t, cfg)
    add_headline_numbers(ctx, past_t, budget_t, cells, power_t, checks)
    for _, row in checks[checks["status"] == FAIL].iterrows():
        ctx.logger.warning("Warning: check failed: %s (%s): %d rows, for example %s", row["check"], row["table"], row["rows_flagged"], row["example_keys"])
    all_row = past_t[past_t["pool_kind"] == "all"].iloc[0]
    total = budget_t[(budget_t["campaign_id"] == "zz_pilot") & (budget_t["line"] == "total") & (budget_t["scenario"] == "reserved")].iloc[0]
    ctx.logger.info("Pilot: past campaigns caused %.2f%% (%.2f%% to %.2f%%) of credited conversions, caused profit NT$%s (NT$%s to NT$%s); pilot reserves NT$%s of NT$%s in %d cells; "
                    "harm boundary false-alarm rate %.4f; %d checks (%d fail)"
                    % (float(all_row["caused_share_pct"]), float(all_row["caused_share_low_pct"]), float(all_row["caused_share_high_pct"]), "{:,}".format(int(all_row["caused_profit_6m_twd"])),
                       "{:,}".format(int(all_row["caused_profit_low_twd"])), "{:,}".format(int(all_row["caused_profit_high_twd"])), "{:,}".format(int(round(float(total["amount_twd"])))),
                       "{:,}".format(int(cfg["facts"]["pilot_budget_twd"]["value"])), len(cells), any_rate, len(checks), int((checks["status"] == FAIL).sum())))
    return {"rows_in": len(held) + len(members), "rows_out": len(past_t) + len(cells) + len(budget_t) + len(power_t) + len(impact_t)}


def _cells_at_call_cap(cells: pd.DataFrame, campaigns: pd.DataFrame, register: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """The pilot cells with the call stratum resized to [pilot] call_cap_sensitivity (the message and win-back cells unchanged)."""
    reg = dict(zip(register["id"], pd.to_numeric(register["base"], errors="coerce")))
    out = cells.copy()
    call = campaigns[(campaigns["funding"] == "pilot") & (campaigns["channel"] == clean_rules.CALL_CHANNEL)]
    if not len(call):
        return out
    c = call.iloc[0]
    cap_s = float(cfg["pilot"]["call_cap_sensitivity"])
    sizing = design.retention_sizing(cfg, cap_s * int(c["send_window_days"]) / arms.DAYS_PER_MONTH, float(c["eligible_share"]),
                                     float(reg["g2_send_cost_outbound_call_if_answered_converses"]), float(cfg["offers"][c["offer_id"]]["cost_twd"]), float(c["reserved_creative_twd"]),
                                     float(c["budget_cap_twd"]), reach=float(c["reachable_at_scale"]))
    for cell in sizing["cells"]:
        sel = (out["campaign_id"] == c["campaign_id"]) & (out["eligibility"] == cell["cell"]) & (out["arm"] == cell["arm"])
        out.loc[sel, "selected"] = round(cell["selected"], 2)
        out.loc[sel, "contacted"] = round(cell["selected"] if cell["arm"] != arms.HELD_BACK else 0.0, 2)
    return out


# ---------------------------------------------------------------- checks

def _row(check, table, rule, source, rows_checked, flagged, status=None, examples=()):
    flagged = int(flagged)
    if status is None:
        status = PASS if flagged == 0 else FAIL
    return {"check": check, "table": table, "rule": rule, "source": source, "rows_checked": int(rows_checked), "rows_flagged": flagged, "status": status,
            "example_keys": "; ".join(str(e) for e in list(examples)[:3])}


def run_checks(ctx, past_t, lift, money, budget_t, cells, members, customers, balance, campaigns, harm_b, any_rate, demo, demo_score, demo_read, demo_md, card, text, cfg) -> pd.DataFrame:
    rows = []
    all_row = past_t[past_t["pool_kind"] == "all"].iloc[0]
    l_all = lift[(lift["pool_kind"] == "all") & (lift["pool"] == "all held-back campaigns")].iloc[0]
    m_all = money[(money["group_kind"] == "total")].iloc[0]
    same = abs(float(all_row["caused_share_pct"]) - float(l_all["caused_share_pct"])) < 1e-9 and int(all_row["caused_profit_6m_twd"]) == int(m_all["caused_profit_6m_twd"])
    rows.append(_row("point estimates equal Part 3", "06_past_earned", "the caused share and the caused six-month profit of the all-campaigns row equal 03_campaign_lift.csv and 03_campaign_money.csv",
                     clean_rules.CHECK_WE_RAN, 2, int(not same)))
    with_range = past_t[past_t["caused_share_low_pct"].notna()]
    outside = with_range[~((with_range["caused_share_low_pct"] <= with_range["caused_share_pct"] + 1e-9) & (with_range["caused_share_pct"] <= with_range["caused_share_high_pct"] + 1e-9))]
    money_rows = past_t[past_t["caused_profit_low_twd"].notna()]
    outside_m = money_rows[~((money_rows["caused_profit_low_twd"] <= money_rows["caused_profit_6m_twd"]) & (money_rows["caused_profit_6m_twd"] <= money_rows["caused_profit_high_twd"]))]
    rows.append(_row("bootstrap ranges contain the point estimates", "06_past_earned", "low <= point <= high for every caused share and caused profit with a range", clean_rules.CHECK_WE_RAN,
                     len(with_range) + len(money_rows), len(outside) + len(outside_m), examples=list(outside["pool"]) + list(outside_m["pool"])))
    total = float(budget_t[(budget_t["campaign_id"] == "zz_pilot") & (budget_t["line"] == "total") & (budget_t["scenario"] == "reserved")].iloc[0]["amount_twd"])
    calls = float(budget_t[(budget_t["campaign_id"] == "zz_pilot") & (budget_t["line"] == "calls per month")].iloc[0]["amount_twd"])
    rows.append(_row("pilot reserved at most NT$2.5M and calls at most 2,000 a month", "06_pilot_budget", "reserved NT$%s of NT$%s; %s calls a month of %s" % (
        "{:,}".format(int(round(total))), "{:,}".format(int(cfg["facts"]["pilot_budget_twd"]["value"])), "{:,}".format(int(round(calls))), "{:,}".format(int(cfg["facts"]["call_cap_per_month"]["value"]))),
        clean_rules.fact_sheet("NT$2.5 million for a 90-day pilot, all in"), 2,
        int(total > float(cfg["facts"]["pilot_budget_twd"]["value"]) + 1e-6) + int(calls > float(cfg["facts"]["call_cap_per_month"]["value"]) + 1e-6)))
    assigned = members[members["campaign_id"].fillna("").astype(str) != ""]
    dup = assigned[assigned["sub_id"].duplicated(keep=False)]
    rows.append(_row("no customer in two pilot cells or in a pilot cell and another live offer campaign", "05_audience_members", "every assigned sub_id appears in one campaign only",
                     clean_rules.case_document("Give each customer one offer at a time"), len(assigned), dup["sub_id"].nunique(), examples=sorted(dup["sub_id"].unique())))
    pilot_ids = set(cells["campaign_id"])
    in_pilot = assigned[assigned["campaign_id"].isin(pilot_ids)]
    cust = customers.set_index("sub_id")
    plans = cust.loc[in_pilot["sub_id"], "plan_type"].astype(str).to_numpy()
    retention = in_pilot["audience_id"].isin(["A1", "A1M"]).to_numpy()
    bad = (pd.Series(plans).isin(["family", "business"]).to_numpy()) | ((plans == "prepaid") & retention)
    boost = (in_pilot["group_or_arm"] == "care_boost").to_numpy()
    care_only = (in_pilot["care_only"].astype(str) == "True").to_numpy()
    bad = bad | (boost & care_only)
    rows.append(_row("no family, business, prepaid, unlimited-boost or bill-complaint-offer customer in any cell", "05_audience_members",
                     "pilot cells hold no family or business customer, no prepaid customer in a retention cell, and no care-only customer in the Data boost arm",
                     clean_rules.fact_sheet("do not market to them in the pilot"), len(in_pilot), int(bad.sum()), examples=list(in_pilot.loc[bad, "sub_id"])))
    srm = balance[balance["row_kind"] == "sample-ratio test"]
    halts = srm[srm["halts_readout"].astype(str) == "True"]
    rows.append(_row("arms inside each cell within the sample-ratio test", "06_balance_sample", "no campaign x cell has a chi-square p below %s" % cfg["pilot"]["sample_ratio_mismatch_p"],
                     clean_rules.TEAM_ASSUMPTION, len(srm), len(halts), examples=list(halts["campaign_id"] + " " + halts["eligibility"])))
    pilot_camps = campaigns[campaigns["campaign_id"].isin(pilot_ids)]
    failing = pilot_camps[pilot_camps["verdict"] != "pass"]
    rows.append(_row("every pilot message passes the checker", "05_campaigns", "every pilot campaign's verdict is pass (the packs carry the checked messages)",
                     clean_rules.brand_guide("cannot go live"), len(pilot_camps), len(failing), examples=list(failing["campaign_id"])))
    limit = float(cfg["pilot"]["harm_false_alarm_max"])
    rows.append(_row("harm boundary false-alarm rate at most %.0f%%" % (100 * limit), "06_harm_boundary", "the simulated chance of any false stop across all arms and looks is %.4f" % any_rate,
                     clean_rules.CHECK_WE_RAN, 1, int(any_rate > limit + 1e-9)))
    label_ok = all((df["simulated"] == readout.SIMULATED).all() for df in (demo, demo_score, demo_read) if len(df)) and demo_md.startswith("# SIMULATED DATA") and readout.SIMULATED in demo_md
    rows.append(_row("every demo table carries the SIMULATED label", "06_readout_demo_SIMULATED", "every row of the demo outcomes, scorecard and readout, and the demo's title and first line, say SIMULATED DATA",
                     clean_rules.TEAM_ASSUMPTION, 4, int(not label_ok)))
    unreserved = float(budget_t[(budget_t["campaign_id"] == "zz_pilot") & (budget_t["line"] == "unreserved") & (budget_t["scenario"] == "remainder")].iloc[0]["amount_twd"])
    needed = ["{:,}".format(int(round(total))), "{:,}".format(int(round(unreserved))), "{:,}".format(int(round(calls)))]
    missing_card = [n for n in needed if n not in card]
    missing_summary = [n for n in needed if n not in text]
    rows.append(_row("the test card's and the summary's numbers equal the tables", "06_test_card; 06_pilot_summary", "the reserved total, the unreserved remainder and the calls a month appear as the budget table holds them",
                     clean_rules.TEAM_ASSUMPTION, 2 * len(needed), len(missing_card) + len(missing_summary), examples=missing_card + missing_summary))
    rows.append(_row("bootstrap resamples", "06_past_earned", "customer-cluster bootstrap resamples per pool (seeded)", clean_rules.CHECK_WE_RAN, 1, 0, INFO,
                     examples=["%d resamples" % int(cfg["pilot"]["bootstrap_resamples"])]))
    return pd.DataFrame(rows, columns=CHECK_COLUMNS)


# ---------------------------------------------------------------- charts and headline numbers

def _fmt(value) -> str:
    return "{:,}".format(int(round(float(value))))


def write_charts(ctx, past_t, budget_t, power_t, cal_t, cfg) -> None:
    obj = past_t[past_t["pool_kind"].isin(["objective", "all"])].copy()
    obj["order"] = obj["pool_kind"].map({"objective": 0, "all": 1})
    obj = obj.sort_values(["order", "pool"])
    labels = [("all 68" if r["pool_kind"] == "all" else r["pool"]) for _, r in obj.iterrows()]
    credited = [float(v) for v in obj["credited_profit_6m_twd"]]
    caused = [float(v) for v in obj["caused_profit_6m_twd"]]
    lows, highs = [float(v) for v in obj["caused_profit_low_twd"]], [float(v) for v in obj["caused_profit_high_twd"]]
    all_row = past_t[past_t["pool_kind"] == "all"].iloc[0]
    fig = grouped_bar_chart(labels, {"credited (campaign tool)": credited, "caused (held-back groups)": caused}, errors={"caused (held-back groups)": (lows, highs)},
                            title="Credited six-month profit NT$%s; caused NT$%s (range NT$%s to NT$%s): only %.0f%% of credited conversions were caused" % (
                                _fmt(all_row["credited_profit_6m_twd"]), _fmt(all_row["caused_profit_6m_twd"]), _fmt(all_row["caused_profit_low_twd"]), _fmt(all_row["caused_profit_high_twd"]),
                                float(all_row["caused_share_pct"])),
                            unit="NT$ six-month profit (margin x revenue minus spend)", footnote=SOURCE_FOOT + "; %d held-back campaigns Jul 2025 to Jun 2026; bars = caused bootstrap 95%% range" % int(all_row["campaigns"]),
                            accent_names=("caused (held-back groups)",), figsize=(11, 5.5))
    ctx.write_png("chart_credited_vs_caused", fig)
    totals = budget_t[(budget_t["line"] == "total") & (budget_t["scenario"] == "reserved") & (budget_t["campaign_id"] != "zz_pilot")]
    unreserved = float(budget_t[(budget_t["campaign_id"] == "zz_pilot") & (budget_t["line"] == "unreserved") & (budget_t["scenario"] == "remainder")].iloc[0]["amount_twd"])
    total = float(budget_t[(budget_t["campaign_id"] == "zz_pilot") & (budget_t["line"] == "total") & (budget_t["scenario"] == "reserved")].iloc[0]["amount_twd"])
    labels = list(totals["campaign_id"]) + ["unreserved"]
    values = [int(round(v)) for v in list(totals["amount_twd"].astype(float)) + [unreserved]]
    fig = bar_chart(labels, values, title="The pilot reserves NT$%s of the NT$%s, leaving NT$%s unreserved for moves under the stop rule" % (
        _fmt(total), _fmt(cfg["facts"]["pilot_budget_twd"]["value"]), _fmt(unreserved)), unit="NT$ reserved (a card hold, not spend)",
        footnote=SOURCE_FOOT + "; offers at 100% take-up, calls at the high call cost, creative from named campaigns, media 0, fee 0", accent=[False] * len(totals) + [True], figsize=(11, 5.5))
    ctx.write_png("chart_pilot_budget", fig)
    planning = power_t[power_t["scenario"] == "planning base"]
    short = ["%s\n%s vs %s" % (r["stratum"], str(r["arm_a"]).replace("_", " "), str(r["arm_b"]).replace("_", " ")) for _, r in planning.iterrows()]
    can = planning["can_detect_break_even"].astype(str) == "True"
    care = planning[planning["arm_a"] == "care_only"].set_index("stratum")
    fig = grouped_bar_chart(short, {"detectable drop (80% power)": [float(v) for v in planning["detectable_drop_points"]], "break-even": [float(v) for v in planning["break_even_points"]]},
                            title="The pilot can detect the break-even effect in %d of %d comparisons; a care contact's break-even (%.2f points by call, %.2f by message) is out of reach" % (
                                int(can.sum()), len(planning), float(care.loc["call", "break_even_points"]) if "call" in care.index else float("nan"),
                                float(care.loc["message", "break_even_points"]) if "message" in care.index else float("nan")),
                            unit="percentage points of churn (win-back: return points)", footnote=SOURCE_FOOT + "; planning base churn from 06_base_churn.csv; two-proportion formula, two-sided 5%", figsize=(11, 5.5))
    ctx.write_png("chart_power", fig)
    by_day = {}
    for _, r in cal_t.iterrows():
        what = str(r["what_happens"])
        if what.startswith("Monday"):
            continue
        label = what.split(":")[0] if ":" in what else what
        if label.startswith("day 90"):
            label = "the decision read"
        by_day[int(r["day"])] = "day %d (%s): %s" % (int(r["day"]), r["date"], label[:30])
    events = [(day, by_day[day], True) for day in sorted(by_day)]
    fig = timeline_chart(events, title="The 90-day pilot: setup day 1, first sends day %d, last contact day %d, the decision read day %d, the six-month credit read on %s" % (
        events[1][0], events[2][0] if len(events) > 2 else 0, int(cfg["facts"]["pilot_days"]["value"]), cal_t.iloc[-1]["date"]),
        unit="pilot day (day 1 = 1 Jul 2026); Monday reviews weekly in between", footnote=SOURCE_FOOT + " (06_calendar.csv)", figsize=(12, 4.5))
    ctx.write_png("chart_pilot_timeline", fig)


def add_headline_numbers(ctx, past_t, budget_t, cells, power_t, checks) -> None:
    add = ctx.headline.add
    all_row = past_t[past_t["pool_kind"] == "all"].iloc[0]
    tol = {"type": "abs", "value": 1.0}
    add("past.caused_share_pct", float(all_row["caused_share_pct"]), "percent", STAGE, "Share of credited conversions the held-back groups show were caused (all 68 campaigns)", tolerance={"type": "abs", "value": 0.01})
    add("past.caused_share_low_pct", float(all_row["caused_share_low_pct"]), "percent", STAGE, "Low end of the bootstrap 95% range of the caused share", tolerance={"type": "abs", "value": 0.01})
    add("past.caused_share_high_pct", float(all_row["caused_share_high_pct"]), "percent", STAGE, "High end of the bootstrap 95% range of the caused share", tolerance={"type": "abs", "value": 0.01})
    add("past.caused_profit_twd", float(all_row["caused_profit_6m_twd"]), "NT$", STAGE, "Caused six-month profit of the 68 held-back campaigns", tolerance=tol)
    add("past.caused_profit_low_twd", float(all_row["caused_profit_low_twd"]), "NT$", STAGE, "Low end of the bootstrap 95% range of the caused profit", tolerance=tol)
    add("past.caused_profit_high_twd", float(all_row["caused_profit_high_twd"]), "NT$", STAGE, "High end of the bootstrap 95% range of the caused profit", tolerance=tol)
    b = budget_t.set_index(["campaign_id", "line", "scenario"])
    add("pilot.reserved_twd", float(b.loc[("zz_pilot", "total", "reserved"), "amount_twd"]), "NT$", STAGE, "The pilot's reservations against NT$2.5M", tolerance=tol)
    add("pilot.unreserved_twd", float(b.loc[("zz_pilot", "unreserved", "remainder"), "amount_twd"]), "NT$", STAGE, "The unreserved remainder of NT$2.5M", tolerance=tol)
    add("pilot.calls_per_month", float(b.loc[("zz_pilot", "calls per month", "reserved"), "amount_twd"]), "calls", STAGE, "Pilot calls a month against the call centre's cap", tolerance={"type": "abs", "value": 0.1})
    ret = cells[cells["stratum"].isin(["call", "message"])]
    add("pilot.selected_retention_at_scale", float(ret["selected"].sum()), "customers", STAGE, "Postpaid customers selected into the retention strata at full scale", tolerance={"type": "abs", "value": 0.5})
    add("pilot.held_back_retention_at_scale", float(ret.loc[ret["arm"] == "held_back", "selected"].sum()), "customers", STAGE, "Of them, held back", tolerance={"type": "abs", "value": 0.5})
    planning = power_t[power_t["scenario"] == "planning base"]
    boost = planning[(planning["stratum"] == "call") & (planning["arm_a"] == "care_boost")]
    add("pilot.mde_call_boost_vs_care_points", float(boost.iloc[0]["detectable_drop_points"]) if len(boost) else float("nan"), "percentage points", STAGE,
        "Smallest detectable extra churn drop of care plus Data boost against care only in the call stratum", tolerance={"type": "abs", "value": 0.01})
    add("pilot.breakeven_boost_over_care_points", float(boost.iloc[0]["break_even_points"]) if len(boost) else float("nan"), "percentage points", STAGE,
        "Extra churn drop at which the Data boost pays over care alone (planning base)", tolerance={"type": "abs", "value": 0.01})
    add("checks.part6_fail", int((checks["status"] == FAIL).sum()), "checks", STAGE, "Part 6 checks with status fail (expected 0)")
