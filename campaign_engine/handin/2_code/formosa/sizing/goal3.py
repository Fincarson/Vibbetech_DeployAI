"""Goal 3: win new customers. Win-back (estimated from a measured caused share) and paid spend scenarios.

measure(reg, tables, campaigns, cfg) adds the inputs to the register: win-back spend, returns and credited revenue
    a year (campaigns.csv covers 24 months: divided by the years covered, never scaled by 130), the caused share of
    win-back revenue on the held-back campaigns (03_campaign_money.csv), the Comeback offer cost per taker of the
    named campaign at the median cost per taker, the cost per return by channel (03_winback.csv), each paid
    channel's spend, credited lines and revenue a year (03_acquisition_channels.csv), the mature-month totals
    (03_acquisition_trend.csv), the incrementality scenarios, and the plan mix of paid lines (03_new_line_mix.csv).
size(reg, cfg) -> dict of DataFrames read only from the register:
    table  04_goal3_new_customers.csv: block, item, scenario, incrementality, campaigns, spend_twd,
           credited_revenue_twd, units, caused_share, cost_per_unit_twd, profit_twd, change_vs_hold_twd,
           payback_months, break_even_pct, horizon, measure, basis, note.
    break_evens, tornado, scenarios, headline as in goal1.py.
Formulas (economics.py): win-back value = margin x caused share x credited revenue - spend; break-even caused share
    = spend / (margin x revenue); paid six-month profit at incrementality i = margin x i x credited revenue - spend;
    payback months per unit = cost per unit / (margin x revenue per unit / credit months). The Goal 3 range is the
    win-back value (the recommended action); the paid cuts are decisions the held-back test on Google Search informs,
    shown as a scenario table with the incrementality flip.
"""
import pandas as pd

from formosa.analysis.common import mask, r2, r4
from formosa.cleaning import rules
from formosa.sizing import economics
from formosa.sizing.register import CRM, ESTIMATE, FINANCE, MEASURED, MEDIA, TEAM, VIVIAN, fact_source

GOAL = "Goal 3: win new customers"
PER_YEAR = "per year, a run-rate of six-month credits"
MARGIN, REVENUE = "margin net of costs", "revenue"
BASIS_EST = "estimated (sample x 130 or a model on measured inputs)"
BASIS_CREDITED = "credited (campaign tool, no control group)"
BASIS_TEAM = "team assumption"
WINBACK, PAID, MIX = "win-back", "paid acquisition", "plan mix of paid lines"
HOLD, CUT_RETAIL, CUT_THREE, HOLD_TEST = ("hold every paid channel", "cut Retail Promotion", "cut the three channels below break-even (keep Google Search)",
                                          "hold and run a held-back test on Google Search")
CUT_THREE_CHANNELS = ["LINE Ads", "Meta Ads", "Retail Promotion"]
INCREMENTALITY_ENDS = {"low": "owned caused share (hypothesis)", "base": "mid", "high": "credited (every line caused)"}
SCENARIOS = {"low": {"g3_winback_caused_share": "low"}, "base": {}, "high": {"g3_winback_caused_share": "high"}}
TABLE_COLUMNS = ["block", "item", "scenario", "incrementality", "campaigns", "spend_twd", "credited_revenue_twd", "units", "caused_share", "cost_per_unit_twd",
                 "profit_twd", "change_vs_hold_twd", "payback_months", "break_even_pct", "horizon", "measure", "basis", "note"]
FILE = "04_goal3_new_customers.csv"


def _div(a, b) -> float:
    try:
        return float(a) / float(b) if float(b) else float("nan")
    except (TypeError, ValueError):
        return float("nan")


def _key(channel: str) -> str:
    return channel.lower().replace(" ", "_")


