"""The campaign pack: an Excel workbook and a Markdown file a marketer reads, edits and signs; deterministic bytes.

sheets(camp, cfg) -> ordered dict of sheet name to DataFrame: Summary, Brief, Audience, Messages (with an
    editable final_text column), QA, Money, Stop rule, Decision record, Send list.
markdown(camp, cfg) -> the Markdown pack (Summary, Messages, QA, and the refusal or needs-live-run note).
write_pack(camp, cfg, folder, name) -> (xlsx path, md path) through core.io (fixed document dates).
refusal_markdown(brief_values, refusal) / questions_markdown(brief_values, questions): the two other answers a
    brief can get, as plain English.
read_pack(path) -> (brief values, message rows with final_text) for `--recheck`.
PRIORITIES: how the engine weighs objectives (client answer, round 3), repeated on every Summary sheet.
"""
from pathlib import Path

import pandas as pd

from formosa.core.io import write_text, write_xlsx
from formosa.engine import checker, templates

PRIORITIES = [
    "1. Postpaid churn first: for the same customer Goal 1 (the care call) beats Goal 2 (upsell), and Goal 1 gets the call capacity first.",
    "2. No marketing during a bill complaint: a labelled bill-problem note in the 90-day window removes the customer from every marketing audience; in Goal 1 that customer gets the care call with no offer.",
    "3. One offer per customer at a time, and at most two marketing messages per customer per 30 days.",
    "4. Then expected NT$: six-month-credit margin net of all costs, measured against a held-back group.",
    "5. A campaign whose low end is a loss may still run as a pilot arm when the pack shows the expected loss and what it teaches; a brief whose base and high are both losses and teaches nothing new is refused.",
]
PERMISSION = ("The engine drafts and checks; a marketer approves every send, any new offer and any budget above the cap. Nothing is sent by the code.")


def _n(value) -> str:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    if v != v:
        return "n/a"
    sign = "minus " if v < 0 else ""
    return sign + "NT$" + "{:,}".format(int(round(abs(v))))


def _count(value) -> str:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    return "{:,}".format(int(round(v))) if v == v else "n/a"


def _recommended(camp):
    return next((v for v in camp.copy.variants if v.recommended), None)


def copy_preview(camp, cfg: dict) -> dict | None:
    recommended = _recommended(camp)
    if camp.verdict != checker.PASS or recommended is None:
        return None
    separate = templates.CHANNEL_SHAPES[camp.channel]["separate"]
    variants = []
    for variant in camp.copy.variants:
        if variant.result.blocked:
            continue
        texts = {field: text for field, text, _ in variant.fields}
        body = next(text for _, text, source in variant.fields if source == "assembled")
        variants.append({
            "number": variant.variant,
            "recommended": variant.recommended,
            "careOnly": variant.source.endswith(" (care only)"),
            "copySource": "ai" if variant.source.startswith("ai_draft:") else "template",
            "fields": [{"field": field, "text": texts[field]} for field in separate if texts.get(field)],
            "body": body,
        })
    summary = dict(summary_rows(camp, cfg))
    return {
        "idea": camp.brief["single_minded_idea"],
        "channel": camp.channel,
        "audience": summary["who"],
        "offer": camp.offer.name,
        "offerTerms": camp.offer.customer_gets,
        "agentRules": camp.agent_rules,
        "copySource": "ai" if camp.copy.copy_source == "ai_draft" else "template",
        "demo": bool(cfg.get("demo_notice")),
        "brandChecked": True,
        "variants": variants,
    }


