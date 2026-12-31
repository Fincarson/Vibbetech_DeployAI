"""Goal 2: earn more from current customers, all against what Formosa does today, annual.

measure(reg, tables, campaigns, contacts, cfg) adds the measured inputs to the register: for roaming, data add-on
    and plan upgrade the held-back campaigns' spend, sends and revenue per conversion (campaigns.csv, whole base,
    Jul 2025 to Jun 2026, so already one year) and the pooled lift with its 95% range (03_campaign_lift.csv); the
    eligible plan-upgrade pool, its lift among eligible customers, the treated take-up rate, the send costs and
    the offer earnings (03_room_to_earn.csv); the travel and more-data audiences (03_segments.csv); SMS consent
    and delivery; the waves a year from settings.
size(reg, cfg) -> dict of DataFrames read only from the register:
    table  04_goal2_upsell.csv: item, scenario, campaigns, spend_twd, sent, revenue_per_conversion_twd, lift_points,
           caused_revenue_twd, contacts, value_per_contact_twd, waves_per_year, value_twd, horizon, measure, basis, note.
    break_evens, tornado, scenarios, headline as in goal1.py.
Formulas (economics.py): saving from stopping a campaign type = spend - margin x caused revenue, caused revenue =
    pooled lift x sent x credited revenue per conversion; plan upgrade as run today = margin x caused revenue - spend;
    plan upgrade to eligible basic customers only: value per contact = lift x margin x earns - treated rate x
    offer cost - send cost, per wave = contacts x value per contact, per year = waves x per wave; break-even lift
    = (send cost + treated rate x offer cost) / (margin x earns).
Scenarios: low = every lift at the end that hurts (a stopped campaign at its high lift, the eligible lift at its
    low end), one wave; high = the reverse, two waves. Today's plan-upgrade profit stays at its measured value in
    every scenario (it is the comparison point).
"""
import pandas as pd

from formosa.analysis.common import mask, r2, r4
from formosa.analysis.stats import wilson_ci
from formosa.cleaning import rules
from formosa.sizing import economics
from formosa.sizing.register import CRM, ESTIMATE, FINANCE, MEASURED, TEAM, VIVIAN, fact_source

GOAL = "Goal 2: earn more from current customers"
PER_CONTACT, PER_WAVE, PER_YEAR = "per contacted customer", "per wave", "per year, a run-rate of six-month credits"
MARGIN = "margin net of costs"
BASIS_MEASURED = "measured (held-back groups)"
BASIS_EST = "estimated (sample x 130 or a model on measured inputs)"
BASIS_TEAM = "team assumption"
STOP_ROAMING, STOP_DATA, PU_TODAY = "stop broad roaming pushes", "stop broad data add-on sends", "plan upgrade as run today"
PU_CONTACT, PU_WAVE, PU_YEAR = ("plan upgrade to eligible basic only, per contact", "plan upgrade to eligible basic only, per wave",
                                "plan upgrade to eligible basic only, per year")
PU_CHANNEL = "plan upgrade to eligible basic only by %s (base)"
TEST_ROAMING, TEST_DATA = ("roaming pass to customers with a travel note (S18): test in the pilot, not sized",
                           "data add-on to customers with a more-data note (S17): test in the pilot, not sized")
TOTAL = "Goal 2 against today (stop roaming + stop data add-on + eligible-only plan upgrade minus plan upgrade as run today)"
STOPS = {"roaming_pass": STOP_ROAMING, "data_add_on": STOP_DATA}
CHANNEL_KEYS = ["SMS", "LINE", "Email", "App Push", economics.CALL_PAST, economics.CALL_ANSWERED]
SCENARIOS = {
    "low": {"g2_roaming_lift": "high", "g2_data_add_on_lift": "high", "g2_pu_lift_eligible": "low", "g2_waves_per_year": "low"},
    "base": {},
    "high": {"g2_roaming_lift": "low", "g2_data_add_on_lift": "low", "g2_pu_lift_eligible": "high", "g2_waves_per_year": "high"},
}
TORNADO_INPUTS = ["g2_pu_lift_eligible", "g2_pu_treated_rate", "g2_waves_per_year", "g2_consent_sms", "g2_roaming_lift", "g2_data_add_on_lift"]
TABLE_COLUMNS = ["item", "scenario", "campaigns", "spend_twd", "sent", "revenue_per_conversion_twd", "lift_points", "caused_revenue_twd",
                 "contacts", "value_per_contact_twd", "waves_per_year", "value_twd", "horizon", "measure", "basis", "note"]
