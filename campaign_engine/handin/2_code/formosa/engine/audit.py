"""The audit of the 240 past campaigns: the same checker that gates new copy, run on the stored copy.

audit_campaigns(ctx, cat, limits) -> DataFrame (05_audit_campaigns.csv), one row per campaign:
    campaign_id, month, channel, channel_type, objective, offer_id, footer_state, banned_or_paraphrase (pattern
    and field), absolutes, body_id (1 to n over the distinct bodies with the footer removed, numbered by first
    campaign), states_offer_or_price, offer_allowed, offer_rule_note, target_segment_quality, holdout_pct,
    holdout_group, would_pass_today (the checker's verdict on the stored headline, body and cta), findings,
    house_style_info (em dash; "free" outside the offer wording), sample_message_agrees.
audit_findings(audit, tables, cfg) -> DataFrame (05_audit_findings.csv), ranked: finding, count, share_pct,
    why_it_matters, what_the_engine_does, priority, basis, source. Money and targeting rows are read from the
    Part 3 tables, never recomputed. Findings are framed as process gaps the engine closes.
footer_by_channel(audit) -> DataFrame (channel, full, short_ok, missing, other, campaigns) for the chart.
"""
import re

import pandas as pd

from formosa.cleaning import rules
from formosa.cleaning.campaigns import SAMPLE_MESSAGES_DIR
from formosa.engine import checker

AUDIT_COLUMNS = ["campaign_id", "month", "channel", "channel_type", "objective", "offer_id", "footer_state", "banned_or_paraphrase", "absolutes", "body_id",
                 "states_offer_or_price", "offer_allowed", "offer_rule_note", "target_segment_quality", "holdout_pct", "holdout_group", "would_pass_today",
                 "findings", "house_style_info", "sample_message_agrees"]
FINDING_COLUMNS = ["rank", "finding", "count", "of", "share_pct", "why_it_matters", "what_the_engine_does", "priority", "basis", "source"]
PAST_SLOTS = ["headline", "body", "cta"]
EM_DASH = chr(0x2014)


def _sample_text(ctx, file_name: str) -> str:
    path = ctx.paths.data_dir / SAMPLE_MESSAGES_DIR / str(file_name)
    if not file_name or not path.is_file():
        return ""
    return path.read_text(encoding="utf-8-sig")


def audit_campaigns(ctx, cat: dict, limits: dict) -> pd.DataFrame:
    cfg = ctx.config
    copy = ctx.tables["clean.copy"]
    camps = ctx.tables["clean.campaigns"].set_index("campaign_id")
    full, short = cfg["copy"]["footer_full"], cfg["copy"]["footer_short"]
    rows = []
    core_ids = {}
    for _, r in copy.sort_values("campaign_id", kind="mergesort").iterrows():
        cid = str(r["campaign_id"])
        c = camps.loc[cid]
        channel, offer_id = str(c["channel"]), str(c["offer_id"])
        offer = cat.get(offer_id)
        fields = [(f, str(r[f]), "stored") for f in PAST_SLOTS]
        res = checker.check_message(channel, fields, offer, cfg, limits, slots=PAST_SLOTS)
        core = str(r["body"]).replace(full, "").replace(short, "").strip()
        core_ids.setdefault(core, len(core_ids) + 1)
        banned = "; ".join("%s (%s)" % (f.matched, f.field) for f in res.findings if f.rule_id == "banned_claim")
        absolutes = "; ".join("%s (%s)" % (f.matched, f.field) for f in res.findings if f.rule_id == "absolute")
        core_text = core + " " + str(r["headline"]) + " " + str(r["cta"])
        states_offer = bool(re.search(r"NT\$|\d", core_text)) and (offer is not None and offer.customer_gets in core)
        states_price = bool(re.search(r"NT\$ ?\d|\d", core_text))
        info = []
        if EM_DASH in core_text:
            info.append("em dash")
        free_hits = [f.matched for f in res.findings if f.rule_id == "free_outside_offer"]
        if free_hits:
            info.append("'free' outside the offer wording (%s)" % ", ".join(sorted(set(h.lower() for h in free_hits))))
        sample = _sample_text(ctx, r["sample_message_file"])
        agrees = bool(sample) and str(r["headline"]).strip() in sample and (core.split("\n\n")[0].strip() in sample) and \
            ((full in sample) == (full in str(r["body"])))
        holdout = c["holdout_pct"]
        rows.append({
            "campaign_id": cid, "month": str(c["month"]), "channel": channel, "channel_type": str(c["channel_type"]), "objective": str(c["objective"]),
            "offer_id": offer_id, "footer_state": res.footer_state, "banned_or_paraphrase": banned, "absolutes": absolutes, "body_id": core_ids[core],
            "states_offer_or_price": states_offer or states_price, "offer_allowed": bool(c["offer_allowed"]) if pd.notna(c["offer_allowed"]) else True,
            "offer_rule_note": "" if pd.isna(c["offer_rule_note"]) else str(c["offer_rule_note"]), "target_segment_quality": str(c["target_segment_quality"]),
            "holdout_pct": "" if pd.isna(holdout) else int(holdout),
            "holdout_group": ("none" if int(holdout) == 0 else "%d%%" % int(holdout)) if (pd.notna(holdout)) else "paid (no held-back group)",
            "would_pass_today": res.verdict == checker.PASS, "findings": len(res.findings), "house_style_info": "; ".join(info), "sample_message_agrees": agrees,
        })
    return pd.DataFrame(rows, columns=AUDIT_COLUMNS)