def summary_rows(camp, cfg: dict) -> list:
    s, m = camp.sizing, camp.money
    aud = camp.audience
    rec = _recommended(camp)
    first_line = ""
    if rec is not None:
        lead = next((t for f, t, _ in rec.fields if f in ("headline", "subject", "title", "opening")), "")
        first_line = lead
    who = ("%s: %s (%s in the sample, %s at scale)" % (aud.audience_id, aud.rule_plain, _count(aud.customers_sample), _count(s["customers_at_scale"]))
           if aud is not None else "people who are not customers yet, reached through %s (sized by the media spend)" % camp.channel)
    rows = [
        ("campaign", camp.campaign_id),
        ("verdict", camp.verdict + ("" if camp.verdict == checker.PASS else ": see the QA sheet")),
        ("who", who),
        ("offer", "%s (%s): %s" % (camp.offer.name, camp.offer.offer_id, camp.offer.customer_gets)),
        ("channel", camp.channel),
        ("message", "variant %s recommended: %s" % (rec.variant, first_line) if rec is not None else "no variant passes the checker"),
        ("timing", "brief %s; first send %s (brief date plus %d days of setup); last send %s; run %d days" % (
            camp.brief["brief_date"], camp.first_send, int(cfg["engine"]["setup_lead_days"]), camp.last_send, camp.run_days)),
        ("contacts", "%s contacted at scale, %s held back (%s selected); %s" % (_count(s["contacts"]), _count(s["held_back"]), _count(s["selected"]), s["arms"])
         if aud is not None else "%s expected new lines from NT$%s of media; %s" % (_count(s["expected_lines"]), _count(s["media_twd"]), s["arms"])),
        ("money reserved", "%s against the cap %s (sends %s, offers %s, media %s, creative %s from %s, fee %s)" % (
            _n(s["reserved_total"]), _n(camp.brief["budget_cap_twd"]), _n(s["lines"].get("sends", 0)), _n(s["lines"].get("offers", 0)), _n(s["lines"].get("media", 0)),
            _n(s["lines"].get("creative", 0)), s["creative_campaign_id"] or "n/a", _n(s["lines"].get("fee", 0)))),
        ("expected value", "%s to %s, base %s (six-month-credit margin net of costs; %s)" % (_n(m["expected"]["low"]), _n(m["expected"]["high"]), _n(m["expected"]["base"]), ("simulated preview assumptions" if cfg.get("demo_notice") else m["basis"]))),
        ("break-even", m["break_even"]),
        ("payback", m["payback"]),
        ("expected loss at the low end", _n(m["expected_loss_at_low_twd"])),
        ("what we learn", m["what_we_learn"]),
        ("stop rule", camp.stop_rule.get("maximum run time", "") + "; " + camp.stop_rule.get("checkpoint", "")),
        ("why this audience, why this offer", "The engine applied its audience and offer rules to the invented inputs." if cfg.get("demo_notice") else _why(camp)),
        ("copy source", camp.copy.copy_source + (" (needs a live run: no valid saved AI draft for this brief, template copy used)" if camp.copy.needs_live_run else "")),
        ("permission", PERMISSION),
        ("how the engine weighs objectives", " ".join(PRIORITIES)),
    ]
    if cfg.get("demo_notice"):
        rows.insert(0, ("data source", cfg["demo_notice"]))
    if camp.agent_rules:
        rows.append(("agent rules (call script)", camp.agent_rules))
    if camp.assumed:
        rows.append(("assumed", "; ".join("%s = %s (assumed)" % a for a in camp.assumed)))
    if camp.refusal is not None:
        rows.append(("refusal", "%s: %s Fix: %s" % (camp.refusal.rule_id, camp.refusal.message, camp.refusal.fix)))
    return rows