def measure(reg, tables: dict, campaigns: pd.DataFrame, cfg: dict) -> dict:
    counts = {}
    where = FILE + "; 04_break_evens.csv; 04_tornado.csv"
    months = sorted(campaigns["month"].astype(str).unique())
    span = pd.period_range(months[0], months[len(months) - 1], freq="M")
    years = len(span) / 12
    reg.add("g3_years_covered", "years campaigns.csv covers (%s to %s)" % (months[0], months[len(months) - 1]), r4(years), unit="years", kind=MEASURED,
            source=fact_source(cfg, "contacts_from"), where_used="every campaigns.csv total turned into a year", who_could_confirm=CRM, what_would_change_it="the data window")
    wb = tables["winback"].set_index("channel")
    all_wb = wb.loc["all win-back"]
    money = tables["campaign_money"].set_index(["group_kind", "group"])
    wb_money = money.loc[("objective", "winback")]
    caused_share = _div(wb_money["caused_revenue_twd"], wb_money["credited_revenue_twd"])
    reg.add("g3_winback_spend_per_year", "win-back spend a year (campaigns.csv, whole base, divided by the years covered)", r2(_div(all_wb["spend_twd"], years)), unit="NT$ per year",
            kind=MEASURED, source=fact_source(cfg, "campaigns_cover_whole_base"), where_used=where, who_could_confirm=FINANCE, what_would_change_it="next year's win-back plan")
    reg.add("g3_winback_revenue_per_year", "credited win-back revenue a year", r2(_div(all_wb["credited_revenue_twd"], years)), unit="NT$ per year", kind=MEASURED,
            source=rules.CHECK_WE_RAN, where_used=where, who_could_confirm=FINANCE, what_would_change_it="the six-month credit per return")
    reg.add("g3_winback_returns_per_year", "credited returns a year", r2(_div(all_wb["returns"], years)), unit="returns per year", kind=MEASURED, source=rules.CHECK_WE_RAN,
            where_used=where, who_could_confirm=CRM, what_would_change_it="the audience of former customers")
    reg.add("g3_winback_caused_share", "share of credited win-back revenue the held-back campaigns show was caused (low: zero, the pooled lift range includes it; high: all of it)",
            caused_share, low=0, high=1, unit="share of credited revenue", kind=MEASURED, source=rules.CHECK_WE_RAN, where_used="03_campaign_money.csv; " + where,
            who_could_confirm=VIVIAN, what_would_change_it="the pilot's win-back arm against its held-back group (few held-back conversions so far)")
    costs = {ch: _div(wb.loc[ch, "spend_twd"], wb.loc[ch, "returns"]) for ch in wb.index if ch != "all win-back"}
    reg.add("g3_winback_cost_per_return", "credited cost per return, all win-back (low and high: the cheapest and dearest channel)", _div(all_wb["spend_twd"], all_wb["returns"]),
            low=min(costs.values()), high=max(costs.values()), unit="NT$ per return", kind=MEASURED, source=rules.CHECK_WE_RAN, where_used="03_winback.csv; " + where,
            who_could_confirm=FINANCE, what_would_change_it="the channel mix of win-back sends")
    reg.add("g3_winback_revenue_per_return", "credited revenue per return", r2(_div(all_wb["credited_revenue_twd"], all_wb["returns"])), unit="NT$ per return", kind=MEASURED,
            source=rules.CHECK_WE_RAN, where_used=where, who_could_confirm=FINANCE, what_would_change_it="the bills of returning customers")
    for ch, cost in costs.items():
        reg.add("g3_winback_cost_per_return_" + _key(ch), "credited cost per return by %s" % ch, cost, unit="NT$ per return", kind=MEASURED, source=rules.CHECK_WE_RAN,
                where_used=where, who_could_confirm=FINANCE, what_would_change_it="send volumes")
        reg.add("g3_winback_revenue_per_return_" + _key(ch), "credited revenue per return by %s" % ch, r2(_div(wb.loc[ch, "credited_revenue_twd"], wb.loc[ch, "returns"])),
                unit="NT$ per return", kind=MEASURED, source=rules.CHECK_WE_RAN, where_used=where, who_could_confirm=FINANCE, what_would_change_it="the bills of returning customers")
    # the Comeback offer cost of a named past campaign: the campaign at the median cost per taker
    cb = campaigns[(campaigns["offer_id"] == "comeback_offer") & (campaigns["conversions"].astype(float) > 0)].copy()
    cb["cost_per_taker"] = cb["offer_twd"].astype(float) / cb["conversions"].astype(float)
    cb = cb.sort_values(["cost_per_taker", "campaign_id"], kind="mergesort").reset_index(drop=True)
    pick = cb.iloc[(len(cb) - 1) // 2] if len(cb) else None
    counts["comeback_campaigns"] = int(len(cb))
    if pick is not None:
        reg.add("g3_comeback_offer_cost_per_taker", "Comeback offer cost per taker of %s (%s, %s), the campaign at the median cost per taker of %d campaigns that used it"
                % (pick["campaign_id"], pick["channel"], pick["month"], len(cb)), r2(pick["cost_per_taker"]), low=r2(cb["cost_per_taker"].min()), high=r2(cb["cost_per_taker"].max()),
                unit="NT$ per taker (range: the cheapest and dearest campaign)", kind=MEASURED, source=fact_source(cfg, "campaigns_cover_whole_base"),
                where_used=where + " (planning figure for the pilot)", who_could_confirm=FINANCE, what_would_change_it="the discount chosen for the pilot")
        counts["comeback_campaign"] = str(pick["campaign_id"])
    # paid channels, a year each
    acq = tables["acquisition_channels"].set_index("channel")
    channels = list(rules.PAID_CHANNELS)
    for ch in channels + ["all paid"]:
        row = acq.loc[ch]
        k = _key(ch)
        reg.add("g3_paid_%s_spend_per_year" % k, "%s spend a year (campaigns.csv, divided by the years covered)" % ch, r2(_div(row["spend_twd"], years)), unit="NT$ per year",
                kind=MEASURED, source=fact_source(cfg, "campaigns_cover_whole_base"), where_used=where, who_could_confirm=MEDIA, what_would_change_it="next year's media plan")
        reg.add("g3_paid_%s_revenue_per_year" % k, "%s credited revenue a year" % ch, r2(_div(row["credited_revenue_twd"], years)), unit="NT$ per year", kind=MEASURED,
                source=rules.CHECK_WE_RAN, where_used=where, who_could_confirm=FINANCE, what_would_change_it="the credit per line")
        reg.add("g3_paid_%s_lines_per_year" % k, "%s credited new lines a year" % ch, r2(_div(row["new_lines"], years)), unit="lines per year", kind=MEASURED,
                source=rules.CHECK_WE_RAN, where_used=where, who_could_confirm=MEDIA, what_would_change_it="attribution rules")
        reg.add("g3_paid_%s_campaigns" % k, "%s paid campaigns (24 months)" % ch, int(row["campaigns"]), unit="campaigns", kind=MEASURED, source=rules.CHECK_WE_RAN,
                where_used=where, who_could_confirm=MEDIA, what_would_change_it="the media plan")
    reg.add("g3_paid_cost_per_line", "paid spend per credited new line, all paid", r2(float(acq.loc["all paid", "cost_per_line_twd"])), unit="NT$ per line", kind=MEASURED,
            source=rules.CHECK_WE_RAN, where_used="03_acquisition_channels.csv; " + where, who_could_confirm=MEDIA, what_would_change_it="the channel mix; attribution")
    lift = tables["campaign_lift"].set_index(["pool_kind", "pool"])
    owned_share = _div(lift.loc[("all", "all held-back campaigns"), "caused_share_pct"], 100)
    mid = float(cfg["sizing"]["paid_incrementality_mid"])
    reg.add("g3_paid_incrementality", "share of credited paid lines the ads caused (no control group: low = the owned caused share as a hypothesis; base = the mid value; high = every credited line caused)",
            mid, low=r4(owned_share), high=1, unit="share of credited lines", kind=TEAM, source=rules.TEAM_ASSUMPTION, where_used=where, who_could_confirm=MEDIA,
            what_would_change_it="a held-back test on Google Search (a region or a share of search spend held back)")
    reg.add("g3_pilot_holdout_share", "share of chosen customers or spend held back in the pilot", float(cfg["assumptions"]["pilot_holdout_share"]), unit="share", kind=TEAM,
            source=rules.TEAM_ASSUMPTION, where_used=where + " (the hold-and-test row)", who_could_confirm=VIVIAN, what_would_change_it="the sample-size check in the pilot design")
    # mature months (unfinished tracking windows excluded): a check row
    trend = tables["acquisition_trend"]
    monthly = trend[(trend["kind"] == "month") & mask(trend["mature"])]
    mature_months = sorted(monthly.loc[monthly["channel"] == "all paid", "period"].unique())
    counts["mature_months"] = len(mature_months)
    reg.add("g3_mature_months", "paid campaign months with finished tracking windows (%s to %s)" % (mature_months[0], mature_months[len(mature_months) - 1]) if mature_months else "mature months",
            len(mature_months), unit="months", kind=MEASURED, source=rules.CHECK_WE_RAN, where_used=where + " (mature-months check rows)", who_could_confirm=MEDIA,
            what_would_change_it="later data pulls closing the May and June windows")
    for ch in channels:
        sub = monthly[monthly["channel"] == ch]
        spend = float(sub["spend_twd"].astype(float).sum())
        revenue = float((sub["spend_twd"].astype(float) * sub["roas"].astype(float)).sum())
        k = _key(ch)
        reg.add("g3_paid_%s_mature_spend" % k, "%s spend in the mature months" % ch, r2(spend), unit="NT$", kind=MEASURED, source=rules.CHECK_WE_RAN, where_used=where,
                who_could_confirm=MEDIA, what_would_change_it="later data pulls")
        reg.add("g3_paid_%s_mature_revenue" % k, "%s credited revenue in the mature months (spend x ROAS)" % ch, r2(revenue), unit="NT$", kind=MEASURED, source=rules.CHECK_WE_RAN,
                where_used=where, who_could_confirm=FINANCE, what_would_change_it="later data pulls")
    mix = tables["new_line_mix"].set_index("plan")
    for plan in rules.PLAN_TYPES:
        reg.add("g3_new_line_margin_%s" % plan, "six months of the fact-sheet %s bill at the margin" % plan, r2(float(mix.loc[plan, "six_months_bill_at_margin_twd"])), unit="NT$ per line",
                kind=ESTIMATE, source=fact_source(cfg, "avg_bill_twd"), where_used=where + " (plan mix)", who_could_confirm=FINANCE, what_would_change_it="real bills of acquired lines")
        reg.add("g3_new_lines_%s_sample" % plan, "paid new lines in the sample on %s" % plan, int(mix.loc[plan, "new_lines"]), unit="lines", kind=MEASURED, source=rules.CHECK_WE_RAN,
                where_used="03_new_line_mix.csv; " + where, who_could_confirm=MEDIA, what_would_change_it="the plan mix of acquired lines")
    reg.add("g3_horizon_months", "credit months in the horizon sensitivity (six is finance's rule; a longer horizon is shown only as a labelled sensitivity)",
            float(reg.base("credit_months")), low=float(reg.base("credit_months")), high=float(cfg["sizing"]["horizon_months_sensitivity"]), unit="months", kind=TEAM,
            source=rules.TEAM_ASSUMPTION, where_used="04_tornado.csv (Goal 3)", who_could_confirm=FINANCE, what_would_change_it="finance accepting a longer credit")
    return counts


def _inputs(reg, ends: dict) -> dict:
    def get(id):
        return float(reg.value(id, ends.get(id, "base")))
    v = {"margin": get("margin"), "months": get("credit_months"), "fee": get("our_fee"), "horizon": get("g3_horizon_months"),
         "wb_spend": get("g3_winback_spend_per_year"), "wb_revenue": get("g3_winback_revenue_per_year"), "wb_returns": get("g3_winback_returns_per_year"),
         "wb_share": get("g3_winback_caused_share"), "wb_cost": get("g3_winback_cost_per_return"), "wb_rev_per_return": get("g3_winback_revenue_per_return"),
         "i": get("g3_paid_incrementality"), "holdout": get("g3_pilot_holdout_share")}
    for ch in list(rules.PAID_CHANNELS) + ["all paid"]:
        k = _key(ch)
        for field in ("spend_per_year", "revenue_per_year", "lines_per_year", "campaigns"):
            v["%s_%s" % (k, field)] = get("g3_paid_%s_%s" % (k, field))
    for ch in rules.PAID_CHANNELS:
        k = _key(ch)
        v[k + "_mature_spend"] = get("g3_paid_%s_mature_spend" % k)
        v[k + "_mature_revenue"] = get("g3_paid_%s_mature_revenue" % k)
    return v


def _winback_value(v: dict) -> float:
    spend = v["wb_returns"] * v["wb_cost"]
    revenue = v["wb_revenue"] * v["horizon"] / v["months"]
    return economics.margin_on(v["wb_share"] * revenue, v["margin"]) - spend - v["fee"]


def _paid_profit(v: dict, channels: list, i: float, mature: bool = False) -> float:
    total = 0
    for ch in channels:
        k = _key(ch)
        if mature:
            total += economics.campaign_profit_twd(v[k + "_mature_revenue"], v[k + "_mature_spend"], v["margin"], i)
        else:
            total += economics.campaign_profit_twd(v[k + "_revenue_per_year"], v[k + "_spend_per_year"], v["margin"], i)
    return total


def _cut_three_change(v: dict, i: float) -> float:
    return -_paid_profit(v, CUT_THREE_CHANNELS, i)


def size(reg, cfg: dict) -> dict:
    rows, scen_rows, be_rows = [], [], []
    channels = list(rules.PAID_CHANNELS)

    def row(block, item, scenario, value, horizon, measure, basis, note, **extra):
        r = {"block": block, "item": item, "scenario": scenario, "incrementality": float("nan"), "campaigns": float("nan"), "spend_twd": float("nan"),
             "credited_revenue_twd": float("nan"), "units": float("nan"), "caused_share": float("nan"), "cost_per_unit_twd": float("nan"), "profit_twd": r2(value),
             "change_vs_hold_twd": float("nan"), "payback_months": float("nan"), "break_even_pct": float("nan"), "horizon": horizon, "measure": measure, "basis": basis, "note": note}
        r.update(extra)
        rows.append(r)

    base_v = _inputs(reg, {})
    for scenario, ends in SCENARIOS.items():
        v = _inputs(reg, ends)
        value = _winback_value(v)
        be = economics.break_even_incrementality(v["wb_returns"] * v["wb_cost"], v["wb_revenue"], v["margin"])
        row(WINBACK, "all win-back with the Comeback offer", scenario, value, PER_YEAR, MARGIN, BASIS_EST + " from a measured caused share",
            "value = margin x caused share x credited revenue - spend; spend = returns x cost per return; the held-back win-back campaigns put the caused share at the base "
            "with a pooled lift range that includes zero (low) and all of it (high)", spend_twd=r2(v["wb_returns"] * v["wb_cost"]), credited_revenue_twd=r2(v["wb_revenue"]),
            units=r2(v["wb_returns"]), caused_share=r4(v["wb_share"]), cost_per_unit_twd=r2(v["wb_cost"]), break_even_pct=r2(100 * be),
            payback_months=r2(economics.payback_months(v["wb_cost"], v["wb_rev_per_return"], v["months"], v["margin"])))
        scen_rows.append({"goal": GOAL, "scenario": scenario, "inputs": "; ".join("%s=%s" % (k, r4(val)) for k, val in sorted(v.items())), "annual_value_twd": r2(value),
                          "horizon": PER_YEAR, "measure": MARGIN, "basis": BASIS_EST + " from a measured caused share; paid cuts are shown separately"})
    v = base_v
    be_wb = economics.break_even_incrementality(v["wb_returns"] * v["wb_cost"], v["wb_revenue"], v["margin"])
    be_rows.append({"goal": GOAL, "item": "win-back break-even caused share of credited revenue", "scenario": "base", "break_even": r4(be_wb), "unit": "share of credited revenue",
                    "inputs": "spend=%s; credited revenue=%s; margin=%s" % (r2(v["wb_returns"] * v["wb_cost"]), r2(v["wb_revenue"]), r4(v["margin"])),
                    "note": "spend / (margin x credited revenue); the measured caused share is %s" % r4(v["wb_share"])})
    for ch in [c for c in reg.rows if c.startswith("g3_winback_cost_per_return_")]:
        name = ch.replace("g3_winback_cost_per_return_", "")
        cost = float(reg.base(ch))
        rev = float(reg.base("g3_winback_revenue_per_return_" + name))
        row(WINBACK, "win-back by channel: %s" % name.replace("_", " "), "base", float("nan"), "per return", MARGIN, BASIS_CREDITED,
            "payback months per return = cost per return / (margin x credited revenue per return / credit months); credited, shown for the channel choice",
            cost_per_unit_twd=r2(cost), payback_months=r2(economics.payback_months(cost, rev, v["months"], v["margin"])))
    if reg.has("g3_comeback_offer_cost_per_taker"):
        row(WINBACK, "Comeback offer cost per taker for planning: " + reg.rows["g3_comeback_offer_cost_per_taker"].name.split(" of ", 1)[1].split("), ")[0] + ")", "base", float("nan"),
            "per taker", MARGIN, BASIS_CREDITED, "the fact sheet asks for a named past campaign's offer_twd / conversions; this is the campaign at the median cost per taker",
            cost_per_unit_twd=r2(float(reg.base("g3_comeback_offer_cost_per_taker"))))
    # paid spend scenarios at three incrementality values
    for end, label in INCREMENTALITY_ENDS.items():
        i = float(reg.value("g3_paid_incrementality", end))
        hold = _paid_profit(v, channels, i)
        scenarios = [(HOLD, hold, 0, "every channel kept at this year's spend; profit = margin x i x credited revenue - spend"),
                     (CUT_RETAIL, hold - _paid_profit(v, ["Retail Promotion"], i), -_paid_profit(v, ["Retail Promotion"], i), "the change is the Retail Promotion loss avoided"),
                     (CUT_THREE, hold + _cut_three_change(v, i), _cut_three_change(v, i), "LINE Ads, Meta Ads and Retail Promotion stopped; Google Search kept"),
                     (HOLD_TEST, hold - v["holdout"] * _paid_profit(v, ["Google Search"], i), -v["holdout"] * _paid_profit(v, ["Google Search"], i),
                      "the recommended action: the held-back share of Google Search spend forgoes its profit for the test; the test then decides the cuts")]
        for item, profit, change, note in scenarios:
            row(PAID, item, "incrementality %s" % r4(i), profit, PER_YEAR, MARGIN, BASIS_CREDITED + " x incrementality (" + BASIS_TEAM + ")",
                note + "; incrementality end: " + label, incrementality=r4(i), spend_twd=r2(v["all_paid_spend_per_year"]), credited_revenue_twd=r2(v["all_paid_revenue_per_year"]),
                units=r2(v["all_paid_lines_per_year"]), change_vs_hold_twd=r2(change))
        for ch in channels:
            k = _key(ch)
            profit = _paid_profit(v, [ch], i)
            be = economics.break_even_incrementality(v[k + "_spend_per_year"], v[k + "_revenue_per_year"], v["margin"])
            cost = _div(v[k + "_spend_per_year"], v[k + "_lines_per_year"])
            rev = _div(v[k + "_revenue_per_year"], v[k + "_lines_per_year"])
            row(PAID, "channel: %s" % ch, "incrementality %s" % r4(i), profit, PER_YEAR, MARGIN, BASIS_CREDITED + " x incrementality",
                "break-even incrementality = spend / (margin x credited revenue); payback on credited lines", incrementality=r4(i), campaigns=int(v[k + "_campaigns"]),
                spend_twd=r2(v[k + "_spend_per_year"]), credited_revenue_twd=r2(v[k + "_revenue_per_year"]), units=r2(v[k + "_lines_per_year"]), cost_per_unit_twd=r2(cost),
                payback_months=r2(economics.payback_months(cost, rev, v["months"], v["margin"])), break_even_pct=r2(100 * be))
        mature_months = float(reg.base("g3_mature_months"))
        hold_m = _paid_profit(v, channels, i, mature=True) * 12 / mature_months
        row(PAID, "check: hold, mature months only (annualised)", "incrementality %s" % r4(i), hold_m, PER_YEAR, MARGIN, BASIS_CREDITED + " x incrementality",
            "May and June 2026 have unfinished tracking windows and are left out; x 12 / %d months" % int(mature_months), incrementality=r4(i),
            change_vs_hold_twd=r2(hold_m - hold))
    for ch in channels:
        k = _key(ch)
        be = economics.break_even_incrementality(v[k + "_spend_per_year"], v[k + "_revenue_per_year"], v["margin"])
        be_rows.append({"goal": GOAL, "item": "%s break-even incrementality" % ch, "scenario": "base", "break_even": r4(be), "unit": "share of credited lines caused",
                        "inputs": "spend=%s; credited revenue=%s" % (r2(v[k + "_spend_per_year"]), r2(v[k + "_revenue_per_year"])),
                        "note": "pays back on the six-month credit only if at least this share of its credited lines was caused"})
    # the plan mix of paid lines: credited revenue per line is about the same for every plan, real bills are not
    cost_line = float(reg.base("g3_paid_cost_per_line"))
    for plan in rules.PLAN_TYPES:
        margin_line = float(reg.base("g3_new_line_margin_%s" % plan))
        row(MIX, "six months of the fact-sheet %s bill at the margin against the paid cost per line" % plan, "base", margin_line - cost_line, "per line (six-month credit)", MARGIN,
            BASIS_EST, "margin per line on the fact-sheet bill minus the credited paid cost per line; the plan mix of acquired lines decides whether paid acquisition creates value",
            units=int(reg.base("g3_new_lines_%s_sample" % plan)), cost_per_unit_twd=r2(cost_line), credited_revenue_twd=r2(margin_line))
    table = pd.DataFrame(rows, columns=TABLE_COLUMNS)
    base_value = _winback_value(base_v)
    t_rows = []
    for id, measure in (("g3_winback_caused_share", "Goal 3 annual value (win-back)"), ("g3_winback_cost_per_return", "Goal 3 annual value (win-back)"),
                        ("g3_horizon_months", "Goal 3 annual value (win-back) at a longer credit: a labelled sensitivity"),
                        ("g3_paid_incrementality", "change from cutting the three paid channels below break-even (not in the Goal 3 range)")):
        if id == "g3_paid_incrementality":
            at_low, at_base, at_high = (_cut_three_change(v, float(reg.low(id))), _cut_three_change(v, float(reg.base(id))), _cut_three_change(v, float(reg.high(id))))
        else:
            at_low, at_base, at_high = _winback_value(_inputs(reg, {id: "low"})), base_value, _winback_value(_inputs(reg, {id: "high"}))
        t_rows.append({"goal": GOAL, "input_id": id, "input_name": reg.rows[id].name, "low": reg.low(id), "base": reg.base(id), "high": reg.high(id),
                       "value_at_low_twd": r2(at_low), "value_at_base_twd": r2(at_base), "value_at_high_twd": r2(at_high), "swing_twd": r2(abs(at_high - at_low)), "measure": measure})
    tornado = pd.DataFrame(t_rows).sort_values("swing_twd", ascending=False, kind="mergesort").reset_index(drop=True)
    tornado["rank"] = range(1, len(tornado) + 1)
    tornado = tornado[["goal", "input_id", "input_name", "low", "base", "high", "value_at_low_twd", "value_at_base_twd", "value_at_high_twd", "swing_twd", "rank", "measure"]]
    google = _key("Google Search")
    headline = {"low": _winback_value(_inputs(reg, SCENARIOS["low"])), "base": base_value, "high": _winback_value(_inputs(reg, SCENARIOS["high"])),
                "winback_break_even_share": be_wb, "google_break_even_incrementality": economics.break_even_incrementality(v[google + "_spend_per_year"], v[google + "_revenue_per_year"], v["margin"]),
                "hold_profit_credited": _paid_profit(v, channels, float(reg.high("g3_paid_incrementality"))),
                "cut_three_change_mid": _cut_three_change(v, float(reg.base("g3_paid_incrementality"))),
                "incrementality_rank": int(tornado.loc[tornado["input_id"] == "g3_paid_incrementality", "rank"].iloc[0]),
                "caused_share_rank": int(tornado.loc[tornado["input_id"] == "g3_winback_caused_share", "rank"].iloc[0])}
    return {"table": table, "break_evens": pd.DataFrame(be_rows, columns=["goal", "item", "scenario", "break_even", "unit", "inputs", "note"]), "tornado": tornado,
            "scenarios": pd.DataFrame(scen_rows, columns=["goal", "scenario", "inputs", "annual_value_twd", "horizon", "measure", "basis"]), "headline": headline}