FILE = "04_goal2_upsell.csv"


def _div(a, b) -> float:
    try:
        return float(a) / float(b) if float(b) else float("nan")
    except (TypeError, ValueError):
        return float("nan")


def _col(channel: str) -> str:
    return {economics.CALL_PAST: "Outbound_Call_past", economics.CALL_ANSWERED: "Outbound_Call_if_answered_converses"}.get(channel, channel.replace(" ", "_"))


def _segment_count(seg, segment_id: str) -> float:
    """A segment's sample count, or 0 when the segment is pending (no saved AI labels, so the notes-based segments are blank)."""
    value = seg.loc[segment_id, "customers_sample"]
    return 0.0 if pd.isna(value) else float(value)


def measure(reg, tables: dict, campaigns: pd.DataFrame, contacts: pd.DataFrame, cfg: dict) -> dict:
    ratio = float(reg.base("sample_ratio"))
    lift = tables["campaign_lift"].set_index(["pool_kind", "pool"])
    room = tables["room_to_earn"].set_index("offer")
    seg = tables["segments"].set_index("segment_id")
    held = campaigns[mask(campaigns["holdout_expected"])]
    counts = {}
    where = FILE + "; 04_break_evens.csv; 04_tornado.csv"
    for key, name in (("roaming_pass", "roaming"), ("data_add_on", "data_add_on"), ("plan_upgrade", "plan_upgrade")):
        sub = held[held["offer_id"] == key]
        spend, sent = float(sub["spend_twd"].astype(float).sum()), float(sub["sent"].astype(float).sum())
        revenue, conv = float(sub["revenue_twd"].astype(float).sum()), float(sub["conversions"].astype(float).sum())
        row = lift.loc[("offer", key)] if ("offer", key) in lift.index else None
        counts[key] = {"campaigns": int(len(sub)), "spend": spend, "sent": sent, "revenue": revenue, "conversions": conv}
        label = {"roaming_pass": "roaming", "data_add_on": "data add-on", "plan_upgrade": "plan upgrade"}[key]
        reg.add("g2_%s_campaigns" % name, "held-back %s campaigns (Jul 2025 to Jun 2026)" % label, int(len(sub)), unit="campaigns", kind=MEASURED,
                source=rules.CHECK_WE_RAN, where_used=where, who_could_confirm=CRM, what_would_change_it="the campaign plan")
        reg.add("g2_%s_spend" % name, "spend of the held-back %s campaigns, one year (whole base, never scaled)" % label, r2(spend), unit="NT$ per year",
                kind=MEASURED, source=fact_source(cfg, "campaigns_cover_whole_base"), where_used=where, who_could_confirm=FINANCE, what_would_change_it="next year's spend")
        reg.add("g2_%s_sent" % name, "messages sent by the held-back %s campaigns, one year (whole base)" % label, r2(sent), unit="messages per year", kind=MEASURED,
                source=fact_source(cfg, "campaigns_cover_whole_base"), where_used=where, who_could_confirm=CRM, what_would_change_it="next year's sends")
        reg.add("g2_%s_revenue_per_conversion" % name, "credited revenue per conversion, held-back %s campaigns" % label, r2(_div(revenue, conv)), unit="NT$ per conversion",
                kind=MEASURED, source=rules.CHECK_WE_RAN, where_used=where, who_could_confirm=FINANCE, what_would_change_it="the six-month credit per taker")
        if row is not None:
            reg.add("g2_%s_lift" % name, "pooled lift of the held-back %s campaigns: treated minus held-back conversion (Newcombe 95%% range)" % label,
                    _div(row["lift_points"], 100), low=_div(row["range_low"], 100), high=_div(row["range_high"], 100), unit="share (fraction of contacts)",
                    kind=MEASURED, source=rules.CHECK_WE_RAN, where_used="03_campaign_lift.csv; " + where, who_could_confirm=VIVIAN,
                    what_would_change_it="more held-back conversions (the range is wide because conversions are few)")
    # the eligible plan-upgrade pool and its economics (03_room_to_earn.csv)
    pu = room.loc["Plan upgrade"]
    pool = float(pu["customers_sample"])
    reg.add("g2_pu_pool_sample", "active postpaid_basic customers without a leave signal (the eligible plan-upgrade pool), sample", pool,
            low=r2(_div(pu["scale_low"], ratio)), high=r2(_div(pu["scale_high"], ratio)), unit="customers (exact Poisson 95% range)", kind=MEASURED,
            source=rules.CHECK_WE_RAN, where_used="03_room_to_earn.csv; " + where, who_could_confirm=CRM, what_would_change_it="plan changes; new leave notes remove customers")
    reg.add("g2_pu_pool_at_scale", "the eligible plan-upgrade pool at scale (sample x 130)", float(pu["customers_at_scale"]), low=float(pu["scale_low"]),
            high=float(pu["scale_high"]), unit="customers", kind=ESTIMATE, source=rules.CHECK_WE_RAN, where_used=where, who_could_confirm=CRM,
            what_would_change_it="the sample ratio")
    reg.add("g2_pu_lift_eligible", "plan upgrade lift among eligible customers: treated minus held-back conversion (Newcombe 95% range), measured across the channels used then",
            _div(pu["lift_points"], 100), low=_div(pu["lift_low"], 100), high=_div(pu["lift_high"], 100), unit="share (fraction of contacts)", kind=MEASURED,
            source=rules.CHECK_WE_RAN, where_used="03_campaign_lift.csv; " + where, who_could_confirm=VIVIAN,
            what_would_change_it="a held-back test on the eligible-only send; the break-even lift sits inside this range")
    t_rate = _div(pu["treated_rate_pct"], 100)
    elig = tables["campaign_lift"]
    elig_row = elig[(elig["pool_kind"] == "eligible") & (elig["pool"] == "Plan upgrade among eligible customers")].iloc[0]
    lo, hi = wilson_ci(int(elig_row["conv_treated"]), int(elig_row["rows_treated"]))
    reg.add("g2_pu_treated_rate", "plan upgrade take-up among treated eligible customers (every taker gets the NT$400 discount)", t_rate, low=_div(lo, 100),
            high=_div(hi, 100), unit="share (Wilson 95% range)", kind=MEASURED, source=rules.CHECK_WE_RAN, where_used=where, who_could_confirm=CRM,
            what_would_change_it="the take-up of the eligible-only send")
    reg.add("g2_pu_earns", "what one plan-upgrade taker earns in the six-month credit: (premium bill - basic bill) x 6, the fact-sheet ceiling",
            float(pu["earns_per_taker_twd"]), unit="NT$ per taker", kind=ESTIMATE, source=fact_source(cfg, "avg_bill_twd"), where_used=where,
            who_could_confirm=FINANCE, what_would_change_it="the bills of the customers who upgrade")
    da = room.loc["Data add-on"]
    reg.add("g2_data_add_on_earns", "what one data add-on taker earns in the credit: NT$149 x 4 months (the first two are free), the fact-sheet ceiling",
            float(da["earns_per_taker_twd"]), unit="NT$ per taker", kind=ESTIMATE, source=fact_source(cfg, "credit_months"), where_used=where,
            who_could_confirm=FINANCE, what_would_change_it="takers who cancel inside the credit")
    reg.add("g2_data_add_on_treated_rate", "data add-on take-up among treated eligible customers", _div(da["treated_rate_pct"], 100), unit="share", kind=MEASURED,
            source=rules.CHECK_WE_RAN, where_used=where, who_could_confirm=CRM, what_would_change_it="the audience")
    for channel in CHANNEL_KEYS:
        reg.add("g2_send_cost_" + _col(channel).lower(), "send cost per contact, %s" % channel, float(pu["send_cost_" + _col(channel)]), unit="NT$ per contact",
                kind=MEASURED, source=rules.CHECK_WE_RAN, where_used="03_room_to_earn.csv; " + where, who_could_confirm=FINANCE,
                what_would_change_it="messaging prices; the call centre's cost per connected call")
    ro = room.loc["Roaming pass"]
    reg.add("g2_roaming_later_passes", "later passes a Roaming pass taker must buy inside the credit to repay the free first pass",
            float(ro["later_passes_needed_per_taker"]), unit="passes per taker", kind=ESTIMATE, source=rules.CHECK_WE_RAN, where_used=where,
            who_could_confirm=FINANCE, what_would_change_it="the pass price")
    reg.add("g2_travel_audience_sample", "active postpaid customers with a travel note in the last 90 days (S18), sample", _segment_count(seg, "S18"),
            unit="customers", kind=MEASURED, source=rules.CHECK_WE_RAN, where_used="03_segments.csv; " + where, who_could_confirm=CRM, what_would_change_it="new notes")
    reg.add("g2_more_data_audience_sample", "active postpaid customers not on unlimited data with a more-data note in the last 90 days (S17), sample",
            _segment_count(seg, "S17"), unit="customers", kind=MEASURED, source=rules.CHECK_WE_RAN, where_used="03_segments.csv; " + where,
            who_could_confirm=CRM, what_would_change_it="new notes")
    sms = contacts[(contacts["channel"] == "SMS") & (contacts["group"] == "treatment")]
    delivered = float(sms["delivered"].fillna(0).astype(float).mean()) if len(sms) else float("nan")
    consent = float(reg.base("consent_sms"))
    reg.add("g2_consent_sms", "share of active postpaid customers who may be sent marketing SMS (low: only messages that arrive, x the SMS delivered share)",
            consent, low=consent * delivered, high=consent, unit="share", kind=MEASURED, source=fact_source(cfg, "consent_share"), where_used=where,
            who_could_confirm=CRM, what_would_change_it="the live consent list; delivery")
    waves = cfg["sizing"]["upsell_waves_per_year"]
    reg.add("g2_waves_per_year", "plan-upgrade sends a year to the eligible pool", float(waves["base"]), low=float(waves["low"]), high=float(waves["high"]),
            unit="waves per year", kind=TEAM, source=rules.TEAM_ASSUMPTION, where_used=where, who_could_confirm=CRM,
            what_would_change_it="the contact limit (at most two marketing messages per customer per 30 days) and the brief-to-send lead time")
    return counts


