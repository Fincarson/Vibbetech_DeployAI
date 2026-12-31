"""Stage sizing (Part 4): each goal sized in NT$ at Formosa's full scale, as a range, from an assumptions register.

Reads:  ctx.tables clean.customers, clean.campaigns, clean.contacts, notes.read and the Part 3 tables
        analysis.segments, analysis.room_to_earn, analysis.campaign_lift, analysis.campaign_money, analysis.winback,
        analysis.acquisition_channels, analysis.acquisition_trend, analysis.new_line_mix, analysis.monthly_churn.
        Nothing is re-derived that Part 3 already holds.
Writes: ctx.tables sizing.register, sizing.goal1, sizing.goal2, sizing.goal3, sizing.tornado, sizing.summary,
        sizing.claims, sizing.overlap, sizing.unit_economics.
Files (prefix 04_): assumptions, unit_economics, goal1_retention, goal2_upsell, goal3_new_customers, scenarios,
        tornado, break_evens, value_claims, overlap, page_one, checks, sizing_summary.md, sizing_workbook.xlsx and the
        charts chart_goal_ranges, chart_tornado_goal1, chart_tornado_goal2, chart_tornado_goal3, chart_goal1_breakeven.
Every money row carries horizon (per contacted customer; per wave; per year, a run-rate of six-month credits), measure
        (margin net of costs, or revenue) and basis (measured (held-back groups); estimated (sample x 130 or a model
        on measured inputs); credited (campaign tool, no control group); team assumption; benchmark).
Headline numbers: sizing.goal<N>_<low|base|high>_twd, the main break-evens, sizing.register_inputs, checks.part4_fail.
"""
import re

import pandas as pd

from formosa.cleaning import rules
from formosa.cleaning.crosschecks import CHECK_COLUMNS, FAIL, INFO, PASS
from formosa.report.charts import line_chart, range_chart, tornado_chart
from formosa.sizing import economics, goal1, goal2, goal3, overlap, summary, workbook
from formosa.sizing.register import Register, add_facts, fact_source

ANALYSIS_TABLES = ("segments", "room_to_earn", "campaign_lift", "campaign_money", "winback", "acquisition_channels", "acquisition_trend",
                   "new_line_mix", "monthly_churn")
READS = ("clean.customers", "clean.campaigns", "clean.contacts", "notes.read") + tuple("analysis." + t for t in ANALYSIS_TABLES)
WRITES = ("sizing.register", "sizing.goal1", "sizing.goal2", "sizing.goal3", "sizing.tornado", "sizing.summary", "sizing.claims",
          "sizing.overlap", "sizing.unit_economics", "sizing.break_evens")
STAGE = "sizing"
UNIT_COLUMNS = ["kind", "item", "cost_per_taker_twd", "earns_per_taker_twd", "ceiling_twd", "margin_per_taker_twd", "send_cost_per_contact_twd",
                "consent_share", "delivered_share", "mean_bill_twd", "kept_value_twd", "horizon", "measure", "basis", "source", "note"]
SOURCE_FOOT = "Source: the Part 3 tables (03_*.csv) and 04_assumptions.csv; customers active on 1 Jul 2026, sample x 130"
SCALED_WORDS = ("spend", "sent", "revenue", "conversions", "returns", "lines")
CHART_SAVE_RATE_MAX_PCT = 25


def _tables(ctx) -> dict:
    return {name: ctx.tables["analysis." + name] for name in ANALYSIS_TABLES}


