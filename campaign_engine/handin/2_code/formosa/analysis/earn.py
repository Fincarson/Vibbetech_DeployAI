"""Room to earn more (step H): the upsell and renewal pools, what a taker earns, break-even lift per channel.

call_shares(campaigns, contacts) -> conversation_share_past (clicks / sent pooled over the Outbound Call
    campaigns: a conversation is a `clicks` record, as the Part 2 cost fit used), answered_share (delivered on
    treated Outbound Call contact rows), call_campaigns, call_sent, call_conversations, call_rows_treated.
send_costs(campaigns, contacts, cfg, call_fit) -> {channel: NT$ per contact} with the two call costs from
    formosa.sizing.economics: "Outbound Call past" (per dial + per conversation x the past conversation share)
    and "Outbound Call if answered converses" (per dial + per conversation x the answered share, the high case
    for care calls to customers who just contacted support).
room_to_earn(customers, read_notes, lift_table, campaigns, contacts, cfg, call_fit) -> one row per pool: pool,
    offer, status, customers_sample, customers_at_scale, scale_low, scale_high, excluded_leave_signal,
    earns_per_taker_twd, offer_cost_twd, margin_per_caused_taker_twd (margin x earns), later_passes_needed_per_taker
    (Roaming pass only), lift_points, lift_low, lift_high, treated_rate_pct, send_cost_* and break_even_lift_* per
    channel (percentage points), basis, note.
Break-even lift per channel = (send cost per contact + treated rate x offer cost) / (margin x earns): the offer
    cost is charged once, through the treated rate, never again inside the margin per taker. Customers with a
    labelled leave signal are held out of the upsell pools when labels exist.
"""
import pandas as pd

from formosa.analysis.base import segment_masks
from formosa.analysis.common import ESTIMATE, PENDING, READY, TODAY, r2, r4, scale_fields
from formosa.cleaning import rules
from formosa.sizing import economics

COST_KEYS = list(rules.CHANNEL_PRICES) + [economics.CALL_PAST, economics.CALL_ANSWERED]
COLUMN_KEYS = {economics.CALL_PAST: "Outbound_Call_past", economics.CALL_ANSWERED: "Outbound_Call_if_answered_converses"}
EARN_COLUMNS = (["pool", "offer", "status", "customers_sample", "customers_at_scale", "scale_low", "scale_high",
                 "excluded_leave_signal", "earns_per_taker_twd", "offer_cost_twd", "margin_per_caused_taker_twd",
                 "later_passes_needed_per_taker", "lift_points", "lift_low", "lift_high", "treated_rate_pct"]
                + ["send_cost_" + COLUMN_KEYS.get(c, c.replace(" ", "_")) for c in COST_KEYS]
                + ["break_even_lift_" + COLUMN_KEYS.get(c, c.replace(" ", "_")) for c in COST_KEYS] + ["basis", "note"])
LEAVE_ANY = ("decided", "considering")


def column_key(cost_key: str) -> str:
    return COLUMN_KEYS.get(cost_key, cost_key.replace(" ", "_"))


def call_shares(campaigns: pd.DataFrame, contacts: pd.DataFrame) -> dict:
    calls = campaigns[campaigns["channel"] == rules.CALL_CHANNEL]
    sent = float(calls["sent"].astype(float).sum())
    conversations = float(calls["clicks"].astype(float).sum())
    rows = contacts[(contacts["channel"] == rules.CALL_CHANNEL) & (contacts["group"] == "treatment")]
    answered = float(rows["delivered"].fillna(0).astype(float).mean()) if len(rows) else 0.0
    return {"conversation_share_past": conversations / sent if sent else 0.0, "answered_share": answered,
            "call_campaigns": int(len(calls)), "call_sent": int(sent), "call_conversations": int(conversations),
            "call_rows_treated": int(len(rows))}


def send_costs(campaigns: pd.DataFrame, contacts: pd.DataFrame, cfg: dict, call_fit: dict | None) -> dict:
    shares = call_shares(campaigns, contacts)
    per_dial = float(call_fit["per_dial"]) if call_fit and call_fit.get("per_dial") is not None else 0.0
    per_conv = float(call_fit["per_conversation"]) if call_fit and call_fit.get("per_conversation") is not None else 0.0
    return economics.contact_costs_twd(rules.CHANNEL_PRICES, per_dial, per_conv, shares["conversation_share_past"],
                                       shares["answered_share"])


def _lift(lift_table: pd.DataFrame, pool: str) -> dict:
    row = lift_table[(lift_table["pool_kind"] == "eligible") & (lift_table["pool"] == pool)]
    if not len(row):
        return {"lift_points": float("nan"), "lift_low": float("nan"), "lift_high": float("nan"), "treated_rate_pct": float("nan")}
    r = row.iloc[0]
    return {"lift_points": r["lift_points"], "lift_low": r["range_low"], "lift_high": r["range_high"], "treated_rate_pct": r["rate_treated_pct"]}