def _why(camp) -> str:
    o = camp.objective
    if o == "retention":
        be = camp.money.get("break_even_values", {})
        contact = "call" if camp.channel == "Outbound Call" else "message"
        return ("Postpaid churn is the first objective and the notes are the only dated signal: a leave note lifted 60-day churn about 12x out of time. "
                "A care %s first because the save rate is unknown and the contact alone pays above a %.2f%% save rate; the Data boost (NT$%s per taker) only where the "
                "customer can use it, because it needs about %.1f%% to pay and beats the contact alone only above %.1f%% (04_break_evens.csv)." % (
                    contact, 100 * be.get("s_care", float("nan")), _count(camp.offer.cost_per_taker_twd), 100 * be.get("s_boost", float("nan")), 100 * be.get("boost_beats_care", float("nan"))))
    if o == "upsell":
        return ("Offer the Plan upgrade to active Basic customers without a recent leave signal. Historical plan values are snapshots, "
                "so they cannot establish past eligibility or prove the offer pays. Compare take-up and net value against the held-back group, "
                "including NT$%s per taker and the cost of contact." % _count(camp.offer.cost_per_taker_twd))
    if o == "winback":
        return ("Former customers are Goal 3's cheapest source of lines (credited ROAS 4.7); the Comeback offer is the only approved win-back offer, costed from the named past campaign. "
                "The caused share (56%) sits above the 35% break-even but rests on few held-back conversions, so the held-back group here is the measurement.")
    return ("Google Search is the only paid channel above its credited break-even, and nobody knows how many of its lines the ads caused: the on and off weeks measure that "
            "(break-even incrementality 94%). The Welcome gift is the approved offer for new lines after a paid ad, costed from the named past campaign.")


def sheets(camp, cfg: dict) -> dict:
    s, m = camp.sizing, camp.money
    aud = camp.audience
    out = {}
    out["Summary"] = pd.DataFrame(summary_rows(camp, cfg), columns=["item", "value"])
    brief_rows = [("pack_version", "pack_v1"), ("campaign_id", camp.campaign_id)] + [(k, v) for k, v in camp.brief.items()] + \
        [("resolved_audience_id", aud.audience_id if aud is not None else ""), ("resolved_offer_id", camp.offer.offer_id), ("resolved_channel", camp.channel),
         ("first_send", camp.first_send), ("request_sha256", s["request"]["request_sha256"])]
    out["Brief"] = pd.DataFrame(brief_rows, columns=["field", "value"])
    if aud is not None:
        a_rows = [("audience_id", aud.audience_id), ("goal", aud.goal), ("rule (plain English)", aud.rule_plain), ("rule (code)", aud.rule_code), ("as of", aud.as_of),
                  ("customers before exclusions (sample)", aud.customers_before), ("customers after exclusions (sample)", aud.customers_sample),
                  ("customers at scale (sample x %d)" % int(cfg["facts"]["sample_ratio"]["value"]), _count(s["customers_at_scale"]))]
        a_rows += [("excluded: " + name.replace("_", " "), count) for name, count in aud.exclusions]
        if aud.care_only_counts:
            a_rows += [("care only: " + k.replace("_", " "), v) for k, v in aud.care_only_counts.items()]
        a_rows += [("reach by %s at scale" % ch, _count(v)) for ch, v in aud.reach.items()]
        a_rows += [("reach basis", aud.reach_basis), ("evidence", aud.evidence), ("priority order", aud.priority_rule), ("notes without a saved label (review queue)", aud.notes_unknown),
                   ("selected (sample, in priority order)", s["selected_sample"]), ("held back (sample)", s["held_back_sample"]), ("contacted (sample)", s["contacted_sample"]),
                   ("basis", aud.basis), ("note", aud.note)]
    else:
        a_rows = [("audience", "none: an acquire campaign reaches people who are not customers yet"), ("sizing", "media spend NT$%s at NT$%.2f of media per credited line on %s (past campaigns)"
                  % (_count(s["media_twd"]), s["media_per_line_twd"], camp.channel)), ("expected new lines", _count(s["expected_lines"])),
                  ("gift cost per line", "NT$%.2f from %s (of %d %s campaigns with the Welcome gift)" % (s["gift_cost_twd"], s["gift_campaign_id"], s["gift_campaigns_n"], camp.channel)),
                  ("held-back design", s["arms"]), ("resized", "media reduced to fit the cap" if s.get("resized") else "no")]
    out["Audience"] = pd.DataFrame(a_rows, columns=["item", "value"])
    msg_rows = []
    for v in camp.copy.variants:
        for f, t, src in v.fields:
            msg_rows.append({"variant": v.variant, "field": f, "text": t, "source": src, "verdict": v.result.verdict, "recommended": v.recommended,
                             "final_text": t if src not in ("assembled",) else ""})
    out["Messages"] = pd.DataFrame(msg_rows, columns=["variant", "field", "text", "source", "verdict", "recommended", "final_text"])
    findings = []
    for v in camp.copy.variants:
        for f in v.result.findings:
            findings.append({"variant": v.variant, "rule_id": f.rule_id, "severity": f.severity, "field": f.field, "matched": f.matched, "fix": f.fix})
    out["Findings"] = pd.DataFrame(findings, columns=["variant", "rule_id", "severity", "field", "matched", "fix"])
    out["QA"] = pd.DataFrame([{k: r[k] for k in ("item_no", "item", "status", "detail", "how")} for r in camp.qa], columns=["item_no", "item", "status", "detail", "how"])
    money_rows = [("budget cap", camp.brief["budget_cap_twd"], "per campaign", "cap", "the brief")]
    for line in ("sends", "offers", "media", "creative", "fee"):
        if line in s["lines"]:
            money_rows.append(("reserved: " + line, round(s["lines"][line], 2), "per campaign (the run)", "reserved, not spent", "a card hold against the NT$2.5M pilot"))
    money_rows.append(("reserved: total", round(s["reserved_total"], 2), "per campaign (the run)", "reserved, not spent", camp.reserve_message))
    if aud is not None:
        money_rows.append(("reservation per contact", s["reservation_per_contact_twd"], "per contacted customer", "send cost + offer cost x reservation rate", s["reservation_rate_basis"]))
    for end in ("low", "base", "high"):
        money_rows.append(("expected value (%s)" % end, round(m["expected"][end], 2), "per campaign (the run), a six-month credit", "margin net of costs", m["basis"]))
        money_rows.append(("per contact (%s)" % end, round(m["per_contact"][end], 4), "per contacted customer" if aud is not None else "per expected new line", "margin net of costs", m["basis"]))
    money_rows += [("break-even", m["break_even"], "", "", "04_break_evens.csv"), ("payback", m["payback"], "", "", "Part 4"),
                   ("expected loss at the low end", round(m["expected_loss_at_low_twd"], 2), "per campaign", "margin net of costs", "the low end when negative, else 0"),
                   ("what we learn", m["what_we_learn"], "", "", "")]
    out["Money"] = pd.DataFrame(money_rows, columns=["line", "value", "horizon", "measure", "basis"])
    out["Stop rule"] = pd.DataFrame(list(camp.stop_rule.items()), columns=["item", "value"])
    from formosa.engine.campaign import decision_row

    out["Decision record"] = pd.DataFrame(list(decision_row(camp, cfg).items()), columns=["field", "value"])
    out["Send list"] = camp.send_list if camp.send_list is not None else pd.DataFrame()
    return out