def run(ctx) -> dict:
    cfg = ctx.config
    customers = ctx.tables["clean.customers"]
    campaigns = ctx.tables["clean.campaigns"]
    contacts = ctx.tables["clean.contacts"]
    read = ctx.tables["notes.read"]
    tables = _tables(ctx)

    reg = Register()
    add_facts(reg, cfg)
    counts1 = goal1.measure(reg, customers, read, tables, cfg)
    goal2.measure(reg, tables, campaigns, contacts, cfg)
    counts3 = goal3.measure(reg, tables, campaigns, cfg)
    g1 = goal1.size(reg, cfg)
    g2 = goal2.size(reg, cfg)
    g3 = goal3.size(reg, cfg)
    unit = unit_economics(reg, contacts, cfg)
    over = overlap.build(reg, tables, customers, contacts)
    page = summary.page_one(reg, g1, g2, g3, cfg)
    claims = summary.value_claims(reg, g1, g2, g3, tables, cfg)
    text = summary.markdown(page, claims, over, reg, g1, g2, g3, tables, cfg)
    sheets = workbook.build_sheets(reg.frame(), page, g1["table"], g2["table"], g3["table"], reg)
    register = reg.frame()
    sheets[workbook.SHEET_ASSUMPTIONS] = register
    tornado = pd.concat([g1["tornado"], g2["tornado"], g3["tornado"]], ignore_index=True)
    scenarios = pd.concat([g1["scenarios"], g2["scenarios"], g3["scenarios"]], ignore_index=True)
    break_evens = pd.concat([g1["break_evens"], g2["break_evens"], g3["break_evens"]], ignore_index=True)
    checks = run_checks(ctx, reg, register, tables, unit, page, over, {"goal1": g1["table"], "goal2": g2["table"], "goal3": g3["table"], "scenarios": scenarios},
                        g1, g2, g3)

    written = {"register": register, "goal1": g1["table"], "goal2": g2["table"], "goal3": g3["table"], "tornado": tornado, "summary": page, "claims": claims,
               "overlap": over, "unit_economics": unit, "break_evens": break_evens}
    for key, df in written.items():
        ctx.tables["sizing." + key] = df
    ctx.write_table("assumptions", register, sort_by="id")
    ctx.write_table("unit_economics", unit, sort_by=["kind", "item"])
    ctx.write_table("goal1_retention", g1["table"], sort_by=["scenario", "arm"])
    ctx.write_table("goal2_upsell", g2["table"], sort_by=["item", "scenario"])
    ctx.write_table("goal3_new_customers", g3["table"], sort_by=["block", "item", "scenario"])
    ctx.write_table("scenarios", scenarios, sort_by=["goal", "scenario"])
    ctx.write_table("tornado", tornado, sort_by=["goal", "rank"])
    ctx.write_table("break_evens", break_evens, sort_by=["goal", "item", "scenario"])
    ctx.write_table("value_claims", claims, sort_by="goal")
    ctx.write_table("overlap", over, sort_by="rule_no")
    ctx.write_table("page_one", page, sort_by="goal")
    ctx.write_table("checks", checks, sort_by=["table", "check"])
    ctx.write_markdown("sizing_summary", text)
    ctx.write_xlsx("sizing_workbook", sheets, recalc_on_open=True)
    write_charts(ctx, reg, g1, g2, g3, page)
    add_headline_numbers(ctx, reg, g1, g2, g3, checks)
    for _, row in checks[checks["status"] == FAIL].iterrows():
        ctx.logger.warning("Warning: check failed: %s (%s): %d rows, for example %s", row["check"], row["table"], row["rows_flagged"], row["example_keys"])
    ctx.logger.info("Sizing: %d register inputs, Goal 1 base NT$%s, Goal 2 NT$%s, Goal 3 NT$%s a year; %d checks (%d fail)"
                    % (len(register), _fmt(g1["headline"]["base"]), _fmt(g2["headline"]["base"]), _fmt(g3["headline"]["base"]), len(checks), int((checks["status"] == FAIL).sum())))
    return {"rows_in": len(customers) + len(campaigns) + len(contacts) + len(read), "rows_out": sum(len(df) for df in written.values()),
            "counts": {"goal1": counts1, "goal3": counts3}}


def _fmt(value) -> str:
    try:
        return "{:,}".format(int(round(float(value))))
    except (TypeError, ValueError):
        return "n/a"


# ---------------------------------------------------------------- unit economics (step B.2)