def footer_by_channel(audit: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for channel in rules.CHANNELS:
        sub = audit[audit["channel"] == channel]
        if not len(sub):
            continue
        states = sub["footer_state"].value_counts()
        rows.append({"channel": channel, "full": int(states.get("full", 0)), "short_ok": int(states.get("short_ok", 0)), "missing": int(states.get("missing", 0)),
                     "other": int(len(sub) - states.get("full", 0) - states.get("short_ok", 0) - states.get("missing", 0)), "campaigns": int(len(sub))})
    return pd.DataFrame(rows, columns=["channel", "full", "short_ok", "missing", "other", "campaigns"])


def _pct(k, n) -> float:
    return round(100.0 * k / n, 2) if n else float("nan")


def audit_findings(audit: pd.DataFrame, tables: dict, cfg: dict) -> pd.DataFrame:
    n = len(audit)
    owned = audit[audit["channel_type"] == "owned"]
    money = tables["analysis.campaign_money"]
    waste = tables["analysis.targeting_waste"]
    lift = tables["analysis.campaign_lift"]
    total = money[money["group_kind"] == "total"].iloc[0]
    roaming = money[(money["group_kind"] == "objective") & (money["group"] == "roaming")].iloc[0]
    add_on = money[(money["group_kind"] == "offer") & (money["group"] == "data_add_on")].iloc[0]
    pu = waste[(waste["pool"] == "Plan upgrade") & (waste["measure"] == "reached customers who could not upgrade from basic")].iloc[0]
    da = waste[(waste["pool"] == "Data add-on") & (waste["measure"] == "reached customers already on unlimited data")].iloc[0]
    fb = waste[(waste["pool"] == "all owned campaigns") & (waste["measure"] == "reached family or business customers")].iloc[0]
    missing = int((audit["footer_state"] == "missing").sum())
    banned = audit[audit["banned_or_paraphrase"] != ""]
    no_offer = int((~audit["states_offer_or_price"]).sum())
    bodies = int(audit["body_id"].nunique())
    not_allowed = audit[~audit["offer_allowed"]]
    vague = int((audit["target_segment_quality"] == "vague").sum())
    missing_seg = int((audit["target_segment_quality"] == "missing").sum())
    no_holdout = owned[owned["holdout_pct"].astype(str) == "0"]
    with_holdout = owned[owned["holdout_pct"].astype(str) != "0"]
    retention = int((audit["objective"] == "retention").sum())
    em = int(audit["house_style_info"].str.contains("em dash").sum())
    free = int(audit["house_style_info"].str.contains("'free'").sum())
    channels_missing = ", ".join("%s %d of %d" % (r["channel"], r["missing"], r["campaigns"]) for _, r in footer_by_channel(audit).iterrows() if r["missing"])
    roaming_lift = lift[(lift["pool_kind"] == "objective") & (lift["pool"] == "roaming")].iloc[0]

    def row(finding, count, of, why, engine, priority, basis, source):
        return {"finding": finding, "count": count, "of": of, "share_pct": _pct(count, of) if of else float("nan"), "why_it_matters": why,
                "what_the_engine_does": engine, "priority": priority, "basis": basis, "source": source}

    rows = [
        row("legal footer missing from the body", missing, n,
            "the brand guide says a piece that omits the footer cannot go live; it is missing on every channel (%s)" % channels_missing,
            "the engine inserts the footer by code as the closing paragraph (the short terms line only on SMS and LINE) and blocks any message without it",
            1, "stored copy (02_campaign_copy.csv), checked by the same code that gates new copy", rules.brand_guide("in full, verbatim, as the closing paragraph of the body")),
        row("banned claim or close paraphrase in a headline ('never drops', all roaming)", int(len(banned)), n,
            "the brand guide bans 'Never drops a connection' and close paraphrases; coverage and reliability wording is the most common failure",
            "the checker blocks the seven banned claims, their paraphrases and every coverage, speed or reliability absolute on every field before review",
            1, "stored copy, checked by the same code that gates new copy", rules.brand_guide("it covers close paraphrases as well as the exact wording")),
        row("no offer or NT$ price stated in the body (%d bodies reused across %d campaigns)" % (bodies, n), no_offer, n,
            "the brand guide asks copy to say what the offer is; a customer who cannot see the offer or the price cannot act on it",
            "the engine writes the offer line from the fact sheet's wording by id, verbatim, and the body must state it",
            1, "stored copy with the footer removed: no digit and no NT$ amount", rules.brand_guide("Say what the offer is and who it's for")),
        row("Renewal discount sent to former customers on win-back campaigns", int(len(not_allowed)), n,
            "the fact sheet approves the Renewal discount for current postpaid customers only (%s)" % ", ".join("%s (%s)" % (r["campaign_id"], r["channel"]) for _, r in not_allowed.iterrows()),
            "the compatibility table refuses an offer outside its objective, channel and audience kind (the Comeback offer is the win-back offer)",
            1, "02_campaigns.csv offer_allowed (Part 2 rule)", rules.fact_sheet("Postpaid customers out of contract or within four months of the contract end")),
        row("Plan upgrade contacts whose latest recorded plan was not Basic", int(pu["rows_flagged"]), int(pu["treated_rows_in_file"]),
            "the offer moves Basic to Premium; this is a targeting diagnostic because plans at the time of contact are unavailable",
            "the Plan upgrade audience is active postpaid_basic by rule, with every exclusion counted",
            1, "03_targeting_waste.csv (latest plan values; a customer's plan on the contact date is not kept)", rules.CHECK_WE_RAN),
        row("Data add-on messages reached customers already on unlimited data", int(da["rows_flagged"]), int(da["treated_rows_in_file"]),
            "an extra allowance is no use to an unlimited customer", "data offers exclude unlimited and unknown allowances by rule; broad Data add-on sends are stopped",
            2, "03_targeting_waste.csv (latest allowance)", rules.CHECK_WE_RAN),
        row("owned sends reached family or business customers", int(fb["rows_flagged"]), int(fb["treated_rows_in_file"]),
            "family and business plans belong to other teams and are not marketed to in the pilot", "every audience excludes family and business first, with the count on the row",
            2, "03_targeting_waste.csv", rules.fact_sheet("flag those customers, but do not market to them in the pilot")),
        row("audience described as a vague label or not at all", vague + missing_seg, n,
            "%d vague ('everyone', 'broad target') and %d missing ('TBD'); a label does not say who got the message" % (vague, missing_seg),
            "the audience is a written rule in code with its count in the sample and at scale, and each exclusion counted",
            2, "02_campaigns.csv target_segment_quality (Part 2)", rules.CHECK_WE_RAN),
        row("credited against caused: six-month profit of the %d held-back campaigns" % int(total["campaigns"]), int(total["campaigns_losing_caused"]), int(total["campaigns"]),
            "spend NT$%s, credited six-month profit NT$%s, caused %s; %d of %d lose money on credited figures, %d on caused; roaming caused about nothing (lift %.4f points, range %.4f to %.4f), the Data add-on loses on credited figures in %d of %d"
            % (_n(total["spend_twd"]), _n(total["credited_profit_6m_twd"]), _money(total["caused_profit_6m_twd"]), int(total["campaigns_losing_credited"]), int(total["campaigns"]),
               int(total["campaigns_losing_caused"]), float(roaming_lift["lift_points"]), float(roaming_lift["range_low"]), float(roaming_lift["range_high"]),
               int(add_on["campaigns_losing_credited"]), int(add_on["campaigns"])),
            "every new campaign keeps a held-back group and is read against it; roaming pushes and broad Data add-on sends are refused with this evidence",
            1, "03_campaign_money.csv (caused: held-back groups; credited: the campaign tool)", rules.CHECK_WE_RAN),
        row("owned campaigns before July 2025 held nobody back", int(len(no_holdout)), int(len(owned)),
            "without a random held-back group a campaign's effect cannot be measured; %d owned campaigns from July 2025 hold 20%% back" % len(with_holdout),
            "a held-back group is drawn before every send with the run seed and saved with the send list", 2, "02_campaigns.csv holdout_pct", rules.data_sheet("Formosa started holding some customers back in July 2025")),
        row("no retention campaign has ever run", retention, n,
            "postpaid churn is the first objective, yet no past campaign aimed at keeping a customer; the save rate is unknown",
            "Goal 1 is a care call first, then the Data boost where it fits, read against a held-back group", 2, "02_campaigns.csv objective", rules.fact_sheet("never retention aimed at what individual customers signal")),
        row("house style: an em dash in the copy (information, not a compliance failure)", em, n,
            "a dash in the middle of a sentence reads as machine-written to many readers", "the engine's own copy carries no em or en dash", 3, "stored copy", rules.TEAM_ASSUMPTION),
        row("house style: 'free' outside an approved offer wording ('worry-free'; information)", free, n,
            "'free' invites a reading as a free month, which is not an approved offer", "'free' may appear only inside the approved wording of the Data add-on and the Roaming pass", 3, "stored copy",
            rules.fact_sheet("No free months, cash or bill waivers.")),
    ]
    out = pd.DataFrame(rows)
    out = out.sort_values(["priority", "share_pct"], ascending=[True, False], kind="mergesort").reset_index(drop=True)
    out.insert(0, "rank", range(1, len(out) + 1))
    return out[FINDING_COLUMNS]


def _n(value) -> str:
    return "{:,}".format(int(round(float(value))))


def _money(value) -> str:
    v = float(value)
    return ("minus NT$" if v < 0 else "NT$") + "{:,}".format(int(round(abs(v))))
