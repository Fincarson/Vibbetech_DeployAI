"""Brief to campaign: audience, offer, arms, sizing to the budget, timing, money, stop rule, QA checklist, decision record.

build(result, audiences, cat, tables, cfg, limits, schema, drafts_folder, ledger, creative, suppressed) -> Campaign
    result: a BriefResult that passed validation (brief.validate). audiences: audiences.build() for the brief's
    first send date. tables: ctx.tables (sizing.register, sizing.goal1, sizing.goal2, sizing.goal3,
    sizing.break_evens, sizing.unit_economics, analysis.campaign_lift, analysis.acquisition_channels,
    clean.campaigns). creative: offers.creative_cost_by_channel(). ledger: the Ledger the campaign reserves in.
Sizing: contacts = the smallest of reachable x the contacted share, capacity (calls: the call cap a month pro
    rata to the send window, last send minus first send plus one day, so 4,000 calls for 60 days) and the
    budget-limited count floor((cap - creative) / reservation per contact), where reservation per contact =
    send cost (calls: the high call cost) + offer cost x reservation rate (the Wilson 95% upper end of the
    measured treated rate; 100% where none is measured) x the share of the contacted who are offered it.
    Selected = contacts / contacted share, where the contacted share comes from the [pilot.arms] weights and the
    boost-eligible share (engine/arms.py). Calls per month = contacts x 30 / send window days.
Arms and the held-back group: stable_bucket(sub_id, "<brief_id>_<seed>") on the selected sample customers
    inside each eligibility cell (retention: boost-eligible or not; otherwise one cell), with the weights of
    [pilot.arms]; the Data boost arm exists only in the eligible cell, so every boost-arm customer can use it.
    [assumptions] pilot_holdout_share is Part 4's held-back cost input, not the engine's draw.
Funding: a brief is funded by the pilot (counted against NT$2.5M and the 2,000 calls) or by Formosa's regular
    budget (checked against its own cap only).
Money: economics.py only (no new formula): expected six-month-credit margin net of costs at the Part 4 low, base
    and high per-contact values; break-evens and payback read from the Part 4 tables.
Campaign fields: see Campaign. Tables: campaign_row() (05_campaigns.csv), messages_rows(), findings_rows(),
    qa_rows() (05_qa_checklist.csv), decision_row() (05_decision_records.csv), send_list (DataFrame).
"""
import datetime as dt
import math
from dataclasses import dataclass, field

import pandas as pd

from formosa.analysis.stats import wilson_ci
from formosa.cleaning import rules
from formosa.engine import arms as arms_mod
from formosa.engine import checker, drafts, offers, templates
from formosa.engine.brief import AUDIENCE_KIND
from formosa.sizing import economics

CALL = rules.CALL_CHANNEL
PER_CONTACT = "per contacted customer"
PER_CAMPAIGN = "per campaign (the run), a six-month credit"
MARGIN = "margin net of costs"
PILOT, REGULAR = "pilot", "regular"
CAMPAIGN_COLUMNS = ["campaign_id", "brief_id", "objective", "goal", "audience_id", "who", "offer_id", "offer_name", "channel", "funding", "brief_date", "first_send", "last_send",
                    "run_days", "months", "send_window_days", "customers_sample", "customers_at_scale", "reachable_at_scale", "capacity", "budget_limited", "contacts", "selected",
                    "held_back", "holdout_share", "eligible_share", "arms", "offer_offered", "selected_sample", "held_back_sample", "contacted_sample", "budget_cap_twd",
                    "reservation_per_contact_twd", "reserved_sends_twd", "reserved_offers_twd", "reserved_media_twd", "reserved_creative_twd", "reserved_fee_twd",
                    "reserved_total_twd", "creative_campaign_id", "expected_low_twd", "expected_base_twd", "expected_high_twd", "per_contact_low_twd",
                    "per_contact_base_twd", "per_contact_high_twd", "expected_loss_at_low_twd", "what_we_learn", "break_even", "payback", "calls_per_month",
                    "stop_rule", "copy_source", "variants", "recommended_variant", "verdict", "horizon", "measure", "basis", "note"]
QA_COLUMNS = ["campaign_id", "item_no", "item", "status", "detail", "how"]
DECISION_COLUMNS = ["record_id", "brief_id", "campaign_id", "audience_id", "audience_rule", "customers_sample", "customers_at_scale", "selected", "held_back", "offer_id",
                    "channel", "first_send", "rules_checked", "verdict", "copy_source", "ai_record", "approver", "approved_on", "replaces", "written_on"]
SEND_COLUMNS = ["campaign_id", "sub_id", "priority_rank", "cell", "group", "arm", "channel", "offer_id", "reason_group", "care_only", "first_send_date", "consent"]
CELL_COLUMNS = ["campaign_id", "objective", "channel", "funding", "audience_id", "offer_id", "cell", "arm", "weight", "selected", "contacted", "selected_sample", "contacted_sample",
                "send_window_days", "first_send", "last_send"]
CONSENT = "check Formosa's consent list at send time"
WHAT_WE_LEARN = {
    "retention": "the save rate of a care call, and whether the Data boost lifts it, which decides Goal 1 at full scale",
    "upsell": "the Plan upgrade lift among eligible basic customers on this channel, against its break-even",
    "winback": "the caused share of win-back returns, against the break-even caused share",
    "acquire": "the incrementality of Google Search (new lines in on-weeks against off-weeks), against its break-even",
}
REPORTING = ("daily from Formosa's own channels: sent and delivered, opens on LINE, email and app push only (SMS and calls record no opens), clicks or replies, "
             "call conversations; daily spend, reach, impressions and clicks from the ad platforms; retail leaflet and QR-scan counts weekly; offer acceptances "
             "and cancellations daily; a paid new line linked when it opens. An owned send's full result is known about 30 days after it; the six-month credit "
             "only after six months (client answer, round 3)")