def unit_economics(reg, contacts: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    margin = float(reg.base("margin"))
    months = float(reg.base("credit_months"))
    rows = []

    def add(kind, item, **fields):
        row = {c: float("nan") for c in UNIT_COLUMNS}
        row.update({"kind": kind, "item": item, "measure": "margin net of costs", "horizon": "per taker (six-month credit)"})
        row.update(fields)
        rows.append(row)

    bill_stock = float(reg.base("g1_stock_mean_bill"))
    kept_credit = bill_stock * months
    for key, name in (("data_boost", "Data boost"), ("renewal_discount", "Renewal discount"), ("device_credit", "Device credit")):
        cost = float(reg.base("offer_cost_" + key))
        add("offer", name, cost_per_taker_twd=cost, earns_per_taker_twd=round(kept_credit, 2), margin_per_taker_twd=round(economics.margin_on(kept_credit, margin) - cost, 2),
            basis="estimated (sample x 130 or a model on measured inputs)", source=fact_source(cfg, "credit_months"),
            note="retention: a taker who stays earns the stock's mean bill x credit months (a maximum: a saved customer who leaves inside the credit stops earning); margin per taker = margin x earns - cost")
    pu_earns, da_earns = float(reg.base("g2_pu_earns")), float(reg.base("g2_data_add_on_earns"))
    add("offer", "Plan upgrade", cost_per_taker_twd=float(reg.base("offer_cost_plan_upgrade")), earns_per_taker_twd=pu_earns, ceiling_twd=pu_earns,
        margin_per_taker_twd=round(economics.margin_on(pu_earns, margin) - float(reg.base("offer_cost_plan_upgrade")), 2), basis="estimated (sample x 130 or a model on measured inputs)",
        source=fact_source(cfg, "avg_bill_twd"), note="(premium bill - basic bill) x credit months from the fact-sheet averages: the ceiling of the credit per taker")
    add("offer", "Data add-on", cost_per_taker_twd=float(reg.base("offer_cost_data_add_on")), earns_per_taker_twd=da_earns, ceiling_twd=da_earns,
        margin_per_taker_twd=round(economics.margin_on(da_earns, margin) - float(reg.base("offer_cost_data_add_on")), 2), basis="estimated (sample x 130 or a model on measured inputs)",
        source=fact_source(cfg, "credit_months"), note="NT$149 a month from the third month: the ceiling of the credit per taker")
    ro_cost = float(reg.base("offer_cost_roaming_pass"))
    add("offer", "Roaming pass", cost_per_taker_twd=ro_cost, earns_per_taker_twd=ro_cost, margin_per_taker_twd=round(economics.margin_on(ro_cost, margin) - ro_cost, 2),
        basis="estimated (sample x 130 or a model on measured inputs)", source=fact_source(cfg, "margin"),
        note="earns the pass price for every later pass; one later pass leaves a negative margin, so a taker must buy %s later passes" % reg.base("g2_roaming_later_passes"))
    if reg.has("g3_comeback_offer_cost_per_taker"):
        cb_cost = float(reg.base("g3_comeback_offer_cost_per_taker"))
        rev = float(reg.base("g3_winback_revenue_per_return"))
        add("offer", "Comeback offer, " + reg.rows["g3_comeback_offer_cost_per_taker"].name.split(" of ", 1)[1].split("), ")[0] + ")", cost_per_taker_twd=cb_cost,
            earns_per_taker_twd=rev, margin_per_taker_twd=round(economics.margin_on(rev, margin) - cb_cost, 2), basis="credited (campaign tool, no control group)",
            source=fact_source(cfg, "campaigns_cover_whole_base"), note="cost per taker of the named past campaign (offer_twd / conversions); earns the credited revenue per return")
    for channel in rules.OWNED_CHANNELS:
        key = "outbound_call" if channel == rules.CALL_CHANNEL else channel.lower().replace(" ", "_")
        treated = contacts[(contacts["channel"] == channel) & (contacts["group"] == "treatment")]
        delivered = float(treated["delivered"].fillna(0).astype(float).mean()) if len(treated) else float("nan")
        if channel == rules.CALL_CHANNEL:
            for cost_key, label in (("g2_send_cost_outbound_call_past", " (cost at the past conversation share)"),
                                    ("g2_send_cost_outbound_call_if_answered_converses", " (cost if every answered call converses)")):
                add("channel", channel + label, send_cost_per_contact_twd=float(reg.base(cost_key)), consent_share=float(reg.base("consent_" + key)), delivered_share=round(delivered, 4),
                    horizon="per contact", basis="measured (held-back groups)", source=rules.CHECK_WE_RAN,
                    note="per dial plus per conversation x a conversation share (Part 2 fit); delivered = calls that connected on treated rows")
        else:
            add("channel", channel, send_cost_per_contact_twd=float(reg.base("g2_send_cost_" + key)), consent_share=float(reg.base("consent_" + key)), delivered_share=round(delivered, 4),
                horizon="per contact", basis="measured (held-back groups)", source=rules.CHECK_WE_RAN, note="messaging_twd / sent (Part 2); delivered share on treated rows")
    for item, bill_id, value_id in (("leave-flagged stock (S14 + S15)", "g1_stock_mean_bill", "g1_kept_value_twd"), ("postpaid_basic (fact-sheet bill)", "bill_postpaid_basic", "g1_kept_value_postpaid_basic_twd"),
                                    ("postpaid_premium (fact-sheet bill)", "bill_postpaid_premium", "g1_kept_value_postpaid_premium_twd"),
                                    ("all active postpaid (mean bill)", "g1_bill_all_postpaid", "g1_kept_value_all_postpaid_twd")):
        add("kept customer", item, mean_bill_twd=float(reg.base(bill_id)), kept_value_twd=float(reg.base(value_id)), horizon="per kept customer (six-month credit)",
            basis="estimated (sample x 130 or a model on measured inputs)", source=rules.CHECK_WE_RAN, note="V = bill x credit months x margin, a maximum")
    return pd.DataFrame(rows, columns=UNIT_COLUMNS)


# ---------------------------------------------------------------- checks (step I)

def _row(check, table, rule, source, rows_checked, flagged, status=None, examples=()):
    flagged = int(flagged)
    if status is None:
        status = PASS if flagged == 0 else FAIL
    return {"check": check, "table": table, "rule": rule, "source": source, "rows_checked": int(rows_checked), "rows_flagged": flagged, "status": status,
            "example_keys": "; ".join(str(e) for e in list(examples)[:3])}


def scaled_campaign_lines(code_dir) -> list:
    """Source lines in formosa/sizing that mention the sample ratio next to a campaigns.csv total (there must be none)."""
    hits = []
    for path in sorted((code_dir / "formosa" / "sizing").glob("*.py")):
        for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            text = line.split("#")[0]
            if "ratio" in text and any(re.search(r"\b%s\b" % w, text) for w in SCALED_WORDS):
                hits.append("%s:%d" % (path.name, no))
    return hits


def run_checks(ctx, reg, register: pd.DataFrame, tables: dict, unit: pd.DataFrame, page: pd.DataFrame, over: pd.DataFrame, money_tables: dict, g1, g2, g3) -> pd.DataFrame:
    rows = []
    hits = scaled_campaign_lines(ctx.paths.code_dir)
    n_lines = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in (ctx.paths.code_dir / "formosa" / "sizing").glob("*.py"))
    rows.append(_row("no campaigns.csv total multiplied by the sample ratio", "formosa/sizing", "no source line in the sizing modules uses the sample ratio next to a spend, sent, "
                     "revenue, conversions, returns or lines total; every scaled number comes from a sample count", fact_source(ctx.config, "campaigns_cover_whole_base"), n_lines, len(hits), examples=hits))
    seg = tables["segments"]
    pools = seg[seg["segment_id"].isin(["S04", "S05", "S06", "S07", "S14", "S15", "S16", "S17", "S18"])]
    today = ctx.config["facts"]["today"]["value"].isoformat()
    bad = pools[(pools["as_of"] != today) | ~pools["basis"].astype(str).str.startswith("today's audience")]
    room = tables["room_to_earn"]
    bad_room = room[~room["basis"].astype(str).str.startswith("today's audience")]
    rows.append(_row("every pool counts customers active on 1 Jul 2026", "03_segments; 03_room_to_earn", "every segment and pool the sizing reads is dated %s with basis today's audience" % today,
                     fact_source(ctx.config, "today"), len(pools) + len(room), len(bad) + len(bad_room), examples=list(bad["segment_id"]) + list(bad_room["pool"])))
    stock_plus_flow = float(reg.base("g1_stock_at_scale")) + float(reg.base("g1_flow_per_year_at_scale"))
    numeric = pd.to_numeric(register["base"], errors="coerce")
    added = register[(numeric - stock_plus_flow).abs() < 1.0]
    rows.append(_row("stock never added to flow", "04_assumptions", "no register value equals the stock at scale plus the yearly flow at scale (%s); contacts a year come from the call cap or the flow alone"
                     % _fmt(stock_plus_flow), rules.TEAM_ASSUMPTION, len(register), len(added), examples=list(added["id"])))
    ceilings = unit[unit["ceiling_twd"].notna()]
    over_ceiling = ceilings[ceilings["earns_per_taker_twd"] > ceilings["ceiling_twd"]]
    credited = {"Plan upgrade": float(reg.base("g2_plan_upgrade_revenue_per_conversion")), "Data add-on": float(reg.base("g2_data_add_on_revenue_per_conversion"))}
    over_credit = [k for k, v in credited.items() if v > float(ceilings.set_index("item").loc[k, "ceiling_twd"])]
    rows.append(_row("credit ceilings hold", "04_unit_economics", "no per-taker earning, and no credited revenue per conversion in campaigns.csv, exceeds the fact-sheet ceiling (Data add-on NT$149 x 4; Plan upgrade (premium - basic) x 6)",
                     fact_source(ctx.config, "credit_months"), len(ceilings) + len(credited), len(over_ceiling) + len(over_credit), examples=list(over_ceiling["item"]) + over_credit))
    valid = page[page[["low_twd", "base_twd", "high_twd"]].notna().all(axis=1)]
    out_of_range = valid[~((valid["low_twd"] <= valid["base_twd"]) & (valid["base_twd"] <= valid["high_twd"]))]
    rows.append(_row("every goal's base lies between its low and high", "04_page_one", "low <= base <= high on every goal row with values (a goal pending AI labels is skipped)",
                     rules.TEAM_ASSUMPTION, len(valid), len(out_of_range), examples=list(out_of_range["goal"])))
    rows.append(_row("overlap rules applied before ranges are added", "04_overlap", "the one-offer rules table is built before the page-one table and holds every rule; the summary adds bases only after it",
                     rules.case_document("Give each customer one offer at a time"), len(over), int(len(over) == 0)))
    missing, checked = [], 0
    for name, df in money_tables.items():
        money_cols = [c for c in df.columns if c.endswith("_twd")]
        if not money_cols:
            continue
        checked += len(df)
        for col in ("horizon", "measure", "basis"):
            if col not in df.columns:
                missing.append("%s (no %s column)" % (name, col))
                continue
            blank = df[col].fillna("").astype(str).eq("")
            if blank.any():
                missing.append("%s (%d rows without %s)" % (name, int(blank.sum()), col))
    rows.append(_row("every money row has horizon, measure and basis", "04_*", "a table with a NT$ column has horizon, measure and basis filled on every row", rules.TEAM_ASSUMPTION, checked, len(missing), examples=missing))
    rows.append(_row("the register covers every input the sizing functions read", "04_assumptions", "every input a sizing formula read came from the register (a missing one stops the run); rows_checked = inputs read",
                     rules.TEAM_ASSUMPTION, len(reg.used), 0))
    unused = register[~register["used"].astype(bool)]
    rows.append(_row("register rows no formula read (context only)", "04_assumptions", "inputs recorded for the reader, not read by a formula", rules.CHECK_WE_RAN, len(register), len(unused), INFO,
                     examples=list(unused["id"])))
    pu = room.set_index("offer").loc["Plan upgrade"]
    expected = 100 * economics.break_even_lift(float(pu["send_cost_SMS"]), float(pu["treated_rate_pct"]) / 100, float(pu["offer_cost_twd"]), float(reg.base("margin")), float(pu["earns_per_taker_twd"]))
    corrected = abs(float(pu["break_even_lift_SMS"]) - expected) < 0.001 and "send_cost_Outbound_Call_past" in room.columns and "send_cost_Outbound_Call_if_answered_converses" in room.columns
    rows.append(_row("the Part 3 corrections are in place", "03_room_to_earn", "break-even lift = (send cost + treated rate x offer cost) / (margin x earns) (Plan upgrade by SMS %.4f points) and both call costs are columns" % expected,
                     rules.CHECK_WE_RAN, 1, int(not corrected)))
    rows.append(_row("tornado rank of the save rates (Goal 1)", "04_tornado", "the highest rank of s_care or s_boost in the Goal 1 tornado (1 = the largest swing)", rules.CHECK_WE_RAN,
                     len(g1["tornado"]), g1["headline"]["save_rate_rank"], INFO, examples=["rank %d" % g1["headline"]["save_rate_rank"]]))
    rows.append(_row("tornado rank of the plan-upgrade lift (Goal 2)", "04_tornado", "rank of the plan-upgrade lift among eligible customers in the Goal 2 tornado", rules.CHECK_WE_RAN,
                     len(g2["tornado"]), g2["headline"]["lift_rank"], INFO, examples=["rank %d" % g2["headline"]["lift_rank"]]))
    rows.append(_row("tornado rank of incrementality and the caused share (Goal 3)", "04_tornado", "ranks of paid incrementality and the win-back caused share in the Goal 3 tornado", rules.CHECK_WE_RAN,
                     len(g3["tornado"]), g3["headline"]["caused_share_rank"], INFO,
                     examples=["caused share rank %d" % g3["headline"]["caused_share_rank"], "incrementality rank %d" % g3["headline"]["incrementality_rank"]]))
    return pd.DataFrame(rows, columns=CHECK_COLUMNS)


