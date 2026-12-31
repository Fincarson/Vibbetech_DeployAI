"""The offer catalogue: the nine approved offers from settings.toml, costed and fenced by code.

catalogue(cfg, campaigns) -> dict {offer_id: Offer}. Fails loudly (InvariantError) unless all nine offers are
    present and the six fixed costs sum as the fact sheet gives them (a dropped row must not pass silently).
Offer fields: offer_id, name, kind, customer_gets (the fact sheet's "What the customer gets", verbatim),
    cost_per_taker_twd (fixed) or the named past campaign and its figure (offer_twd / conversions of the
    campaign at the median cost per taker, the Part 4 rule), cost_campaign_id, cost_campaign_channel,
    cost_campaign_month, cost_campaigns_n, objectives, channels, eligibility_plain, eligibility_code,
    allowed_numbers (every number in the customer wording, so copy may carry no other), status, stop_evidence.
cost_for(offer, channel, campaigns) -> (cost per taker, campaign id, n) for a variable-cost offer on one
    channel (the Welcome gift costed on Google Search names CMP0190; on all channels CMP0169).
creative_cost_by_channel(campaigns) -> {channel: (creative_twd, campaign_id, n)}: the named campaign at the
    median creative_twd on the channel (same sort and index rule).
offers_table(cat) -> DataFrame for 05_offers.csv (one row per offer, sorted by offer_id).
compatible(cat, objective, offer_id, channel, audience_kind) -> list of plain-English problems (empty when the
    offer fits the objective, the channel and the audience kind: active_postpaid, postpaid_basic, former,
    new_customer).
named_campaign(rows, value_col, by) -> the row at index (n - 1) // 2 after sorting by value then campaign_id.
"""
import re
from dataclasses import dataclass, field

import pandas as pd

from formosa.cleaning import rules
from formosa.core.errors import InvariantError

NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
                "ten": 10, "eleven": 11, "twelve": 12}
OFFER_NAMES = {v: k for k, v in rules.OFFER_IDS.items()}  # offer_id -> the name campaigns.csv uses
FIXED_COST_OFFERS = ("data_boost", "renewal_discount", "device_credit", "plan_upgrade", "data_add_on", "roaming_pass")
VARIABLE_COST_OFFERS = ("welcome_gift", "in_store_new_line_gift", "comeback_offer")
STOPPED = {"roaming_pass": "roaming", "data_add_on": "data_add_on"}  # broad sends stopped (Part 4, decided); evidence read at run time
AUDIENCE_KINDS = ("active_postpaid", "postpaid_basic", "former", "new_customer")
ELIGIBILITY = {
    "data_boost": ("active postpaid customers not on unlimited data; a blank allowance is unknown and never assumed eligible",
                   "active & is_postpaid & unlimited_data == False", ("active_postpaid", "postpaid_basic")),
    "renewal_discount": ("active postpaid customers out of contract or within four months of the contract end (a blank contract_end counts as out of contract)",
                         "active & is_postpaid & contract_status in (out_of_contract, ends_within_4_months)", ("active_postpaid", "postpaid_basic")),
    "device_credit": ("active postpaid_premium customers only", "active & plan_type == 'postpaid_premium'", ("active_postpaid",)),
    "plan_upgrade": ("active postpaid_basic customers only", "active & plan_type == 'postpaid_basic'", ("postpaid_basic", "active_postpaid")),
    "data_add_on": ("active postpaid customers not on unlimited data (blank allowance excluded); broad sends are stopped",
                    "active & is_postpaid & unlimited_data == False", ("active_postpaid", "postpaid_basic")),
    "roaming_pass": ("active postpaid customers; broad pushes are stopped", "active & is_postpaid", ("active_postpaid", "postpaid_basic")),
    "welcome_gift": ("people who are not customers, reached through a paid ad", "not in the customer file; paid channel", ("new_customer",)),
    "in_store_new_line_gift": ("people who are not customers, opening a line in a store", "not in the customer file; Retail Promotion", ("new_customer",)),
    "comeback_offer": ("former customers only (left between 1 Jan and 30 Jun 2026)", "churn_flag == 1", ("former",)),
}
TABLE_COLUMNS = ["offer_id", "name", "kind", "objectives", "channels", "customer_gets", "cost_per_taker_twd", "cost_basis", "cost_campaign_id",
                 "cost_campaign_channel", "cost_campaign_month", "cost_campaigns_n", "cost_by_channel", "eligibility_plain", "eligibility_code",
                 "allowed_numbers", "status", "stop_evidence", "source"]