def _inputs(reg, ends: dict, overrides: dict | None = None) -> dict:
    def get(id):
        return float(reg.value(id, ends.get(id, "base")))
    v = {"margin": get("margin"), "ratio": get("sample_ratio"), "fee": get("our_fee"),
         "pu_pool": get("g2_pu_pool_sample"), "pu_lift": get("g2_pu_lift_eligible"), "pu_t": get("g2_pu_treated_rate"), "pu_earns": get("g2_pu_earns"),
         "pu_d": get("offer_cost_plan_upgrade"), "consent_sms": get("g2_consent_sms"), "waves": get("g2_waves_per_year"),
         "da_earns": get("g2_data_add_on_earns"), "da_t": get("g2_data_add_on_treated_rate"), "da_d": get("offer_cost_data_add_on"),
         "ro_passes": get("g2_roaming_later_passes"), "travel": get("g2_travel_audience_sample"), "more_data": get("g2_more_data_audience_sample")}
    for channel in CHANNEL_KEYS:
        v["send_" + _col(channel).lower()] = get("g2_send_cost_" + _col(channel).lower())
    for key, name in (("roaming_pass", "roaming"), ("data_add_on", "data_add_on"), ("plan_upgrade", "plan_upgrade")):
        for field in ("campaigns", "spend", "sent", "revenue_per_conversion", "lift"):
            v["%s_%s" % (name, field)] = get("g2_%s_%s" % (name, field))
    v.update(overrides or {})
    return v