# ---------------------------------------------------------------- charts (step G)

def _finite(value) -> float:
    """A chart value: 0 when the pipeline has no number yet (no AI labels), so the chart still draws."""
    value = float(value)
    return value if value == value else 0.0


def write_charts(ctx, reg, g1, g2, g3, page) -> None:
    labels = ["Goal 1: keep flagged postpaid customers", "Goal 2: earn more (against today)", "Goal 3: win-back (paid shown separately)"]
    lows, bases, highs = [_finite(v) for v in page["low_twd"]], [_finite(v) for v in page["base_twd"]], [_finite(v) for v in page["high_twd"]]
    above = [lab.split(":")[0] for lab, lo in zip(labels, lows) if lo > 0]
    title = "At base the goals are worth NT$%s, NT$%s and NT$%s a year; %s" % (_fmt(bases[0]), _fmt(bases[1]), _fmt(bases[2]),
                                                                              ("only %s stays above zero at the low end" % " and ".join(above)) if above else "every goal can lose money at its low end")
    fig = range_chart(labels, lows, bases, highs, title=title, unit="NT$ a year, margin net of costs (run-rate of six-month credits)",
                      footnote=SOURCE_FOOT + "; low and high are the scenario ends in 04_scenarios.csv.", figsize=(11, 5.5))
    ctx.write_png("chart_goal_ranges", fig)
    for name, g, measure in (("goal1", g1, "the Goal 1 annual value"), ("goal2", g2, "the Goal 2 annual value"), ("goal3", g3, "the Goal 3 figure it moves")):
        t = g["tornado"]
        top = t.iloc[0]
        short = {"g1_p": "chance a flagged customer leaves (p)", "g1_s_care": "care-only save rate", "g1_s_boost": "care plus boost save rate", "g1_contact_cost": "call cost",
                 "g1_nonpayment_share": "non-payment share", "g1_tau": "timing share (tau)", "g1_kept_value_twd": "kept value V (survival)", "g1_contacts_per_year": "calls a year",
                 "g2_pu_lift_eligible": "plan-upgrade lift (eligible)", "g2_pu_treated_rate": "plan-upgrade take-up", "g2_waves_per_year": "waves a year", "g2_consent_sms": "SMS consent",
                 "g2_roaming_lift": "roaming lift", "g2_data_add_on_lift": "data add-on lift", "g3_winback_caused_share": "win-back caused share", "g3_winback_cost_per_return": "win-back cost per return",
                 "g3_horizon_months": "credit months (6 against 12)", "g3_paid_incrementality": "paid incrementality (cut of three channels)"}
        lab = [short.get(i, i) for i in t["input_id"]]
        fig = tornado_chart(lab, [_finite(v) for v in t["value_at_low_twd"]], [_finite(v) for v in t["value_at_high_twd"]], _finite(t["value_at_base_twd"].iloc[0]),
                            title="%s swings %s most: NT$%s between its low and high" % (short.get(top["input_id"], top["input_id"]).capitalize(), measure, _fmt(top["swing_twd"])),
                            unit="NT$ a year at the input's low and high, every other input at base", footnote=SOURCE_FOOT + "; one input moved at a time (04_tornado.csv).", figsize=(11, 5.5))
        ctx.write_png("chart_tornado_" + name, fig)
    v = goal1._inputs(reg, {})
    p_eff = economics.effective_leave_chance(v["p"], v["tau"], v["nonpayment"])
    rates = list(range(CHART_SAVE_RATE_MAX_PCT + 1))
    care = [_finite(v["contacts"] * economics.retention_value_per_contact_twd(p_eff, s / 100.0, v["V"], 0, v["f"])) for s in rates]
    boost = [_finite(v["contacts"] * economics.retention_value_per_contact_twd(p_eff, s / 100.0, v["V"], v["d_boost"], v["f"])) for s in rates]
    be_care, be_boost = _finite(100 * g1["headline"]["s_care_break_even"]), _finite(100 * g1["headline"]["s_boost_break_even"])
    x_labels = ["%d%%" % s for s in rates]
    marks = ["%d%%" % int(round(be_care)), "%d%%" % int(round(be_boost))]
    fig = line_chart(x_labels, {"care call only": care, "care call plus Data boost": boost},
                     title="A care call alone pays above a %.1f%% save rate; with the Data boost it needs %.1f%% (dotted lines), at %s calls a year" % (be_care, be_boost, _fmt(v["contacts"])),
                     unit="NT$ a year, margin net of costs (base inputs)", footnote="Source: 04_assumptions.csv; customers active on 1 Jul 2026, sample x 130; save rate = share of would-be leavers kept; "
                     "p_eff %.4f, V NT$%s, call NT$%.2f." % (_finite(p_eff), _fmt(v["V"]), v["f"]),
                     marks=marks, value_labels=False, figsize=(11, 5.5))
    ctx.write_png("chart_goal1_breakeven", fig)