@dataclass
class Offer:
    offer_id: str
    name: str
    kind: str
    customer_gets: str
    cost_per_taker_twd: float
    cost_basis: str
    cost_campaign_id: str
    cost_campaign_channel: str
    cost_campaign_month: str
    cost_campaigns_n: int
    objectives: list
    channels: list
    eligibility_plain: str
    eligibility_code: str
    allowed_numbers: list
    audience_kinds: tuple
    status: str = "approved"
    stop_evidence: str = ""
    source: str = ""
    cost_by_channel: dict = field(default_factory=dict)


def allowed_numbers(text: str) -> list:
    """Every number in a wording: digit strings (commas removed) and the number words one to twelve, as ints or floats."""
    found = []
    for token in re.findall(r"\d[\d,]*(?:\.\d+)?", text):
        value = float(token.replace(",", ""))
        value = int(value) if value.is_integer() else value
        if value not in found:
            found.append(value)
    for word, value in NUMBER_WORDS.items():
        if re.search(r"\b%s\b" % word, text, re.IGNORECASE) and value not in found:
            found.append(value)
    return found


def named_campaign(rows: pd.DataFrame, value_col: str, by: str = "campaign_id") -> pd.Series:
    """The campaign at the median: sorted by `value_col` then campaign_id, index (n - 1) // 2."""
    ordered = rows.sort_values([value_col, by], kind="mergesort").reset_index(drop=True)
    return ordered.iloc[(len(ordered) - 1) // 2]


def _with_cost_per_taker(campaigns: pd.DataFrame, offer_id: str) -> pd.DataFrame:
    rows = campaigns[campaigns["offer_id"] == offer_id].copy()
    conv = pd.to_numeric(rows["conversions"], errors="coerce").fillna(0)
    rows = rows[conv > 0].copy()
    rows["cost_per_taker"] = pd.to_numeric(rows["offer_twd"], errors="coerce") / pd.to_numeric(rows["conversions"], errors="coerce")
    return rows


def cost_for(offer_id: str, channel, campaigns: pd.DataFrame) -> tuple:
    """(cost per taker, named campaign id, channel, month, n) for a variable-cost offer on `channel` (None = all channels)."""
    rows = _with_cost_per_taker(campaigns, offer_id)
    if channel is not None:
        rows = rows[rows["channel"] == channel]
    if not len(rows):
        return float("nan"), "", "", "", 0
    row = named_campaign(rows, "cost_per_taker")
    return round(float(row["cost_per_taker"]), 2), str(row["campaign_id"]), str(row["channel"]), str(row["month"]), int(len(rows))


def creative_cost_by_channel(campaigns: pd.DataFrame) -> dict:
    """{channel: (creative_twd, campaign_id, month, n)}: the campaign at the median creative_twd on the channel."""
    out = {}
    rows = campaigns.copy()
    rows["creative"] = pd.to_numeric(rows["creative_twd"], errors="coerce")
    for channel in rules.CHANNELS:
        sub = rows[(rows["channel"] == channel) & rows["creative"].notna()]
        if not len(sub):
            continue
        row = named_campaign(sub, "creative")
        out[channel] = (float(row["creative"]), str(row["campaign_id"]), str(row["month"]), int(len(sub)))
    return out


def catalogue(cfg: dict, campaigns=None) -> dict:
    """Build the nine offers; raise InvariantError on a missing row or a wrong fixed-cost sum. Without the clean
    campaigns table (a recheck needs only wording and numbers) the variable costs stay blank."""
    offers_cfg = cfg["offers"]
    if campaigns is None:
        campaigns = pd.DataFrame(columns=["campaign_id", "offer_id", "conversions", "offer_twd", "channel", "month"])
    missing = [k for k in rules.OFFER_IDS.values() if k not in offers_cfg]
    if missing:
        raise InvariantError("settings.toml lacks the approved offers %s" % missing)
    cat = {}
    for offer_id in rules.OFFER_IDS.values():
        table = offers_cfg[offer_id]
        plain, code, kinds = ELIGIBILITY[offer_id]
        source = '%s: "%s"' % (table["file"], table["customer_gets_quote"])
        if "cost_twd" in table:
            cost, basis, cid, cch, cmonth, n, by_channel = float(table["cost_twd"]), "fixed (fact sheet)", "", "", "", 0, {}
        else:
            cost, cid, cch, cmonth, n = cost_for(offer_id, None, campaigns)
            basis = "named past campaign at the median cost per taker (offer_twd / conversions)"
            by_channel = {}
            for channel in table["channels"]:
                c_cost, c_id, _, c_month, c_n = cost_for(offer_id, channel, campaigns)
                if c_n:
                    by_channel[channel] = (c_cost, c_id, c_month, c_n)
        cat[offer_id] = Offer(offer_id=offer_id, name=OFFER_NAMES[offer_id], kind=table["kind"], customer_gets=table["customer_gets"],
                              cost_per_taker_twd=cost, cost_basis=basis, cost_campaign_id=cid, cost_campaign_channel=cch, cost_campaign_month=cmonth,
                              cost_campaigns_n=n, objectives=list(table["objectives"]), channels=list(table["channels"]), eligibility_plain=plain,
                              eligibility_code=code, allowed_numbers=allowed_numbers(table["customer_gets"]), audience_kinds=kinds,
                              status="stopped (broad sends)" if offer_id in STOPPED else "approved", source=source, cost_by_channel=by_channel)
    total = sum(cat[k].cost_per_taker_twd for k in FIXED_COST_OFFERS)
    expected = sum(float(offers_cfg[k]["cost_twd"]) for k in FIXED_COST_OFFERS)
    if len(cat) != len(rules.OFFER_IDS) or abs(total - expected) > 1e-9:
        raise InvariantError("offer catalogue: %d offers, fixed costs sum %.0f (expected %d offers, sum %.0f)"
                             % (len(cat), total, len(rules.OFFER_IDS), expected))
    return cat


def add_stop_evidence(cat: dict, campaign_lift: pd.DataFrame, campaign_money: pd.DataFrame) -> None:
    """Fill stop_evidence for the stopped offers from the Part 3 tables (read, never recomputed)."""
    for offer_id, pool in STOPPED.items():
        lift = campaign_lift[(campaign_lift["pool_kind"] == "objective") & (campaign_lift["pool"] == pool)] if pool == "roaming" else \
            campaign_lift[(campaign_lift["pool_kind"] == "offer") & (campaign_lift["pool"] == offer_id)]
        money = campaign_money[(campaign_money["group_kind"] == "offer") & (campaign_money["group"] == offer_id)]
        parts = []
        if len(lift):
            r = lift.iloc[0]
            parts.append("pooled lift %.4f points (range %.4f to %.4f) on %s" % (float(r["lift_points"]), float(r["range_low"]), float(r["range_high"]),
                                                                                 "%d held-back campaigns" % int(money.iloc[0]["campaigns"]) if len(money) else "the held-back campaigns"))
        if len(money):
            m = money.iloc[0]
            parts.append("caused six-month profit %s; losing on credited figures in %d of %d campaigns"
                         % (_signed(float(m["caused_profit_6m_twd"])), int(m["campaigns_losing_credited"]), int(m["campaigns"])))
        cat[offer_id].stop_evidence = "; ".join(parts) + " (03_campaign_lift.csv, 03_campaign_money.csv)"


def _signed(value: float) -> str:
    text = "NT$" + "{:,}".format(int(round(abs(value))))
    return ("minus " + text) if value < 0 else text


def offers_table(cat: dict) -> pd.DataFrame:
    rows = []
    for offer_id in sorted(cat):
        o = cat[offer_id]
        rows.append({
            "offer_id": o.offer_id, "name": o.name, "kind": o.kind, "objectives": "; ".join(o.objectives), "channels": "; ".join(o.channels),
            "customer_gets": o.customer_gets, "cost_per_taker_twd": o.cost_per_taker_twd, "cost_basis": o.cost_basis, "cost_campaign_id": o.cost_campaign_id,
            "cost_campaign_channel": o.cost_campaign_channel, "cost_campaign_month": o.cost_campaign_month, "cost_campaigns_n": o.cost_campaigns_n,
            "cost_by_channel": "; ".join("%s: %s NT$%.2f of %d" % (ch, v[1], v[0], v[3]) for ch, v in o.cost_by_channel.items()),
            "eligibility_plain": o.eligibility_plain, "eligibility_code": o.eligibility_code,
            "allowed_numbers": "; ".join(str(n) for n in o.allowed_numbers), "status": o.status, "stop_evidence": o.stop_evidence, "source": o.source,
        })
    return pd.DataFrame(rows, columns=TABLE_COLUMNS)


def compatible(cat: dict, objective: str, offer_id: str, channel: str, audience_kind: str) -> list:
    """Plain-English problems with an objective, offer, channel and audience combination (empty = fits)."""
    problems = []
    if offer_id not in cat:
        approved = ", ".join(cat[k].name for k in sorted(cat))
        return ["'%s' is not an approved offer. The approved offers are: %s." % (offer_id, approved)]
    o = cat[offer_id]
    if objective not in o.objectives:
        problems.append("the %s is approved for %s, not for a %s campaign" % (o.name, " or ".join(o.objectives), objective))
    if channel and channel not in o.channels:
        problems.append("the %s does not run on %s; its channels are %s" % (o.name, channel, ", ".join(o.channels)))
    if audience_kind and audience_kind not in o.audience_kinds:
        problems.append("the %s is for %s; the audience here is %s" % (o.name, o.eligibility_plain, audience_kind.replace("_", " ")))
    return problems