@dataclass
class Campaign:
    campaign_id: str
    brief: dict
    objective: str
    audience: object
    offer: object
    channel: str
    first_send: str
    last_send: str
    run_days: int
    months: int
    sizing: dict = field(default_factory=dict)
    money: dict = field(default_factory=dict)
    stop_rule: dict = field(default_factory=dict)
    copy: object = None
    send_list: pd.DataFrame = None
    qa: list = field(default_factory=list)
    verdict: str = checker.BLOCKED
    rules_checked: list = field(default_factory=list)
    assumed: list = field(default_factory=list)
    reserve_message: str = ""
    refusal: object = None
    agent_rules: str = ""


# ---------------------------------------------------------------- helpers

def _reg(tables: dict) -> dict:
    reg = tables["sizing.register"]
    return {"base": dict(zip(reg["id"], pd.to_numeric(reg["base"], errors="coerce"))), "low": dict(zip(reg["id"], pd.to_numeric(reg["low"], errors="coerce"))),
            "high": dict(zip(reg["id"], pd.to_numeric(reg["high"], errors="coerce")))}


def _send_cost(reg: dict, channel: str, cfg: dict) -> float:
    if channel == CALL:
        return float(reg["base"]["g2_send_cost_outbound_call_if_answered_converses"])
    key = "g2_send_cost_" + channel.lower().replace(" ", "_")
    return float(reg["base"].get(key, float("nan")))


def _treated_rate_upper(lift_table: pd.DataFrame, kind: str, pool: str) -> tuple:
    row = lift_table[(lift_table["pool_kind"] == kind) & (lift_table["pool"] == pool)]
    if not len(row):
        return float("nan"), float("nan"), (0, 0)
    r = row.iloc[0]
    k, n = int(r["conv_treated"]), int(r["rows_treated"])
    return wilson_ci(k, n)[1] / 100.0, float(k) / float(n) if n else float("nan"), (k, n)


def _break_even(tables: dict, goal_prefix: str, item_contains: str, scenario: str = "base") -> tuple:
    be = tables["sizing.break_evens"]
    row = be[be["goal"].str.startswith(goal_prefix) & be["item"].str.contains(item_contains, regex=False) & (be["scenario"] == scenario)]
    if not len(row):
        return float("nan"), ""
    return float(row.iloc[0]["break_even"]), str(row.iloc[0]["unit"])


