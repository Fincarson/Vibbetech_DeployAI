"""The pilot budget (Part 6, step D): every line the fact sheet names, per campaign and in total, against NT$2.5M.

budget_table(campaigns, cells, lift, register, suppression, cfg) -> 06_pilot_budget.csv rows:
    per pilot campaign: sends (reserved; calls also at the past conversation cost), offers at 100% take-up (reserved)
    and at the take-up scenarios of [pilot] boost_take_up_scenarios (Data boost) or at the measured Comeback rate,
    creative (the named campaign), media (0: the pilot buys no media), fee (0, decided), total; the pilot total
    against NT$2.5M, the unreserved remainder and where it may go (stop rule 7); calls a month against 2,000; the
    suppression cost line; and the call-cap sensitivity ([pilot] call_cap_sensitivity) with B1 resized.
Columns: campaign_id, line, scenario, amount_twd, basis, note. Every amount is reserved (a card hold), not spend,
    unless the scenario says otherwise.
"""
import pandas as pd

from formosa.analysis.common import r2
from formosa.pilot import design

BUDGET_COLUMNS = ["campaign_id", "line", "scenario", "amount_twd", "basis", "note"]
RESERVED = "reserved (a card hold, not spend)"
SCENARIO = "scenario (what would be spent)"
ALL = "zz_pilot"
FREED_MONEY_ORDER = "the message stratum's care arm (no offer cost, more customers), then the win-back arm"


def _reg(register: pd.DataFrame) -> dict:
    return dict(zip(register["id"], pd.to_numeric(register["base"], errors="coerce")))