def _stop_saving(v: dict, name: str) -> tuple:
    caused = economics.caused_revenue_twd(v[name + "_lift"], v[name + "_sent"], v[name + "_revenue_per_conversion"])
    return caused, economics.saving_from_stopping_twd(v[name + "_spend"], caused, v["margin"])


def _pu_today(v: dict) -> tuple:
    caused = economics.caused_revenue_twd(v["plan_upgrade_lift"], v["plan_upgrade_sent"], v["plan_upgrade_revenue_per_conversion"])
    return caused, economics.campaign_profit_twd(caused, v["plan_upgrade_spend"], v["margin"])


def _pu_eligible(v: dict, send_cost: float) -> tuple:
    contacts = v["pu_pool"] * v["ratio"] * v["consent_sms"]
    per_contact = economics.upsell_value_per_contact_twd(v["pu_lift"], v["pu_earns"], v["margin"], v["pu_t"], v["pu_d"], send_cost)
    return contacts, per_contact, contacts * per_contact, v["waves"] * contacts * per_contact


def _total(v: dict, base_today: float) -> float:
    _, roaming = _stop_saving(v, "roaming")
    _, data = _stop_saving(v, "data_add_on")
    _, _, _, pu_year = _pu_eligible(v, v["send_sms"])
    return roaming + data + (pu_year - base_today) - v["fee"]