def _dates(brief: dict, cfg: dict) -> tuple:
    first = dt.date.fromisoformat(brief["brief_date"]) + dt.timedelta(days=int(cfg["engine"]["setup_lead_days"]))
    run_days = int(brief["run_days"])
    window = int(cfg["facts"]["tracking_window_days"]["value"])
    pilot_end = cfg["facts"]["today"]["value"] + dt.timedelta(days=int(cfg["facts"]["pilot_days"]["value"]) - 1)
    if run_days <= window:
        from formosa.core.errors import InputError
        raise InputError("The campaign must allow a send day followed by the complete outcome window.")
    last_send = min(first + dt.timedelta(days=max(0, run_days - window - 1)), pilot_end - dt.timedelta(days=window))
    if last_send < first:
        from formosa.core.errors import InputError
        raise InputError("No complete outcome window fits before pilot end. Use an earlier brief date.")
    return first.isoformat(), last_send.isoformat(), run_days, max(1, run_days // 30)


def brief_order(brief_id: str) -> tuple:
    """Sort key that lists B1 before B1M before B2 (the plain ASCII order puts B1M first)."""
    head = brief_id.split("_")[0]
    digits = "".join(ch for ch in head if ch.isdigit())
    return (head[:1], int(digits) if digits else 0, head[1 + len(digits):], brief_id)


def _arms_text(weights: dict, eligible_share: float, objective: str) -> str:
    if objective == "retention":
        e, n = weights[arms_mod.ELIGIBLE], weights[arms_mod.NOT_ELIGIBLE]
        se, sn = sum(e.values()), sum(n.values())
        return ("boost-eligible cell (%.2f%% of the selected): held back %.0f%%, care only %.0f%%, care plus Data boost %.0f%%; not eligible (bill complaint, unlimited or unknown allowance): "
                "held back %.0f%%, care only %.0f%%; equal arms inside each cell, drawn before the send" % (
                    100 * eligible_share, 100 * e["held_back"] / se, 100 * e["care_only"] / se, 100 * e["care_boost"] / se, 100 * n["held_back"] / sn, 100 * n["care_only"] / sn))
    w = weights[arms_mod.ALL]
    return "held back %.0f%%; the rest contacted once with the offer" % (100 * w["held_back"] / sum(w.values()))


# ---------------------------------------------------------------- the builder

def build(result, audiences: dict, cat: dict, tables: dict, cfg: dict, limits: dict, schema: dict, drafts_folder, ledger, creative: dict,
          suppressed=None) -> Campaign:
    b = result.brief
    objective = b["objective"]
    channel = b["channel"]
    offer = cat[b["offer_id"]]
    audience = audiences.get(b["audience_id"]) if b["audience_id"] else None
    first_send, last_send, run_days, months = _dates(b, cfg)
    camp = Campaign(b["brief_id"], b, objective, audience, offer, channel, first_send, last_send, run_days, months, assumed=list(result.assumed))
    reg = _reg(tables)
    ratio = int(cfg["facts"]["sample_ratio"]["value"])
    margin = float(reg["base"]["margin"])
    funding = b.get("funding") or PILOT
    cap = float(b["budget_cap_twd"])
    creative_cost, creative_id = (creative.get(channel) or (0.0, "", "", 0))[:2]
    fee = float(cfg["assumptions"]["our_fee_twd"])
    send_cost = _send_cost(reg, channel, cfg)
    lift_table = tables["analysis.campaign_lift"]
    window_days = arms_mod.send_window_days(first_send, last_send)
    weights = arms_mod.weights_by_cell(cfg, objective)
    s = camp.sizing
    m = camp.money
    s.update({"creative_twd": creative_cost, "creative_campaign_id": creative_id, "send_cost_twd": send_cost, "fee_twd": fee, "funding": funding,
              "send_window_days": window_days, "weights": weights})

    if objective == "acquire":
        _build_acquire(camp, cat, tables, cfg, reg, margin, cap, creative_cost, fee)
    else:
        reach = float(audience.reach.get(channel, float("nan")))
        capacity = arms_mod.call_capacity(cfg, window_days) if channel == CALL else float("inf")
        if objective == "retention":
            boost_share = float(audience.members["offer_eligible"].mean()) if audience.customers_sample else 0.0
            if audience.eligible_share_at_scale is not None:
                boost_share = float(audience.eligible_share_at_scale)  # A1M: the sample members show the mechanics; the stratum's mix is A1's
            rate = 1.0  # no measured take-up for a retention offer: reserve the full cost
            c_share = arms_mod.contacted_share(weights, boost_share)
            offer_share = arms_mod.arm_share(weights, boost_share, arms_mod.ELIGIBLE, "care_boost") / c_share if c_share else 0.0
            reservation = send_cost + offer.cost_per_taker_twd * rate * offer_share
            s.update({"reservation_rate": rate, "reservation_rate_basis": "100%: no measured take-up for a retention offer (the fact sheet: save rate unknown)",
                      "boost_eligible_share": boost_share, "offer_share_of_contacted": offer_share})
        elif objective == "upsell":
            boost_share = 1.0
            rate, treated, (k, n) = _treated_rate_upper(lift_table, "eligible", "Plan upgrade among eligible customers")
            reservation = send_cost + offer.cost_per_taker_twd * rate
            s.update({"reservation_rate": rate, "reservation_rate_basis": "Wilson 95%% upper end of the eligible treated take-up %d of %d (03_campaign_lift.csv)" % (k, n),
                      "treated_rate": treated})
        else:  # winback
            boost_share = 1.0
            rate, treated, (k, n) = _treated_rate_upper(lift_table, "offer", "comeback_offer")
            reservation = send_cost + offer.cost_per_taker_twd * rate
            s.update({"reservation_rate": rate, "reservation_rate_basis": "Wilson 95%% upper end of the Comeback offer treated take-up %d of %d (03_campaign_lift.csv)" % (k, n),
                      "treated_rate": treated})
        c_share = arms_mod.contacted_share(weights, boost_share)
        budget_limited = math.floor((cap - creative_cost - fee) / reservation) if reservation > 0 else 0
        contacts = max(0.0, float(min(reach * c_share, capacity, budget_limited)))
        selected = contacts / c_share if c_share else 0.0
        held_back = selected - contacts
        selected_sample = min(audience.customers_sample, int(selected / ratio + 0.5))
        assigned = arms_mod.assign(audience.members, camp.campaign_id, cfg, selected_sample, weights)
        cells = arms_mod.cells_at_scale(selected, boost_share, weights)
        for cell in cells:
            in_cell = assigned[(assigned["cell"] == cell["cell"]) & (assigned["arm"] == cell["arm"])]
            cell["selected_sample"] = int(len(in_cell))
            cell["contacted"] = cell["selected"] if cell["arm"] != arms_mod.HELD_BACK else 0.0
            cell["contacted_sample"] = int((in_cell["group"] == "contacted").sum())
        s.update({"reachable_at_scale": reach, "capacity": capacity if capacity != float("inf") else "", "budget_limited": budget_limited, "contacts": contacts,
                  "selected": selected, "held_back": held_back, "holdout_share": held_back / selected if selected else 0.0, "eligible_share": boost_share,
                  "reservation_per_contact_twd": reservation, "selected_sample": int(len(assigned)),
                  "held_back_sample": int((assigned["group"] == "held_back").sum()), "contacted_sample": int((assigned["group"] == "contacted").sum()),
                  "calls_per_month": arms_mod.calls_per_month(contacts, window_days) if channel == CALL else 0.0, "customers_sample": audience.customers_sample,
                  "customers_at_scale": audience.scale(ratio)[0], "cells": cells})
        if objective == "retention":
            boost_arm = selected * arms_mod.arm_share(weights, boost_share, arms_mod.ELIGIBLE, "care_boost")
            offered = boost_arm  # the boost arm is drawn inside the eligible cell, so every customer in it can use the boost
            care_only_n = contacts - offered
            s.update({"boost_arm": boost_arm, "offer_offered": offered, "care_only_contacts": care_only_n, "arms": _arms_text(weights, boost_share, objective)})
            lines = {"sends": contacts * send_cost, "offers": offered * offer.cost_per_taker_twd, "creative": creative_cost, "fee": fee}
            g1 = tables["sizing.goal1"]

            def per_contact(scenario, arm):
                row = g1[(g1["scenario"] == scenario) & (g1["arm"] == arm)]
                return float(row.iloc[0]["value_per_contact_twd"]) if len(row) else float("nan")

            care = {k: per_contact(k, "care only") for k in ("low", "base", "high")}
            boost = {k: per_contact(k, "care plus Data boost") for k in ("low", "base", "high")}
            m["per_contact"] = {k: (care_only_n * care[k] + offered * boost[k]) / contacts if contacts else float("nan") for k in care}
            m["expected"] = {k: care_only_n * care[k] + offered * boost[k] for k in care}
            m["per_contact_detail"] = {"care only": care, "care plus Data boost": boost}
            be_care, _ = _break_even(tables, "Goal 1", "care-only break-even")
            be_boost, _ = _break_even(tables, "Goal 1", "care plus Data boost break-even")
            be_beats, _ = _break_even(tables, "Goal 1", "boost beats care")
            m["break_even"] = "care only pays above a %.2f%% save rate (s_care*); care plus Data boost above %.2f%% (s_boost*); the boost beats care alone above %.2f%% (04_break_evens.csv)" % (
                100 * be_care, 100 * be_boost, 100 * be_beats)
            m["break_even_values"] = {"s_care": be_care, "s_boost": be_boost, "boost_beats_care": be_beats}
            m["payback"] = "not defined for retention in Part 4: the credit is the kept customer's six months of revenue (V = bill x 6 x 60%)"
            m["basis"] = "estimated (sample x 130; the save rates are team assumptions until the pilot measures them): Part 4 per-contact values at the low, base and high scenarios"
            camp.agent_rules = ("Care first: ask the discovery question and listen. Offer the Data boost only if the customer says they may leave and can use it; "
                                "a customer with a bill complaint gets the care script with no offer. Read the offer as worded. Attempt the close at most three times; "
                                "when the customer has said no, thank them and end the call. Read the legal footer at the end of every call.")
        elif objective == "upsell":
            lines = {"sends": contacts * send_cost, "offers": contacts * rate * offer.cost_per_taker_twd, "creative": creative_cost, "fee": fee}
            s.update({"arms": _arms_text(weights, boost_share, objective), "offer_offered": contacts})
            earns = float(reg["base"]["g2_pu_earns"])
            treated = float(reg["base"]["g2_pu_treated_rate"])
            lifts = {k: float(reg[k]["g2_pu_lift_eligible"]) for k in ("low", "base", "high")}
            m["per_contact"] = {k: economics.upsell_value_per_contact_twd(lifts[k], earns, margin, treated, offer.cost_per_taker_twd, send_cost) for k in lifts}
            m["expected"] = {k: contacts * v for k, v in m["per_contact"].items()}
            key = "Outbound Call if answered converses" if channel == CALL else channel
            be, _ = _break_even(tables, "Goal 2", "plan upgrade break-even lift by %s" % key)
            m["break_even"] = "lift %.4f points by %s against the measured %.4f (range %.4f to %.4f) among eligible customers (04_break_evens.csv, 03_campaign_lift.csv)" % (
                be, channel, 100 * lifts["base"], 100 * lifts["low"], 100 * lifts["high"])
            m["break_even_values"] = {"lift_points": be, "measured_points": 100 * lifts["base"]}
            m["payback"] = "not defined for upsell in Part 4: the credit is the extra bill from the first month"
            m["basis"] = "estimated (a model on measured inputs): the eligible lift's Newcombe range at low and high, the Part 4 per-contact formula (economics.py)"
        else:
            lines = {"sends": contacts * send_cost, "offers": contacts * rate * offer.cost_per_taker_twd, "creative": creative_cost, "fee": fee}
            s.update({"arms": _arms_text(weights, boost_share, objective), "offer_offered": contacts})
            row = lift_table[(lift_table["pool_kind"] == "offer") & (lift_table["pool"] == "comeback_offer")].iloc[0]
            lifts = {"low": float(row["range_low"]) / 100, "base": float(row["lift_points"]) / 100, "high": float(row["range_high"]) / 100}
            earns = float(reg["base"]["g3_winback_revenue_per_return"])
            treated = float(s["treated_rate"])
            m["per_contact"] = {k: economics.upsell_value_per_contact_twd(lifts[k], earns, margin, treated, offer.cost_per_taker_twd, send_cost) for k in lifts}
            m["expected"] = {k: contacts * v for k, v in m["per_contact"].items()}
            be, _ = _break_even(tables, "Goal 3", "win-back break-even caused share")
            caused = tables["sizing.goal3"]
            cs = caused[(caused["block"] == "win-back") & (caused["item"] == "all win-back with the Comeback offer") & (caused["scenario"] == "base")]
            measured = float(cs.iloc[0]["caused_share"]) if len(cs) else float("nan")
            m["break_even"] = "caused share of credited win-back revenue %.2f%% against the measured %.2f%% (04_break_evens.csv, 04_goal3_new_customers.csv)" % (100 * be, 100 * measured)
            m["break_even_values"] = {"caused_share_pct": 100 * be, "measured_pct": 100 * measured}
            pb = caused[(caused["block"] == "win-back") & (caused["item"] == "win-back by channel: %s" % channel.lower())]
            m["payback"] = ("%.2f months per return on this channel (credited; 04_goal3_new_customers.csv)" % float(pb.iloc[0]["payback_months"])) if len(pb) else "not measured on this channel"
            m["basis"] = "estimated (a model on measured inputs): the pooled Comeback lift (range at low and high) x margin x credited revenue per return, minus offer and send costs"
        s["lines"] = lines
        s["reserved_total"] = float(sum(lines.values()))
        camp.send_list = _send_list(camp, assigned)

    ok, message = ledger.reserve(camp.campaign_id, camp.sizing["lines"], camp.sizing.get("calls_per_month", 0.0), months, funding=funding, cap_twd=cap)
    camp.reserve_message = message
    if not ok:
        from formosa.engine.brief import Refusal

        camp.refusal = Refusal("over_the_pilot_budget", message, "lower the budget cap, or move reserve from another campaign under the stop rule", field="budget_cap_twd")
    m["expected_loss_at_low_twd"] = min(0.0, float(m["expected"]["low"]))
    m["what_we_learn"] = WHAT_WE_LEARN[objective]
    _copy(camp, cat, cfg, limits, schema, drafts_folder)
    _stop_rule(camp, cfg)
    _qa(camp, cfg, cat, audiences, suppressed or set())
    return camp


def _build_acquire(camp: Campaign, cat: dict, tables: dict, cfg: dict, reg: dict, margin: float, cap: float, creative_cost: float, fee: float) -> None:
    b, s, m, offer, channel = camp.brief, camp.sizing, camp.money, camp.offer, camp.channel
    camps = tables["clean.campaigns"]
    on_channel = camps[camps["channel"] == channel]
    media_per_line = float(pd.to_numeric(on_channel["media_twd"], errors="coerce").sum()) / float(pd.to_numeric(on_channel["conversions"], errors="coerce").sum())
    gift_cost, gift_campaign, _, _, gift_n = offers.cost_for(offer.offer_id, channel, camps)
    media = float(b["media_spend_twd"].replace(",", ""))
    resized = False
    max_media = (cap - creative_cost - fee) / (1 + gift_cost / media_per_line)
    if media > max_media:
        media, resized = math.floor(max_media), True
    lines_expected = media / media_per_line
    acq = tables["analysis.acquisition_channels"]
    row = acq[acq["channel"] == channel].iloc[0]
    revenue_per_line = float(row["credited_revenue_twd"]) / float(row["new_lines"])
    lines = {"media": media, "offers": lines_expected * gift_cost, "creative": creative_cost, "fee": fee}
    total = float(sum(lines.values()))
    s.update({"media_twd": media, "media_per_line_twd": media_per_line, "expected_lines": lines_expected, "gift_cost_twd": gift_cost, "gift_campaign_id": gift_campaign,
              "gift_campaigns_n": gift_n, "resized": resized, "lines": lines, "reserved_total": total, "contacts": 0.0, "selected": 0.0, "held_back": 0.0,
              "reachable_at_scale": "", "capacity": "", "budget_limited": "", "selected_sample": 0, "held_back_sample": 0, "contacted_sample": 0, "calls_per_month": 0.0,
              "customers_sample": 0, "customers_at_scale": 0, "reservation_per_contact_twd": "", "offer_offered": lines_expected, "holdout_share": "", "eligible_share": "", "cells": [],
              "arms": "alternate weeks on and off for %s, fixed before launch (weeks 1, 3, 5 and so on run; 2, 4, 6 pause); new lines read from the click and store-code records against the off weeks" % channel})
    scen = {"low": float(reg["base"]["g3_paid_incrementality_owned"]) if "g3_paid_incrementality_owned" in reg["base"] else float("nan"),
            "base": float(cfg["sizing"]["paid_incrementality_mid"]), "high": 1.0}
    if scen["low"] != scen["low"]:
        lift = tables["analysis.campaign_lift"]
        all_row = lift[(lift["pool_kind"] == "all") & (lift["pool"] == "all held-back campaigns")]
        scen["low"] = float(all_row.iloc[0]["caused_share_pct"]) / 100 if len(all_row) else 0.0
    revenue = lines_expected * revenue_per_line
    m["expected"] = {k: economics.campaign_profit_twd(revenue, total, margin, i) for k, i in scen.items()}
    m["per_contact"] = {k: v / lines_expected if lines_expected else float("nan") for k, v in m["expected"].items()}
    m["incrementality_scenarios"] = scen
    be, _ = _break_even(tables, "Goal 3", "%s break-even incrementality" % channel)
    m["break_even"] = "incrementality %.1f%% (the share of credited lines the ads caused) for %s to pay back on the six-month credit (04_break_evens.csv); no ROAS is promised" % (100 * be, channel)
    m["break_even_values"] = {"incrementality_pct": 100 * be}
    g3 = tables["sizing.goal3"]
    pb = g3[(g3["block"] == "paid acquisition") & (g3["item"] == "channel: %s" % channel)]
    m["payback"] = ("%.2f months per line (credited; 04_goal3_new_customers.csv)" % float(pb.iloc[0]["payback_months"])) if len(pb) else "not measured"
    m["basis"] = "credited (campaign tool, no control group) x the Part 4 incrementality scenarios (owned caused share, 0.70, 1.0); media per line and revenue per line from the past %s campaigns" % channel
    camp.send_list = pd.DataFrame(columns=SEND_COLUMNS)


def _send_list(camp: Campaign, assigned: pd.DataFrame) -> pd.DataFrame:
    rows = assigned.copy()
    rows["campaign_id"] = camp.campaign_id
    rows["channel"] = camp.channel
    care_only = rows["care_only"].fillna(False).astype(bool) if "care_only" in rows else pd.Series(False, index=rows.index)
    gets_offer = (rows["group"] == "contacted") & ~care_only & (rows["arm"].isin(["care_boost", "contacted"]))
    rows["offer_id"] = [camp.offer.offer_id if g else "" for g in gets_offer]
    rows["first_send_date"] = camp.first_send
    rows["consent"] = CONSENT
    for col in ("reason_group", "care_only", "cell"):
        if col not in rows:
            rows[col] = ""
    return rows[SEND_COLUMNS].sort_values("priority_rank", kind="mergesort").reset_index(drop=True)


def _copy(camp: Campaign, cat: dict, cfg: dict, limits: dict, schema: dict, drafts_folder) -> None:
    templates.brand_guide(cfg)
    aud = camp.audience
    reason_counts = {}
    if aud is not None and aud.audience_id in ("A1", "A1M"):
        reason_counts = {k: int(v) for k, v in aud.members["reason_group"].value_counts().items()}
    elif aud is not None and aud.audience_id == "A2":
        reason_counts = {"labelled more_data note in the window": int(aud.members["more_data"].sum())}
    elif aud is not None:
        reason_counts = {"left in %s" % k: int(v) for k, v in aud.members["churn_date"].astype(str).str[:7].value_counts().sort_index().items()}
    request = drafts.build_request(camp.brief, aud, camp.offer, camp.channel, cfg, limits, reason_counts)
    camp.sizing["request"] = request
    saved = drafts.saved_drafts(drafts_folder, camp.campaign_id)
    camp.copy = drafts.assemble_variants(saved, request["request_sha256"], camp.channel, camp.offer, camp.objective, cfg, limits, schema)
    if camp.objective == "retention":
        # the care-only script or message: the recommended variant without the offer line, for customers who get care only
        rec = next((v for v in camp.copy.variants if v.recommended), None)
        if rec is not None:
            slots = {f: t for f, t, s in rec.fields if s not in ("code:offer_line", "code:footer", "assembled")}
            source = rec.source
            if cfg.get("demo_notice") and camp.channel == templates.CALL_CHANNEL:
                slots = templates.template_copy("retention", camp.channel)
                source = "template:retention"
            fields = templates.assemble(camp.channel, slots, camp.offer, cfg, source=source, with_offer=False)
            res = checker.check_message(camp.channel, fields, None, cfg, limits, with_offer=False)
            camp.copy.variants.append(drafts.Variant(len(camp.copy.variants) + 1, source + " (care only)", fields, res))
    sent = [v for v in camp.copy.variants if not v.result.blocked]
    camp.verdict = checker.PASS if (sent and camp.refusal is None) else checker.BLOCKED


def _stop_rule(camp: Campaign, cfg: dict) -> None:
    o = camp.objective
    m = camp.money
    pilot_end = (dt.date.fromisoformat(cfg["facts"]["today"]["value"].isoformat()) + dt.timedelta(days=int(cfg["facts"]["pilot_days"]["value"]) - 1)).isoformat()
    window = int(cfg["facts"]["tracking_window_days"]["value"])
    primary = {
        "retention": "churn of contacted against held-back customers (intention to treat: every selected customer counts in the arm drawn, called or not) at pilot day 90, and offer take-up per arm",
        "upsell": "Plan upgrade take-up of contacted against held-back customers within %d days of each send" % window,
        "winback": "returns on a new contract of contacted against held-back former customers within %d days of each send" % window,
        "acquire": "new lines linked by click id in on-weeks against off-weeks, read from the daily platform records",
    }[o]
    harm = {
        "retention": "churn of contacted against held back must not be higher; complaints after the call; a customer who asks not to be called is removed from every list",
        "upsell": "churn of contacted against held back within 90 days must not be higher; opt-outs or LINE blocks where the channel records them",
        "winback": "opt-outs or replies asking not to be contacted; no second send to a former customer who declined",
        "acquire": "cost per new line in on-weeks against the past %s cost per line; no new line credited to a family or business plan counts" % camp.channel,
    }[o]
    camp.stop_rule = {
        "primary outcome and window": primary,
        "smallest effect worth acting on": m["break_even"],
        "harm check": harm,
        "maximum run time": "%d days: first send %s, last send %s (so every contact's %d-day window closes before the pilot ends on %s)" % (camp.run_days, camp.first_send, camp.last_send, window, pilot_end),
        "checkpoint": "weekly, on daily data; an effect is judged only on contacts whose %d-day window has closed; copy is never judged on opens or clicks" % window,
        "what arrives and when": REPORTING,
        "read dates": "pilot day 90 on %s for churn, take-up and returns; the six-month credit on %s" % (pilot_end, _credit_read_date(cfg)),
        "expected loss at the low end (NT$)": "{:,}".format(int(round(m["expected_loss_at_low_twd"]))),
        "what we learn": m["what_we_learn"],
        "if the stop fires": "pause the sends; the unspent reserve moves to another approved campaign inside the NT$%s pilot without further approval (client answer, round 2)"
                             % "{:,}".format(int(cfg["facts"]["pilot_budget_twd"]["value"])),
        "analysis": "by intention to treat, against the held-back group drawn before the send with the run seed and the brief id",
    }


def _credit_read_date(cfg: dict) -> str:
    """The last day of the sixth calendar month counting the pilot's last month (the Part 4 value-claim date)."""
    end = dt.date.fromisoformat(cfg["facts"]["today"]["value"].isoformat()) + dt.timedelta(days=int(cfg["facts"]["pilot_days"]["value"]) - 1)
    months = int(cfg["facts"]["credit_months"]["value"])
    year, month = end.year, end.month + months - 1
    year, month = year + (month - 1) // 12, (month - 1) % 12 + 1
    first_next = dt.date(year + (month // 12), month % 12 + 1, 1)
    return (first_next - dt.timedelta(days=1)).isoformat()


def _qa(camp: Campaign, cfg: dict, cat: dict, audiences: dict, suppressed: set) -> None:
    sent = [v for v in camp.copy.variants if not v.result.blocked]
    all_findings = [f for v in camp.copy.variants for f in v.result.findings]
    sent_findings = [f for v in sent for f in v.result.findings]
    s, m = camp.sizing, camp.money
    send = camp.send_list if camp.send_list is not None else pd.DataFrame(columns=SEND_COLUMNS)
    contacted = send[send["group"] == "contacted"] if len(send) else send
    offer = camp.offer
    rows = []

    def add(no, status, detail):
        item = checker.QA_ITEMS[no - 1]
        rows.append({"campaign_id": camp.campaign_id, "item_no": no, "item": item[1], "status": status, "detail": detail, "how": item[2]})

    states = sorted({v.result.footer_state for v in sent})
    add(1, "pass" if sent and all(st in ("full", "short_ok") for st in states) else "fail", "footer state on the sent variants: %s" % (", ".join(states) or "no sent variant"))
    banned = [f for f in sent_findings if f.rule_id in ("banned_claim", "absolute")]
    add(2, "pass" if sent and not banned else "fail", "%d blocked variants kept out; banned findings on sent variants: %d" % (len(camp.copy.variants) - len(sent), len(banned)))
    kind = AUDIENCE_KIND[camp.audience.audience_id] if camp.audience is not None else "new_customer"
    problems = offers.compatible(cat, camp.objective, offer.offer_id, camp.channel, kind)
    add(3, "pass" if not problems else "fail", "%s (%s) for %s on %s: %s" % (offer.name, offer.offer_id, camp.objective, camp.channel, "; ".join(problems) or "fits"))
    camp.rules_checked.append("offer_compatibility")
    if camp.audience is not None:
        elig = _eligibility_failures(camp, cat)
        add(4, "pass" if not elig else "fail", "%d contacted customers checked; failures: %d%s" % (len(contacted), len(elig), (" (" + "; ".join(elig[:3]) + ")") if elig else ""))
    else:
        add(4, "pass", "no customer audience: an acquire campaign reaches people who are not customers yet")
    ex = dict(camp.audience.exclusions) if camp.audience is not None else {}
    add(5, "pass", "family and business removed %d; prepaid %d; contact cap %d; suppression %d (counted on 05_audiences.csv)" % (
        ex.get("family_business", 0), ex.get("prepaid", 0), ex.get("contact_cap", 0), ex.get("suppression", 0)) if camp.audience is not None else "no customer audience")
    overlap = set(send["sub_id"]) & suppressed if len(send) else set()
    add(6, "pass" if not overlap else "fail", "%d customers of this send list are in another live offer campaign" % len(overlap))
    numbers = [f for f in sent_findings if f.rule_id in ("number", "contact")]
    add(7, "pass" if sent and not numbers else "fail", "numbers allowed in the copy: %s; findings on sent variants: %d" % (", ".join(str(a) for a in offer.allowed_numbers) or "none", len(numbers)))
    brand = [f for f in sent_findings if f.rule_id in ("english_only", "money_format", "terminology", "exclamation_stacking", "offer_line_missing", "offer_line", "free_outside_offer",
                                                        "other_offer_named", "unapproved_offer", "dash", "stock_phrase", "slot_length")]
    add(8, "pass" if sent and not brand else "fail", "brand and house-style findings on sent variants: %d" % len(brand))
    if camp.audience is not None:
        add(9, "pass" if camp.audience.customers_sample and len(contacted) else "fail", "%s: %s; %d in the sample, %s at scale, as of %s" % (camp.audience.audience_id, camp.audience.rule_plain[:80] + "...", camp.audience.customers_sample,
                                                                           "{:,}".format(int(s["customers_at_scale"])), camp.audience.as_of))
    else:
        add(9, "pass", "no customer audience; sized by the media spend (the fact sheet: size acquisition with spend scenarios)")
    inside = s["reserved_total"] <= float(camp.brief["budget_cap_twd"]) + 1e-6 and camp.refusal is None and s.get("calls_per_month", 0) <= float(cfg["facts"]["call_cap_per_month"]["value"]) + 1e-6
    add(10, "pass" if inside else "fail", "reserved NT$%s against the cap NT$%s (%s funding); %s; calls a month %s over a %d-day send window" % (
        "{:,}".format(int(round(s["reserved_total"]))), "{:,}".format(int(float(camp.brief["budget_cap_twd"]))), s["funding"], camp.reserve_message,
        "{:,}".format(int(round(s.get("calls_per_month", 0)))), int(s["send_window_days"])))
    if camp.audience is not None:
        add(11, "pass", "held back %d of %d selected sample customers (stable_bucket with the run seed and the brief id, inside each eligibility cell); at scale %s of %s" % (
            s["held_back_sample"], s["selected_sample"], "{:,}".format(int(round(s["held_back"]))), "{:,}".format(int(round(s["selected"])))))
    else:
        add(11, "pass", "held-back design written before launch: alternate weeks on and off")
    add(12, "pass" if camp.stop_rule else "fail", "stop rule written before launch: %s" % camp.stop_rule.get("smallest effect worth acting on", "")[:100])
    rec = next((v for v in camp.copy.variants if v.recommended), None)
    if camp.copy.copy_source == "ai_draft":
        files = sorted({v.source.split(":", 1)[1].split(" ")[0] for v in camp.copy.variants if v.source.startswith("ai_draft")})
        add(13, "pass", "AI drafts %s with the prompt version, model, date, request hash and verdict in 05_draft_verdicts.csv" % ", ".join(files))
    else:
        add(13, "pass", "template copy (no valid saved draft for this brief): needs a live run for AI wording")
    add(14, "manual", "approver and date blank until the marketer signs the decision record; the brand-guide check by Vivian's team")
    camp.qa = rows
    camp.rules_checked.extend(sorted({f.rule_id for f in all_findings}) or ["footer", "banned_claim", "offer", "number", "brand", "house_style"])
    if any(r["status"] == "fail" for r in rows):
        camp.verdict = checker.BLOCKED


def _eligibility_failures(camp: Campaign, cat: dict) -> list:
    send = camp.send_list
    aud = camp.audience
    failures = []
    members = aud.members.set_index("sub_id")
    for _, r in send[send["group"] == "contacted"].iterrows():
        plan = members.loc[r["sub_id"], "plan_type"]
        if r["offer_id"]:
            kinds = cat[r["offer_id"]].audience_kinds
            if aud.audience_id in ("A1", "A1M") and not bool(members.loc[r["sub_id"], "offer_eligible"]):
                failures.append("%s offered the %s but is care only" % (r["sub_id"], cat[r["offer_id"]].name))
            if "former" in kinds and aud.audience_id != "A3":
                failures.append("%s is a current customer" % r["sub_id"])
            if r["offer_id"] == "plan_upgrade" and plan != "postpaid_basic":
                failures.append("%s is %s, not postpaid_basic" % (r["sub_id"], plan))
        if plan in ("family", "business"):
            failures.append("%s is %s" % (r["sub_id"], plan))
        if aud.audience_id != "A3" and plan == "prepaid":
            failures.append("%s is prepaid" % r["sub_id"])
    return failures


# ---------------------------------------------------------------- tables

def _f(value, digits=2):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return value
    return round(v, digits) if v == v else float("nan")


def campaign_row(camp: Campaign, cfg: dict) -> dict:
    s, m = camp.sizing, camp.money
    aud = camp.audience
    rec = next((v for v in camp.copy.variants if v.recommended), None)
    return {
        "campaign_id": camp.campaign_id, "brief_id": camp.brief["brief_id"], "objective": camp.objective, "goal": aud.goal if aud is not None else "Goal 3: win new customers (paid)",
        "audience_id": aud.audience_id if aud is not None else "", "who": aud.rule_plain if aud is not None else "people who are not customers yet, reached through %s" % camp.channel,
        "offer_id": camp.offer.offer_id, "offer_name": camp.offer.name, "channel": camp.channel, "funding": s["funding"], "brief_date": camp.brief["brief_date"], "first_send": camp.first_send,
        "last_send": camp.last_send, "run_days": camp.run_days, "months": camp.months, "send_window_days": s["send_window_days"], "customers_sample": s["customers_sample"],
        "customers_at_scale": s["customers_at_scale"],
        "reachable_at_scale": _f(s["reachable_at_scale"], 1), "capacity": _f(s["capacity"], 1), "budget_limited": s["budget_limited"], "contacts": _f(s["contacts"], 1),
        "selected": _f(s["selected"], 1), "held_back": _f(s["held_back"], 1), "holdout_share": _f(s["holdout_share"], 4), "eligible_share": _f(s["eligible_share"], 4), "arms": s["arms"],
        "offer_offered": _f(s["offer_offered"], 1),
        "selected_sample": s["selected_sample"], "held_back_sample": s["held_back_sample"], "contacted_sample": s["contacted_sample"], "budget_cap_twd": float(camp.brief["budget_cap_twd"]),
        "reservation_per_contact_twd": _f(s["reservation_per_contact_twd"], 4), "reserved_sends_twd": _f(s["lines"].get("sends", 0)), "reserved_offers_twd": _f(s["lines"].get("offers", 0)),
        "reserved_media_twd": _f(s["lines"].get("media", 0)), "reserved_creative_twd": _f(s["lines"].get("creative", 0)), "reserved_fee_twd": _f(s["lines"].get("fee", 0)),
        "reserved_total_twd": _f(s["reserved_total"]), "creative_campaign_id": s["creative_campaign_id"], "expected_low_twd": _f(m["expected"]["low"]),
        "expected_base_twd": _f(m["expected"]["base"]), "expected_high_twd": _f(m["expected"]["high"]), "per_contact_low_twd": _f(m["per_contact"]["low"]),
        "per_contact_base_twd": _f(m["per_contact"]["base"]), "per_contact_high_twd": _f(m["per_contact"]["high"]), "expected_loss_at_low_twd": _f(m["expected_loss_at_low_twd"]),
        "what_we_learn": m["what_we_learn"], "break_even": m["break_even"], "payback": m["payback"], "calls_per_month": _f(s.get("calls_per_month", 0), 1),
        "stop_rule": "; ".join("%s: %s" % (k, v) for k, v in camp.stop_rule.items() if k in ("primary outcome and window", "harm check", "maximum run time")),
        "copy_source": camp.copy.copy_source, "variants": len(camp.copy.variants), "recommended_variant": rec.variant if rec else "", "verdict": camp.verdict,
        "horizon": PER_CAMPAIGN, "measure": MARGIN, "basis": m["basis"],
        "note": (camp.refusal.message if camp.refusal else "") + ("; needs live run: no valid saved AI draft, template copy used" if camp.copy.needs_live_run else "")
                + ("; media resized to fit the cap" if s.get("resized") else "") + ("; assumed: " + ", ".join("%s=%s" % a for a in camp.assumed) if camp.assumed else ""),
    }


def cell_rows(camp: Campaign) -> list:
    """One row per cell x arm of a campaign with a customer audience (05_ in memory; Part 6 writes 06_pilot_cells.csv)."""
    s = camp.sizing
    rows = []
    for c in s.get("cells", []):
        rows.append({"campaign_id": camp.campaign_id, "objective": camp.objective, "channel": camp.channel, "funding": s["funding"],
                     "audience_id": camp.audience.audience_id if camp.audience is not None else "", "offer_id": camp.offer.offer_id if c["arm"] in ("care_boost", "contacted") else "",
                     "cell": c["cell"], "arm": c["arm"], "weight": c["weight"], "selected": round(c["selected"], 2), "contacted": round(c["contacted"], 2),
                     "selected_sample": c["selected_sample"], "contacted_sample": c["contacted_sample"], "send_window_days": s["send_window_days"],
                     "first_send": camp.first_send, "last_send": camp.last_send})
    return rows


def messages_rows(camp: Campaign) -> list:
    rows = []
    for v in camp.copy.variants:
        for f, t, src in v.fields:
            rows.append({"campaign_id": camp.campaign_id, "channel": camp.channel, "variant": v.variant, "field": f, "text": t, "source": src, "verdict": v.result.verdict,
                         "recommended": v.recommended})
    return rows


def findings_rows(camp: Campaign) -> list:
    rows = []
    for v in camp.copy.variants:
        rows.extend(checker.findings_frame_rows(v.result, source="campaign", campaign_id=camp.campaign_id, file="", variant=v.variant))
    return rows


def qa_rows(camp: Campaign) -> list:
    return list(camp.qa)


def decision_row(camp: Campaign, cfg: dict, replaces: str = "") -> dict:
    aud = camp.audience
    s = camp.sizing
    ai = ""
    if camp.copy.copy_source == "ai_draft":
        ai = "; ".join("%s: %s" % (name, status) for name, status, _, _ in camp.copy.drafts) + "; request %s" % s["request"]["request_sha256"][:12]
    else:
        ai = "template copy; request %s (no valid saved draft)" % s["request"]["request_sha256"][:12]
    return {"record_id": "%s_%s" % (camp.campaign_id, camp.brief["brief_date"]), "brief_id": camp.brief["brief_id"], "campaign_id": camp.campaign_id,
            "audience_id": aud.audience_id if aud is not None else "", "audience_rule": aud.rule_plain if aud is not None else "no customer audience (paid)",
            "customers_sample": s["customers_sample"], "customers_at_scale": s["customers_at_scale"], "selected": _f(s["selected"], 1), "held_back": _f(s["held_back"], 1),
            "offer_id": camp.offer.offer_id, "channel": camp.channel, "first_send": camp.first_send, "rules_checked": "; ".join(sorted(set(camp.rules_checked))),
            "verdict": camp.verdict, "copy_source": camp.copy.copy_source, "ai_record": ai, "approver": "", "approved_on": "", "replaces": replaces,
            "written_on": camp.brief["brief_date"]}