def budget_table(campaigns: pd.DataFrame, cells: pd.DataFrame, lift: pd.DataFrame, register: pd.DataFrame, suppression: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    reg = _reg(register)
    budget = float(cfg["facts"]["pilot_budget_twd"]["value"])
    call_cap = float(cfg["facts"]["call_cap_per_month"]["value"])
    call_past = float(reg["g2_send_cost_outbound_call_past"])
    call_high = float(reg["g2_send_cost_outbound_call_if_answered_converses"])
    take_ups = [float(v) for v in cfg["pilot"]["boost_take_up_scenarios"]]
    pilot = design.pilot_campaigns(campaigns).copy()
    pilot["_order"] = pilot["campaign_id"].map(lambda c: (c.split("_")[0][:2], c))
    pilot = pilot.sort_values("_order")
    rows = []

    def add(cid, line, scenario, amount, basis, note):
        rows.append({"campaign_id": cid, "line": line, "scenario": scenario, "amount_twd": r2(amount), "basis": basis, "note": note})

    totals = {"sends": 0.0, "offers": 0.0, "creative": 0.0, "media": 0.0, "fee": 0.0, "total": 0.0}
    calls = 0.0
    for _, c in pilot.iterrows():
        cid = c["campaign_id"]
        contacts = float(c["contacts"])
        add(cid, "sends", "reserved", float(c["reserved_sends_twd"]), RESERVED,
            "%s contacts x NT$%.4f per contact (%s)" % ("{:,.1f}".format(contacts), float(c["reservation_per_contact_twd"]) - float(c["reserved_offers_twd"]) / contacts if contacts else 0.0,
                                                        "the high call cost: every answered call becomes a conversation" if c["channel"] == "Outbound Call" else "the channel's send cost"))
        if c["channel"] == "Outbound Call":
            add(cid, "sends", "calls at the past conversation cost", contacts * call_past, SCENARIO,
                "%s calls x NT$%.4f (NT$2 per dial plus NT$25 per conversation x the past 7.33%% conversation share)" % ("{:,.1f}".format(contacts), call_past))
        offered = float(c["offer_offered"])
        offer_cost = float(cfg["offers"][c["offer_id"]]["cost_twd"]) if "cost_twd" in cfg["offers"][c["offer_id"]] else float(c["reserved_offers_twd"]) / offered if offered else 0.0
        if c["objective"] == "retention":
            add(cid, "offers", "reserved (100% take-up)", float(c["reserved_offers_twd"]), RESERVED, "%s in the Data boost arm x NT$%.0f, every one a taker" % ("{:,.1f}".format(offered), offer_cost))
            for t in take_ups:
                add(cid, "offers", "take-up %.0f%%" % (100 * t), float(c["reserved_offers_twd"]) * t, SCENARIO, "%s x NT$%.0f x %.0f%% (the take-up is unknown until the pilot)" % ("{:,.1f}".format(offered), offer_cost, 100 * t))
        else:
            row = lift[(lift["pool_kind"] == "offer") & (lift["pool"] == "comeback_offer")]
            treated = float(row.iloc[0]["rate_treated_pct"]) / 100 if len(row) else float("nan")
            add(cid, "offers", "reserved (Wilson 95% upper end of the measured take-up)", float(c["reserved_offers_twd"]), RESERVED,
                "%s contacts x the Comeback cost per taker of the named campaign x the reservation rate (05_campaigns.csv)" % "{:,.1f}".format(contacts))
            cost_per_taker = float(c["reserved_offers_twd"]) / contacts / _reservation_rate(lift) if contacts else 0.0
            add(cid, "offers", "measured take-up %.4f%%" % (100 * treated), contacts * treated * cost_per_taker, SCENARIO,
                "%s contacts x %.4f%% x NT$%.2f per taker (the pooled Comeback treated rate, 03_campaign_lift.csv)" % ("{:,.1f}".format(contacts), 100 * treated, cost_per_taker))
        add(cid, "creative", "reserved", float(c["reserved_creative_twd"]), RESERVED, "the named campaign %s at the median creative cost on %s" % (c["creative_campaign_id"], c["channel"]))
        add(cid, "media", "reserved", float(c["reserved_media_twd"]), RESERVED, "the pilot buys no media; the Google Search test uses existing spend from the regular budget")
        add(cid, "fee", "reserved", float(c["reserved_fee_twd"]), RESERVED, "our fee is NT$0 (decided)")
        add(cid, "total", "reserved", float(c["reserved_total_twd"]), RESERVED, "against the brief's cap NT$%s" % "{:,}".format(int(float(c["budget_cap_twd"]))))
        if c["channel"] == "Outbound Call":
            calls += float(c["calls_per_month"])
            add(cid, "calls per month", "reserved", float(c["calls_per_month"]), "calls, not NT$", "contacts x 30 / the %d-day send window; care call-backs share the same cap" % int(c["send_window_days"]))
        for line in ("sends", "offers", "creative", "media", "fee", "total"):
            totals[line] += float(c["reserved_%s_twd" % line]) if line != "total" else float(c["reserved_total_twd"])
    for line in ("sends", "offers", "creative", "media", "fee"):
        add(ALL, line, "reserved", totals[line], RESERVED, "sum over the pilot campaigns")
    add(ALL, "total", "reserved", totals["total"], RESERVED, "the pilot's reservations against NT$%s all in" % "{:,}".format(int(budget)))
    add(ALL, "budget", "cap", budget, "fact sheet", "NT$2.5 million for a 90-day pilot, all in; above that, the CFO decides")
    add(ALL, "unreserved", "remainder", budget - totals["total"], "a ceiling, not a target",
        "stays unreserved for moves under stop rule 7: freed money goes first to %s, inside the NT$%s" % (FREED_MONEY_ORDER, "{:,}".format(int(budget))))
    add(ALL, "calls per month", "reserved", calls, "calls, not NT$", "against the call centre's %s a month, which includes care call-backs" % "{:,}".format(int(call_cap)))
    sup = suppression[suppression["campaign_type"] == "total suppression cost"]
    add(ALL, "suppression cost", "measured overlaps", float(sup.iloc[0]["cost_twd"]) if len(sup) else 0.0, "caused (held-back groups)",
        "the sends Formosa would not make to pilot customers for 90 days, priced at measured values from the audience overlaps (06_balance_sample.csv companion table in 06_pilot_budget: see the suppression rows)")
    for _, s in suppression.iterrows():
        if s["campaign_type"] != "total suppression cost":
            add(ALL, "suppression: " + s["campaign_type"], "measured overlaps", float(s["cost_twd"]), "caused (held-back groups)", s["note"])
    # the call-cap sensitivity: B1 resized, everything else unchanged
    sens = _call_sensitivity(pilot, cfg, reg)
    if sens is not None:
        cap_s = float(cfg["pilot"]["call_cap_sensitivity"])
        label = "calls at %s a month" % "{:,}".format(int(cap_s))
        for line, amount in sens["lines"].items():
            add(sens["campaign_id"], line, label, amount, SCENARIO, "B1 resized to %s calls (%s contacts, %s selected, %s in the boost arm)" % (
                "{:,.0f}".format(sens["contacts"]), "{:,.1f}".format(sens["contacts"]), "{:,.1f}".format(sens["selected"]), "{:,.1f}".format(sens["boost_arm"])))
        add(sens["campaign_id"], "total", label, sens["total"], SCENARIO, "if Formosa's business-as-usual call-backs need a quarter of the 2,000 calls")
        add(ALL, "total", label, totals["total"] - sens["reserved_now"] + sens["total"], SCENARIO, "the pilot total with B1 resized; the message and win-back arms are unchanged")
        add(ALL, "unreserved", label, budget - (totals["total"] - sens["reserved_now"] + sens["total"]), SCENARIO, "the remainder at %s calls a month" % "{:,}".format(int(cap_s)))
    return pd.DataFrame(rows, columns=BUDGET_COLUMNS)


def _reservation_rate(lift: pd.DataFrame) -> float:
    from formosa.analysis.stats import wilson_ci

    row = lift[(lift["pool_kind"] == "offer") & (lift["pool"] == "comeback_offer")]
    if not len(row):
        return float("nan")
    r = row.iloc[0]
    return wilson_ci(int(r["conv_treated"]), int(r["rows_treated"]))[1] / 100.0


def _call_sensitivity(pilot: pd.DataFrame, cfg: dict, reg: dict):
    call = pilot[pilot["channel"] == "Outbound Call"]
    if not len(call):
        return None
    c = call.iloc[0]
    from formosa.engine import arms

    cap_s = float(cfg["pilot"]["call_cap_sensitivity"])
    capacity = cap_s * int(c["send_window_days"]) / arms.DAYS_PER_MONTH
    sizing = design.retention_sizing(cfg, capacity, float(c["eligible_share"]), float(reg["g2_send_cost_outbound_call_if_answered_converses"]),
                                     float(cfg["offers"][c["offer_id"]]["cost_twd"]), float(c["reserved_creative_twd"]), float(c["budget_cap_twd"]), reach=float(c["reachable_at_scale"]))
    sizing["campaign_id"] = c["campaign_id"]
    sizing["reserved_now"] = float(c["reserved_total_twd"])
    return sizing