def markdown(camp, cfg: dict) -> str:
    lines = ["# Campaign pack: %s" % camp.campaign_id, ""]
    if cfg.get("demo_notice"):
        lines.extend([cfg["demo_notice"], ""])
    lines.append("Every number here is read from the pack's own sheets (the engine wrote them from the pipeline's tables). Reserved means a card hold, not spend.")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append("| item | value |")
    lines.append("|---|---|")
    for k, v in summary_rows(camp, cfg):
        lines.append("| %s | %s |" % (k, str(v).replace("|", "/").replace("\n", " ")))
    lines.append("")
    lines.append("## Messages")
    lines.append("")
    for v in camp.copy.variants:
        lines.append("### Variant %d (%s, %s%s)" % (v.variant, v.source, v.result.verdict, ", recommended" if v.recommended else ""))
        lines.append("")
        for f, t, src in v.fields:
            if src == "assembled":
                lines.append("Assembled %s:" % f)
                lines.append("")
                for para in t.split("\n\n"):
                    lines.append("> " + para)
                    lines.append(">")
                lines.append("")
            else:
                lines.append("- %s (%s): %s" % (f, src, t))
        if v.result.findings:
            lines.append("")
            lines.append("Findings: " + "; ".join("%s on %s (%s): %s" % (x.rule_id, x.field, x.matched, x.fix) for x in v.result.findings))
        lines.append("")
    lines.append("## QA checklist")
    lines.append("")
    lines.append("| no | item | status | detail |")
    lines.append("|---|---|---|---|")
    for r in camp.qa:
        lines.append("| %d | %s | %s | %s |" % (r["item_no"], r["item"], r["status"], str(r["detail"]).replace("|", "/")))
    lines.append("")
    lines.append("## Decision record")
    lines.append("")
    from formosa.engine.campaign import decision_row

    for k, v in decision_row(camp, cfg).items():
        lines.append("- %s: %s" % (k, v if str(v) != "" else "(blank until signed)" if k in ("approver", "approved_on") else ""))
    lines.append("")
    if camp.copy.needs_live_run:
        lines.append("Needs a live run: no valid saved AI draft matches this brief, so the messages above are template copy. Run `python run.py brief <brief> --live` with a key to draft wording through the model; the checker reruns on the result.")
        lines.append("")
    return "\n".join(lines)