def room_to_earn(customers: pd.DataFrame, read_notes: pd.DataFrame, lift_table: pd.DataFrame, campaigns: pd.DataFrame,
                 contacts: pd.DataFrame, cfg: dict, call_fit: dict | None = None) -> pd.DataFrame:
    ratio = int(cfg["facts"]["sample_ratio"]["value"])
    margin = float(cfg["facts"]["margin"]["value"])
    bills = cfg["facts"]["avg_bill_twd"]["value"]
    offers = cfg["offers"]
    masks, facts = segment_masks(customers, read_notes, cfg)
    labelled = read_notes[(read_notes["status"] == "labelled") & read_notes["leave_signal"].isin(LEAVE_ANY)]
    at_risk = customers["sub_id"].isin(set(labelled["sub_id"]))
    costs = send_costs(campaigns, contacts, cfg, call_fit)
    months = int(cfg["facts"]["credit_months"]["value"])
    rows = []

    def add(pool, offer_name, offer_key, sel, earns, note, lift_pool=None, status=READY, basis=TODAY, hold_out_at_risk=True,
            per_pass=False):
        exclude = facts["labels_exist"] and hold_out_at_risk
        removed = int((sel & at_risk).sum()) if exclude else 0
        sel2 = sel & ~at_risk if exclude else sel
        n = int(sel2.sum())
        cost = float(offers[offer_key]["cost_twd"]) if offer_key and "cost_twd" in offers[offer_key] else float("nan")
        has_earns = earns == earns and cost == cost
        margin_taker = economics.margin_on(earns, margin) if has_earns else float("nan")
        passes = economics.later_passes_needed(cost, earns, margin) if has_earns and per_pass else float("nan")
        lift = _lift(lift_table, lift_pool) if lift_pool else {"lift_points": float("nan"), "lift_low": float("nan"), "lift_high": float("nan"), "treated_rate_pct": float("nan")}
        sf = scale_fields(n, ratio)
        row = {"pool": pool, "offer": offer_name, "status": status, "customers_sample": n, "customers_at_scale": sf["at_scale"],
               "scale_low": sf["scale_low"], "scale_high": sf["scale_high"],
               "excluded_leave_signal": removed, "earns_per_taker_twd": r2(earns), "offer_cost_twd": r2(cost),
               "margin_per_caused_taker_twd": r2(margin_taker), "later_passes_needed_per_taker": r2(passes), **lift}
        treated_rate = lift["treated_rate_pct"] / 100.0 if lift["treated_rate_pct"] == lift["treated_rate_pct"] else float("nan")
        for key in COST_KEYS:
            col = column_key(key)
            row["send_cost_" + col] = r4(costs[key])
            if has_earns and margin_taker > 0 and treated_rate == treated_rate:
                row["break_even_lift_" + col] = r4(100.0 * economics.break_even_lift(costs[key], treated_rate, cost, margin, earns))
            else:
                row["break_even_lift_" + col] = float("nan")
        row["basis"] = basis
        row["note"] = note + ("; %d customers with a labelled leave signal held out" % removed if facts["labels_exist"] and offer_key in ("plan_upgrade", "data_add_on", "roaming_pass") else "")
        rows.append(row)

    upgrade_earns = float(bills["postpaid_premium"] - bills["postpaid_basic"]) * months
    add("active postpaid_basic", "Plan upgrade", "plan_upgrade", masks["S03"], upgrade_earns,
        "earns (premium bill minus basic bill) x %d months from the fact sheet averages; lift from the held-back campaigns among eligible customers; "
        "break-even lift = (send cost + treated rate x offer cost) / (margin x earns)" % months,
        lift_pool="Plan upgrade among eligible customers")
    add("active postpaid not on unlimited data", "Data add-on", "data_add_on", masks["S11"], 149.0 * (months - 2),
        "earns NT$149 a month from the third month (%d of %d months); no usage data, so the pool rests on the allowance" % (months - 2, months),
        lift_pool="Data add-on among eligible customers")
    travel = masks["S18"]
    add("active postpaid with a travel note (last 90 days)", "Roaming pass", "roaming_pass", travel, 499.0,
        "earns NT$499 for every later pass (first pass free): a taker must buy later_passes_needed_per_taker passes inside the credit "
        "to repay the free first pass; past broad roaming pushes caused about nothing, so only travel notes count",
        status=READY if facts["labels_exist"] else PENDING, per_pass=True)
    renewal = masks["S07"]
    add("active postpaid in the renewal window", "Renewal discount", "renewal_discount", renewal, float("nan"),
        "retention, not upsell: the value is a kept customer, handed to Part 4; no earns figure here; customers with a leave "
        "signal stay in (they are the ones to keep)", basis=TODAY, hold_out_at_risk=False)
    df = pd.DataFrame(rows, columns=EARN_COLUMNS)
    df["basis"] = df["basis"] + "; earnings are " + ESTIMATE
    return df