def size(reg, cfg: dict) -> dict:
    base_v = _inputs(reg, {})
    _, base_today = _pu_today(base_v)
    rows, scen_rows, be_rows = [], [], []

    def row(item, scenario, v, value, horizon, basis, note, **extra):
        r = {"item": item, "scenario": scenario, "campaigns": float("nan"), "spend_twd": float("nan"), "sent": float("nan"), "revenue_per_conversion_twd": float("nan"),
             "lift_points": float("nan"), "caused_revenue_twd": float("nan"), "contacts": float("nan"), "value_per_contact_twd": float("nan"), "waves_per_year": float("nan"),
             "value_twd": r2(value), "horizon": horizon, "measure": MARGIN, "basis": basis, "note": note}
        r.update(extra)
        rows.append(r)

    for scenario, ends in SCENARIOS.items():
        v = _inputs(reg, ends)
        for name, item in (("roaming", STOP_ROAMING), ("data_add_on", STOP_DATA)):
            caused, saving = _stop_saving(v, name)
            row(item, scenario, v, saving, PER_YEAR, BASIS_MEASURED, "saving = spend - margin x caused revenue; caused revenue = pooled lift x sent x credited revenue per conversion; "
                "the held-back campaigns of Jul 2025 to Jun 2026 are one year of what Formosa does today",
                campaigns=int(v[name + "_campaigns"]), spend_twd=r2(v[name + "_spend"]), sent=r2(v[name + "_sent"]), revenue_per_conversion_twd=r2(v[name + "_revenue_per_conversion"]),
                lift_points=r4(100 * v[name + "_lift"]), caused_revenue_twd=r2(caused))
        caused, today = _pu_today(v)
        row(PU_TODAY, scenario, v, today, PER_YEAR, BASIS_MEASURED, "caused profit = margin x caused revenue - spend (the same formula); the comparison point for the eligible-only send",
            campaigns=int(v["plan_upgrade_campaigns"]), spend_twd=r2(v["plan_upgrade_spend"]), sent=r2(v["plan_upgrade_sent"]), revenue_per_conversion_twd=r2(v["plan_upgrade_revenue_per_conversion"]),
            lift_points=r4(100 * v["plan_upgrade_lift"]), caused_revenue_twd=r2(caused))
        contacts, per_contact, per_wave, per_year = _pu_eligible(v, v["send_sms"])
        note = ("value per contact = lift x margin x earns - treated rate x offer cost - send cost (SMS); contacts = eligible basic pool x 130 x SMS consent; "
                "the lift was measured across the channels used then")
        row(PU_CONTACT, scenario, v, per_contact, PER_CONTACT, BASIS_EST, note, lift_points=r4(100 * v["pu_lift"]), contacts=r2(contacts), value_per_contact_twd=r2(per_contact))
        row(PU_WAVE, scenario, v, per_wave, PER_WAVE, BASIS_EST, note, lift_points=r4(100 * v["pu_lift"]), contacts=r2(contacts), value_per_contact_twd=r2(per_contact))
        row(PU_YEAR, scenario, v, per_year, PER_YEAR, BASIS_EST + "; waves are " + BASIS_TEAM, note + "; per year = waves x per wave", lift_points=r4(100 * v["pu_lift"]),
            contacts=r2(contacts), value_per_contact_twd=r2(per_contact), waves_per_year=r2(v["waves"]))
        total = _total(v, base_today)
        row(TOTAL, scenario, v, total, PER_YEAR, BASIS_MEASURED + " for the two stops; " + BASIS_EST + " for the eligible-only send",
            "the plan-upgrade interval (one or two waves a year) dominates the range; today's plan-upgrade profit is held at its measured value in every scenario",
            waves_per_year=r2(v["waves"]))
        scen_rows.append({"goal": GOAL, "scenario": scenario, "inputs": "; ".join("%s=%s" % (k, r4(val)) for k, val in sorted(v.items())),
                          "annual_value_twd": r2(total), "horizon": PER_YEAR, "measure": MARGIN, "basis": BASIS_MEASURED + "; " + BASIS_EST})
    # the plan upgrade by channel (base): contacts per wave at each channel's consent share, value per contact and break-even lift
    v = base_v
    for channel in CHANNEL_KEYS:
        send = v["send_" + _col(channel).lower()]
        consent_key = "consent_" + ("outbound_call" if channel.startswith("Outbound") else channel.lower().replace(" ", "_"))
        consent = float(reg.base(consent_key))
        contacts = v["pu_pool"] * v["ratio"] * consent
        per_contact = economics.upsell_value_per_contact_twd(v["pu_lift"], v["pu_earns"], v["margin"], v["pu_t"], v["pu_d"], send)
        be = economics.break_even_lift(send, v["pu_t"], v["pu_d"], v["margin"], v["pu_earns"])
        row(PU_CHANNEL % channel, "base", v, contacts * per_contact, PER_WAVE, BASIS_EST, "contacts per wave = pool x 130 x this channel's consent share; break-even lift %s points; "
            "the measured lift pools every channel used then" % r4(100 * be), lift_points=r4(100 * v["pu_lift"]), contacts=r2(contacts), value_per_contact_twd=r2(per_contact))
        be_rows.append({"goal": GOAL, "item": "plan upgrade break-even lift by %s" % channel, "scenario": "base", "break_even": r4(100 * be), "unit": "percentage points",
                        "inputs": "send=%s; treated rate=%s; offer cost=%s; margin x earns=%s" % (r4(send), r4(v["pu_t"]), r2(v["pu_d"]), r2(v["margin"] * v["pu_earns"])),
                        "note": "(send cost + treated rate x offer cost) / (margin x earns); the measured eligible lift is %s points (range %s to %s)"
                                % (r4(100 * v["pu_lift"]), r4(100 * float(reg.low("g2_pu_lift_eligible"))), r4(100 * float(reg.high("g2_pu_lift_eligible"))))})
    be_da = economics.break_even_lift(v["send_sms"], v["da_t"], v["da_d"], v["margin"], v["da_earns"])
    be_rows.append({"goal": GOAL, "item": "data add-on break-even lift by SMS", "scenario": "base", "break_even": r4(100 * be_da), "unit": "percentage points",
                    "inputs": "send=%s; treated rate=%s; offer cost=%s; margin x earns=%s" % (r4(v["send_sms"]), r4(v["da_t"]), r2(v["da_d"]), r2(v["margin"] * v["da_earns"])),
                    "note": "the measured data add-on lift among eligible customers sits inside a range that includes zero"})
    be_rows.append({"goal": GOAL, "item": "roaming pass later passes per taker", "scenario": "base", "break_even": r2(v["ro_passes"]), "unit": "passes inside the credit",
                    "inputs": "offer cost / (margin x price per pass)", "note": "a taker must buy this many later passes to repay the free first pass"})
    row(TEST_ROAMING, "base", v, float("nan"), PER_WAVE, BASIS_TEAM, "audience at scale = S18 x 130; the pilot must show takers buy more than %s later passes; not in the Goal 2 range" % r2(v["ro_passes"]),
        contacts=r2(v["travel"] * v["ratio"]))
    row(TEST_DATA, "base", v, float("nan"), PER_WAVE, BASIS_TEAM, "audience at scale = S17 x 130; the pilot must show a lift above %s points by SMS; not in the Goal 2 range" % r4(100 * be_da),
        contacts=r2(v["more_data"] * v["ratio"]))
    table = pd.DataFrame(rows, columns=TABLE_COLUMNS)
    base_total = _total(base_v, base_today)
    t_rows = []
    for id in TORNADO_INPUTS:
        at_low = _total(_inputs(reg, {id: "low"}), base_today)
        at_high = _total(_inputs(reg, {id: "high"}), base_today)
        t_rows.append({"goal": GOAL, "input_id": id, "input_name": reg.rows[id].name, "low": reg.low(id), "base": reg.base(id), "high": reg.high(id),
                       "value_at_low_twd": r2(at_low), "value_at_base_twd": r2(base_total), "value_at_high_twd": r2(at_high), "swing_twd": r2(abs(at_high - at_low)),
                       "measure": "Goal 2 annual value against today (" + PER_YEAR + ")"})
    tornado = pd.DataFrame(t_rows).sort_values("swing_twd", ascending=False, kind="mergesort").reset_index(drop=True)
    tornado["rank"] = range(1, len(tornado) + 1)
    tornado = tornado[["goal", "input_id", "input_name", "low", "base", "high", "value_at_low_twd", "value_at_base_twd", "value_at_high_twd", "swing_twd", "rank", "measure"]]
    _, pu_per_contact, _, pu_year = _pu_eligible(base_v, base_v["send_sms"])
    headline = {"low": _total(_inputs(reg, SCENARIOS["low"]), base_today), "base": base_total, "high": _total(_inputs(reg, SCENARIOS["high"]), base_today),
                "roaming_saving": _stop_saving(base_v, "roaming")[1], "data_add_on_saving": _stop_saving(base_v, "data_add_on")[1], "pu_today": base_today,
                "pu_eligible_per_contact": pu_per_contact, "pu_eligible_per_year": pu_year,
                "pu_break_even_lift_sms": economics.break_even_lift(base_v["send_sms"], base_v["pu_t"], base_v["pu_d"], base_v["margin"], base_v["pu_earns"]),
                "lift_rank": int(tornado.loc[tornado["input_id"] == "g2_pu_lift_eligible", "rank"].iloc[0])}
    return {"table": table, "break_evens": pd.DataFrame(be_rows, columns=["goal", "item", "scenario", "break_even", "unit", "inputs", "note"]), "tornado": tornado,
            "scenarios": pd.DataFrame(scen_rows, columns=["goal", "scenario", "inputs", "annual_value_twd", "horizon", "measure", "basis"]), "headline": headline}