def write_pack(camp, cfg: dict, folder, name: str | None = None) -> tuple:
    folder = Path(folder)
    name = name or camp.campaign_id
    xlsx = write_xlsx(sheets(camp, cfg), folder / (name + ".xlsx"))
    md = write_text(markdown(camp, cfg), folder / (name + ".md"))
    return xlsx, md


def refusal_markdown(values: dict, refusal) -> str:
    lines = ["# Brief refused: %s" % values.get("brief_id", "(no brief_id)"), "", "Rule: %s" % refusal.rule_id, "", refusal.message, "", "Suggested fix: %s" % refusal.fix]
    if refusal.evidence:
        lines += ["", "Evidence: %s" % refusal.evidence]
    if refusal.field:
        lines += ["", "Field: %s" % refusal.field]
    return "\n".join(lines) + "\n"


def questions_markdown(values: dict, questions: list) -> str:
    lines = ["# Brief needs answers: %s" % values.get("brief_id", "(no brief_id)"), "", "Fill these in on the Brief sheet and run again:", ""]
    lines += ["%d. %s" % (i, q) for i, q in enumerate(questions, start=1)]
    return "\n".join(lines) + "\n"


def read_pack(path) -> tuple:
    """(brief values from the Brief sheet, rows of the Messages sheet) of a pack, for a recheck."""
    from openpyxl import load_workbook

    from formosa.core.errors import InputError

    path = Path(path)
    if not path.is_file():
        raise InputError("Cannot find the pack %s." % path.name)
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except PermissionError as exc:
        raise InputError("Cannot open %s. Close it (it may be open in Excel) and run again." % path.name) from exc
    except Exception as exc:  # noqa: BLE001
        raise InputError("Cannot read %s as an Excel workbook (%s)." % (path.name, type(exc).__name__)) from exc
    try:
        for sheet in ("Brief", "Messages"):
            if sheet not in wb.sheetnames:
                raise InputError("%s has no '%s' sheet, so it is not a campaign pack written by this engine." % (path.name, sheet))
        values = {}
        for row in wb["Brief"].iter_rows(min_row=2, max_col=2, values_only=True):
            if row[0] is not None:
                values[str(row[0]).strip()] = "" if row[1] is None else str(row[1]).strip()
        if values.get("pack_version") != "pack_v1":
            raise InputError("%s is not a pack this engine can recheck (pack_version %r)." % (path.name, values.get("pack_version")))
        rows = []
        header = None
        for row in wb["Messages"].iter_rows(values_only=True):
            if header is None:
                header = [str(c) for c in row]
                continue
            rec = dict(zip(header, row))
            rows.append({k: ("" if v is None else v) for k, v in rec.items()})
    finally:
        wb.close()
    return values, rows