# ---------------------------------------------------------------- headline numbers

def add_headline_numbers(ctx, reg, g1, g2, g3, checks) -> None:
    add = ctx.headline.add
    for n, g in ((1, g1), (2, g2), (3, g3)):
        for end in ("low", "base", "high"):
            add("sizing.goal%d_%s_twd" % (n, end), float(round(g["headline"][end], 2)), "NT$ per year", STAGE, "Goal %d annual value, %s scenario (run-rate of six-month credits, margin net of costs)" % (n, end),
                tolerance={"type": "abs", "value": 1.0})
    add("sizing.s_care_break_even_pct", float(100 * g1["headline"]["s_care_break_even"]), "percent", STAGE, "Care-only break-even save rate at base", tolerance={"type": "abs", "value": 0.001})
    add("sizing.s_boost_break_even_pct", float(100 * g1["headline"]["s_boost_break_even"]), "percent", STAGE, "Care plus Data boost break-even save rate at base", tolerance={"type": "abs", "value": 0.001})
    add("sizing.plan_upgrade_break_even_lift_sms_points", float(100 * g2["headline"]["pu_break_even_lift_sms"]), "percentage points", STAGE, "Plan upgrade break-even lift by SMS", tolerance={"type": "abs", "value": 0.0005})
    add("sizing.winback_break_even_caused_share_pct", float(100 * g3["headline"]["winback_break_even_share"]), "percent", STAGE, "Win-back break-even caused share of credited revenue", tolerance={"type": "abs", "value": 0.001})
    add("sizing.google_break_even_incrementality_pct", float(100 * g3["headline"]["google_break_even_incrementality"]), "percent", STAGE, "Google Search break-even incrementality", tolerance={"type": "abs", "value": 0.001})
    add("sizing.register_inputs", int(len(reg.rows)), "inputs", STAGE, "Rows in the assumptions register")
    add("checks.part4_fail", int((checks["status"] == FAIL).sum()), "checks", STAGE, "Part 4 checks with status fail (expected 0)")
