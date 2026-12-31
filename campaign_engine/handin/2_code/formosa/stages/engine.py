"""Stage engine (Part 5): the campaign engine run on the example briefs, the must-refuse briefs and the past copy.

Reads:  ctx.tables clean.customers, clean.campaigns, clean.copy, clean.contacts, notes.read, analysis.segments,
        analysis.cutoff_tests, analysis.lead_times, analysis.campaign_lift, analysis.campaign_money,
        analysis.targeting_waste, analysis.acquisition_channels, sizing.register, sizing.goal1, sizing.goal2,
        sizing.goal3, sizing.break_evens, sizing.unit_economics, sizing.overlap; the briefs under 2_code/briefs/
        (examples/, must_refuse/), the saved drafts under <ai dir>/campaign_drafts/outputs/ and the planted
        cases under 2_code/tests/fixtures/campaign_drafts/ (absent means none).
Writes: ctx.tables engine.offers, engine.audiences, engine.campaigns, engine.audit, engine.ledger, engine.messages,
        engine.cells (one row per campaign x cell x arm with counts at scale and in the sample; Part 6 writes it as
        06_pilot_cells.csv) and engine.members (05_audience_members with groups and arms).
Files (prefix 05_): offers, channels, audiences, audience_members, call_list_month1, campaigns, messages,
        check_findings, draft_verdicts, qa_checklist, audit_campaigns, audit_findings, conflicts, ledger, refusals,
        needs_live_run, decision_records, pack_<brief>.xlsx and .md, engine_summary.md, checks, and the charts
        chart_audit_footer_by_channel, chart_audiences, chart_ledger.
Headline numbers: engine.offers, engine.audience_<id>_sample, engine.audit_footer_missing, engine.audit_banned_headlines,
        engine.audit_offer_not_allowed, engine.campaigns_built, engine.briefs_refused, engine.ledger_reserved_twd,
        engine.drafts_passed, checks.part5_fail.
"""
import json
import math
from pathlib import Path

import pandas as pd

from formosa.cleaning import rules
from formosa.cleaning.crosschecks import CHECK_COLUMNS, FAIL, INFO, PASS
from formosa.engine import audiences as aud_mod
from formosa.engine import audit, brief, campaign, checker, drafts, ledger, offers, pack, summary, templates
from formosa.report.charts import bar_chart, stacked_bar_chart

READS = ("clean.customers", "clean.campaigns", "clean.copy", "clean.contacts", "notes.read", "analysis.segments", "analysis.cutoff_tests", "analysis.lead_times",
         "analysis.campaign_lift", "analysis.campaign_money", "analysis.targeting_waste", "analysis.acquisition_channels", "sizing.register", "sizing.goal1",
         "sizing.goal2", "sizing.goal3", "sizing.break_evens", "sizing.unit_economics", "sizing.overlap")
WRITES = ("engine.offers", "engine.audiences", "engine.campaigns", "engine.audit", "engine.ledger", "engine.messages", "engine.cells", "engine.members")
STAGE = "engine"
BRIEFS_DIR = "briefs"
EXAMPLES_DIR = "examples"
REFUSE_DIR = "must_refuse"
PLANTED_DIR = Path("tests") / "fixtures" / "campaign_drafts"
CHANNEL_COLUMNS = ["channel", "channel_type", "send_cost_per_contact_twd", "consent_share", "creative_twd", "creative_campaign_id", "creative_campaign_month", "creative_campaigns_n",
                   "footer_rule", "model_slots", "code_lines", "basis"]
REFUSAL_COLUMNS = ["brief_id", "expected_rule", "rule_id", "refused", "as_expected", "message", "fix", "evidence", "field"]
DRAFT_COLUMNS = ["file", "brief_id", "request_sha256", "request_matches", "prompt_version", "model", "drafted_on", "status", "problems", "variants_total", "variants_passed",
                 "verdict", "findings"]
NEEDS_LIVE_COLUMNS = ["brief_id", "reason", "copy_source"]
MESSAGE_COLUMNS = ["campaign_id", "channel", "variant", "field", "text", "source", "verdict", "recommended"]
FINDING_COLUMNS = ["source", "campaign_id", "file", "variant", "rule_id", "severity", "field", "matched", "fix"]
SOURCE_FOOT = "Source: 05_*.csv in this folder; customers active on 1 Jul 2026, sample x 130"


def briefs_dir(ctx) -> Path:
    return ctx.paths.code_dir / BRIEFS_DIR


def drafts_dir(ctx) -> Path:
    return ctx.paths.ai_outputs_dir() / drafts.DRAFTS_DIR / drafts.OUTPUTS


def engine_inputs(ctx) -> dict:
    """The shared objects every engine command needs: catalogue, limits, schema, creative costs."""
    cfg = ctx.config
    cat = offers.catalogue(cfg, ctx.tables["clean.campaigns"])
    offers.add_stop_evidence(cat, ctx.tables["analysis.campaign_lift"], ctx.tables["analysis.campaign_money"])
    schema = templates.load_schema(cfg["llm"]["campaign_prompt_version"])
    return {"cat": cat, "schema": schema, "limits": templates.slot_limits(schema), "creative": offers.creative_cost_by_channel(ctx.tables["clean.campaigns"])}


def run(ctx) -> dict:
    cfg = ctx.config
    inputs = engine_inputs(ctx)
    cat, schema, limits, creative = inputs["cat"], inputs["schema"], inputs["limits"], inputs["creative"]
    first_send = campaign._dates({"brief_date": cfg["facts"]["today"]["value"].isoformat(), "run_days": str(int(cfg["facts"]["pilot_days"]["value"]))}, cfg)[0]
    audiences = aud_mod.build(cfg, ctx.tables, cat, first_send)
    led = ledger.Ledger(cfg)
    folder = briefs_dir(ctx)
    camps, refusals, needs_live, suppressed = [], [], [], set()

    # the example briefs in brief order (B1, B1M, B2, ...); each campaign suppresses its selected customers from the next
    paths = sorted((folder / EXAMPLES_DIR).glob("*.xlsx"), key=lambda p: campaign.brief_order(p.stem)) if (folder / EXAMPLES_DIR).is_dir() else []
    for path in paths:
        values = brief.read_form(path)
        off = brief.switched_off(values, cfg)
        if off is not None:
            refusals.append({"brief_id": values.get("brief_id", path.stem), "expected_rule": brief.SWITCHED_OFF, "rule_id": off.rule_id, "refused": True, "as_expected": True,
                             "message": off.message, "fix": off.fix, "evidence": "settings.toml [pilot] message_stratum", "field": off.field})
            continue
        result = brief.validate(values, cfg, cat, limits)
        if not result.ok:
            refusals.append(_refusal_row(values.get("brief_id", path.stem), "", result))
            continue
        camp = campaign.build(result, audiences, cat, ctx.tables, cfg, limits, schema, drafts_dir(ctx), led, creative, suppressed)
        camps.append(camp)
        if camp.send_list is not None and len(camp.send_list):
            suppressed |= set(camp.send_list["sub_id"])
        if camp.copy.needs_live_run:
            needs_live.append({"brief_id": camp.campaign_id, "reason": "no valid saved draft whose request hash matches today's request", "copy_source": camp.copy.copy_source})
    for path in sorted((folder / REFUSE_DIR).glob("*.xlsx")) if (folder / REFUSE_DIR).is_dir() else []:
        values = brief.read_form(path)
        expected = brief.MUST_REFUSE.get(values.get("brief_id", ""), (None, ""))[1]
        result = brief.validate(values, cfg, cat, limits)
        refusals.append(_refusal_row(values.get("brief_id", path.stem), expected, result))

    # tables
    offers_table = offers.offers_table(cat)
    channels_table = _channels_table(cat, creative, ctx.tables, cfg)
    aud_table = aud_mod.audiences_table(audiences, cfg)
    members = aud_mod.members_table(audiences)
    members = _with_groups(members, camps)
    conflicts = aud_mod.conflicts_table(audiences, cfg)
    camp_rows = pd.DataFrame([campaign.campaign_row(c, cfg) for c in camps], columns=campaign.CAMPAIGN_COLUMNS)
    cells = pd.DataFrame([r for c in camps for r in campaign.cell_rows(c)], columns=campaign.CELL_COLUMNS)
    messages = pd.DataFrame([r for c in camps for r in campaign.messages_rows(c)], columns=MESSAGE_COLUMNS)
    findings = [r for c in camps for r in campaign.findings_rows(c)]
    qa = pd.DataFrame([r for c in camps for r in campaign.qa_rows(c)], columns=campaign.QA_COLUMNS)
    decisions = pd.DataFrame([campaign.decision_row(c, cfg) for c in camps], columns=campaign.DECISION_COLUMNS)
    draft_rows, draft_findings = _draft_verdicts(ctx, camps, cat, cfg, limits, schema)
    findings.extend(draft_findings)
    planted_rows, planted_findings, planted_ok = _planted(ctx, cat, cfg, limits)
    findings.extend(planted_findings)
    findings_table = pd.DataFrame(findings, columns=FINDING_COLUMNS)
    refusals_table = pd.DataFrame(refusals, columns=REFUSAL_COLUMNS)
    needs_table = pd.DataFrame(needs_live, columns=NEEDS_LIVE_COLUMNS)
    ledger_table = led.table()
    audit_table = audit.audit_campaigns(ctx, cat, limits)
    audit_findings = audit.audit_findings(audit_table, ctx.tables, cfg)
    call_list = _call_list(camps, audiences, cfg)
    checks = run_checks(ctx, cat, audiences, aud_table, camps, camp_rows, refusals_table, planted_rows, planted_ok, led, members, qa)
    text = summary.markdown(camp_rows, aud_table, audit_findings, refusals_table, ledger_table, pd.DataFrame(draft_rows, columns=DRAFT_COLUMNS), offers_table, cfg)

    ctx.tables["engine.offers"] = offers_table
    ctx.tables["engine.audiences"] = aud_table
    ctx.tables["engine.campaigns"] = camp_rows
    ctx.tables["engine.audit"] = audit_table
    ctx.tables["engine.ledger"] = ledger_table
    ctx.tables["engine.messages"] = messages
    ctx.tables["engine.cells"] = cells
    ctx.tables["engine.members"] = members
    ctx.write_table("offers", offers_table, sort_by="offer_id")
    ctx.write_table("channels", channels_table, sort_by="channel")
    ctx.write_table("audiences", aud_table, sort_by="audience_id")
    ctx.write_table("audience_members", members, sort_by=["audience_id", "priority_rank"])
    ctx.write_table("call_list_month1", call_list, sort_by="call_order")
    ctx.write_table("campaigns", camp_rows, sort_by="campaign_id")
    ctx.write_table("messages", messages, sort_by=["campaign_id", "variant", "field"])
    ctx.write_table("check_findings", findings_table, sort_by=["source", "campaign_id", "file", "variant", "rule_id", "field"])
    ctx.write_table("draft_verdicts", pd.DataFrame(draft_rows, columns=DRAFT_COLUMNS), sort_by="file")
    ctx.write_table("qa_checklist", qa, sort_by=["campaign_id", "item_no"])
    ctx.write_table("audit_campaigns", audit_table, sort_by="campaign_id")
    ctx.write_table("audit_findings", audit_findings, sort_by="rank")
    ctx.write_table("conflicts", conflicts, sort_by="rule_no")
    ctx.write_table("ledger", ledger_table, sort_by=["campaign_id", "line"])
    ctx.write_table("refusals", refusals_table, sort_by="brief_id")
    ctx.write_table("needs_live_run", needs_table, sort_by="brief_id")
    ctx.write_table("decision_records", decisions, sort_by="record_id")
    ctx.write_table("checks", checks, sort_by=["table", "check"])
    for c in camps:
        short = c.campaign_id.split("_")[0]
        ctx.write_xlsx("pack_" + short, pack.sheets(c, cfg))
        ctx.write_markdown("pack_" + short, pack.markdown(c, cfg))
    ctx.write_markdown("engine_summary", text)
    write_charts(ctx, audit_table, aud_table, ledger_table, cfg)
    add_headline_numbers(ctx, cat, audiences, audit_table, camps, refusals_table, led, draft_rows, checks)
    for _, row in checks[checks["status"] == FAIL].iterrows():
        ctx.logger.warning("Warning: check failed: %s (%s): %d rows, for example %s", row["check"], row["table"], row["rows_flagged"], row["example_keys"])
    ctx.logger.info("Engine: %d offers, audiences %s, %d campaigns built (%d pass), %d briefs refused, NT$%s reserved; audit: %d footers missing, %d banned headlines; %d checks (%d fail)"
                    % (len(cat), ", ".join("%s %d" % (a, audiences[a].customers_sample) for a in sorted(audiences)), len(camps), sum(c.verdict == checker.PASS for c in camps),
                       int((refusals_table["refused"] == True).sum()) if len(refusals_table) else 0, "{:,}".format(int(round(led.reserved_total()))),  # noqa: E712
                       int((audit_table["footer_state"] == "missing").sum()), int((audit_table["banned_or_paraphrase"] != "").sum()), len(checks), int((checks["status"] == FAIL).sum())))
    return {"rows_in": len(ctx.tables["clean.customers"]) + len(ctx.tables["clean.copy"]), "rows_out": len(camp_rows) + len(aud_table) + len(audit_table)}


# ---------------------------------------------------------------- helpers

def _refusal_row(brief_id: str, expected: str, result) -> dict:
    if result.refusal is not None:
        r = result.refusal
        return {"brief_id": brief_id, "expected_rule": expected, "rule_id": r.rule_id, "refused": True, "as_expected": (r.rule_id == expected) if expected else True,
                "message": r.message, "fix": r.fix, "evidence": r.evidence, "field": r.field}
    return {"brief_id": brief_id, "expected_rule": expected, "rule_id": "questions" if result.questions else "", "refused": False, "as_expected": False,
            "message": " | ".join(result.questions), "fix": "answer the questions on the Brief sheet", "evidence": "", "field": ""}


def _channels_table(cat: dict, creative: dict, tables: dict, cfg: dict) -> pd.DataFrame:
    unit = tables["sizing.unit_economics"]
    rows = []
    for channel in rules.CHANNELS:
        shape = templates.CHANNEL_SHAPES[channel]
        item = "Outbound Call (cost if every answered call converses)" if channel == rules.CALL_CHANNEL else channel
        u = unit[(unit["kind"] == "channel") & (unit["item"] == item)]
        cr = creative.get(channel, (float("nan"), "", "", 0))
        rows.append({"channel": channel, "channel_type": "owned" if channel in rules.OWNED_CHANNELS else "paid",
                     "send_cost_per_contact_twd": float(u.iloc[0]["send_cost_per_contact_twd"]) if len(u) else float("nan"),
                     "consent_share": float(u.iloc[0]["consent_share"]) if len(u) else float("nan"), "creative_twd": cr[0], "creative_campaign_id": cr[1],
                     "creative_campaign_month": cr[2], "creative_campaigns_n": cr[3],
                     "footer_rule": "short terms line by default (SMS and LINE only)" if shape["footer"] == "short" else "full footer as the closing paragraph" + (
                         " of the description" if channel == "Google Search" else " (read out by the agent)" if channel == rules.CALL_CHANNEL else ""),
                     "model_slots": "; ".join(shape["model_slots"]), "code_lines": "offer_line; footer",
                     "basis": "send cost and consent from 04_unit_economics.csv; creative = the campaign at the median creative_twd on the channel (named)"})
    return pd.DataFrame(rows, columns=CHANNEL_COLUMNS)


def _with_groups(members: pd.DataFrame, camps: list) -> pd.DataFrame:
    members = members.copy()
    members["group_or_arm"] = ""
    members["campaign_id"] = ""
    members["channel"] = ""
    members["first_send_date"] = ""
    for c in camps:
        if c.send_list is None or not len(c.send_list):
            continue
        send = c.send_list.set_index("sub_id")
        idx = members["sub_id"].isin(send.index) & (members["audience_id"] == c.audience.audience_id)
        members.loc[idx, "group_or_arm"] = members.loc[idx, "sub_id"].map(send["arm"]).values
        members.loc[idx, "campaign_id"] = c.campaign_id
        members.loc[idx, "channel"] = c.channel
        members.loc[idx, "first_send_date"] = c.first_send
    members["offer_id"] = members["audience_id"].map({"A1": "data_boost", "A1M": "data_boost", "A2": "plan_upgrade", "A3": "comeback_offer"})
    cols = ["sub_id", "audience_id", "priority_rank", "group_or_arm", "campaign_id", "offer_id", "channel", "reason_group", "care_only", "care_only_reason", "offer_eligible",
            "plan_type", "monthly_arpu_twd", "newest_note_date", "leave_signal", "churn_date", "more_data", "first_send_date"]
    return members[cols]


def _call_list(camps: list, audiences: dict, cfg: dict) -> pd.DataFrame:
    """The A1 customers the first month's call capacity reaches in the sample, in priority order."""
    ratio = int(cfg["facts"]["sample_ratio"]["value"])
    capacity = int(cfg["facts"]["call_cap_per_month"]["value"]) // ratio
    cols = ["call_order", "sub_id", "priority_rank", "arm", "reason_group", "script_variant", "offer_id", "newest_note_date", "leave_signal", "plan_type", "first_send_date", "note"]
    camp = next((c for c in camps if c.channel == rules.CALL_CHANNEL and c.audience is not None and c.audience.audience_id == "A1"), None)
    if camp is None or camp.send_list is None:
        return pd.DataFrame(columns=cols)
    members = audiences["A1"].members.set_index("sub_id")
    contacted = camp.send_list[camp.send_list["group"] == "contacted"].sort_values("priority_rank", kind="mergesort").head(capacity)
    rows = []
    rec = next((v for v in camp.copy.variants if v.recommended), None)
    note = ("capacity in the sample = floor(%d / %d) = %d calls a month after the held-back assignment; care call-backs share the same %d; the list refreshes daily from the notes"
            % (int(cfg["facts"]["call_cap_per_month"]["value"]), ratio, capacity, int(cfg["facts"]["call_cap_per_month"]["value"])))
    for i, (_, r) in enumerate(contacted.iterrows(), start=1):
        m = members.loc[r["sub_id"]]
        script = "care only (bill complaint)" if m["reason_group"] == "bill problem" else "care script, %s variant" % m["reason_group"]
        rows.append({"call_order": i, "sub_id": r["sub_id"], "priority_rank": r["priority_rank"], "arm": r["arm"], "reason_group": m["reason_group"],
                     "script_variant": script + (" (variant %d)" % rec.variant if rec is not None else ""), "offer_id": r["offer_id"], "newest_note_date": m["newest_note_date"],
                     "leave_signal": m["leave_signal"], "plan_type": m["plan_type"], "first_send_date": r["first_send_date"], "note": note if i == 1 else ""})
    return pd.DataFrame(rows, columns=cols)


def _draft_verdicts(ctx, camps: list, cat: dict, cfg: dict, limits: dict, schema: dict) -> tuple:
    folder = drafts_dir(ctx)
    version = cfg["llm"]["campaign_prompt_version"]
    rows, findings = [], []
    requests = {c.campaign_id: (c.sizing["request"]["request_sha256"], c.channel, c.offer, c.objective) for c in camps}
    if not folder.is_dir():
        return rows, findings
    for path in sorted(folder.glob("*.json")):
        if path.name == "manifest.json":
            continue
        brief_id = path.stem.rsplit("_r", 1)[0]
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
            problems = []
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            obj, problems = None, ["not valid JSON (%s)" % exc]
        sha, channel, offer, objective = requests.get(brief_id, ("", "", None, ""))
        row = {"file": path.name, "brief_id": brief_id, "request_sha256": obj.get("request_sha256", "") if isinstance(obj, dict) else "", "request_matches": False,
               "prompt_version": obj.get("prompt_version", "") if isinstance(obj, dict) else "", "model": obj.get("model", "") if isinstance(obj, dict) else "",
               "drafted_on": obj.get("drafted_on", "") if isinstance(obj, dict) else "", "status": "unreadable", "problems": "; ".join(problems), "variants_total": 0,
               "variants_passed": 0, "verdict": "blocked", "findings": 0}
        if obj is not None and channel:
            problems = drafts.validate_draft(obj, schema, channel, version)
            row["request_matches"] = obj.get("request_sha256") == sha
            if problems:
                row.update({"status": "schema_failed", "problems": "; ".join(problems)})
            else:
                row["status"] = "valid" if row["request_matches"] else "request_hash_mismatch"
                total = passed = n_findings = 0
                for i, slots in enumerate(obj["draft"]["variants"], start=1):
                    fields = templates.assemble(channel, slots, offer, cfg, source="ai_draft:" + path.name)
                    res = checker.check_message(channel, fields, offer, cfg, limits)
                    total += 1
                    passed += not res.blocked
                    n_findings += len(res.findings)
                    findings.extend(checker.findings_frame_rows(res, source="saved_draft", campaign_id=brief_id, file=path.name, variant=i))
                row.update({"variants_total": total, "variants_passed": passed, "findings": n_findings, "verdict": "pass" if passed == total else "blocked"})
        elif obj is not None:
            row.update({"status": "no_matching_brief", "problems": "no example brief named %s" % brief_id})
        rows.append(row)
    return rows, findings


def _planted(ctx, cat: dict, cfg: dict, limits: dict) -> tuple:
    """The planted test drafts: each must be blocked with its expected rule. Rows: (file, expected rule, caught)."""
    folder = ctx.paths.code_dir / PLANTED_DIR
    rows, findings, all_ok = [], [], True
    if not folder.is_dir():
        return rows, findings, all_ok
    for path in sorted(folder.glob("*.json")):
        obj = json.loads(path.read_text(encoding="utf-8"))
        channel, offer = obj["channel"], cat.get(obj["offer_id"])
        caught = False
        for i, slots in enumerate(obj["draft"]["variants"], start=1):
            fields = templates.assemble(channel, slots, offer, cfg, source="planted:" + path.name)
            res = checker.check_message(channel, fields, offer, cfg, limits)
            findings.extend(checker.findings_frame_rows(res, source="planted", campaign_id="", file=path.name, variant=i))
            caught = caught or any(f.rule_id == obj["expected_rule"] for f in res.findings)
        rows.append((path.name, obj["expected_rule"], caught))
        all_ok = all_ok and caught
    return rows, findings, all_ok


# ---------------------------------------------------------------- checks

def _row(check, table, rule, source, rows_checked, flagged, status=None, examples=()):
    flagged = int(flagged)
    if status is None:
        status = PASS if flagged == 0 else FAIL
    return {"check": check, "table": table, "rule": rule, "source": source, "rows_checked": int(rows_checked), "rows_flagged": flagged, "status": status,
            "example_keys": "; ".join(str(e) for e in list(examples)[:3])}


def run_checks(ctx, cat, audiences, aud_table, camps, camp_rows, refusals, planted_rows, planted_ok, led, members, qa) -> pd.DataFrame:
    cfg = ctx.config
    rows = []
    fixed = sum(cat[k].cost_per_taker_twd for k in offers.FIXED_COST_OFFERS)
    expected = sum(float(cfg["offers"][k]["cost_twd"]) for k in offers.FIXED_COST_OFFERS)
    rows.append(_row("nine approved offers with the fact-sheet costs", "05_offers", "9 offers; the six fixed costs sum to NT$%s" % "{:,}".format(int(expected)),
                     rules.fact_sheet("Cost is what Formosa pays for each customer who takes the offer."), len(cat), int(len(cat) != 9 or abs(fixed - expected) > 1e-9)))
    rerun = aud_mod.build(cfg, ctx.tables, cat, audiences["A1"].first_send)
    bad = [a for a in audiences if rerun[a].customers_sample != audiences[a].customers_sample or list(rerun[a].members["sub_id"]) != list(audiences[a].members["sub_id"])]
    rows.append(_row("every audience count equals its rule rerun", "05_audiences", "building the audiences a second time gives the same customers in the same order",
                     rules.CHECK_WE_RAN, len(audiences), len(bad), examples=bad))
    seen, dup = {}, set()
    for c in camps:
        if c.send_list is None or not len(c.send_list) or not c.send_list["offer_id"].astype(bool).any():
            continue
        for s in c.send_list["sub_id"]:
            if s in seen and seen[s] != c.campaign_id:
                dup.add(s)
            seen[s] = c.campaign_id
    rows.append(_row("no customer in two live offer campaigns", "05_audience_members", "no sub_id appears in the send list of two campaigns that carry an offer",
                     rules.case_document("Give each customer one offer at a time"), len(seen), len(dup), examples=sorted(dup)))
    customers = ctx.tables["clean.customers"].set_index("sub_id")
    bad_rows = []
    for c in camps:
        if c.send_list is None or not len(c.send_list):
            continue
        plans = customers.loc[c.send_list["sub_id"], "plan_type"]
        fb = plans.isin(["family", "business"])
        pre = (plans == "prepaid") & (c.objective == "retention")
        bad_rows.extend("%s:%s" % (c.campaign_id, s) for s in c.send_list.loc[(fb | pre).values, "sub_id"])
    rows.append(_row("no family, business or prepaid-retention customer on a send list", "05_audience_members", "every send list is free of family and business customers, and of prepaid customers in a retention campaign",
                     rules.fact_sheet("do not market to them in the pilot"), sum(len(c.send_list) for c in camps if c.send_list is not None), len(bad_rows), examples=bad_rows))
    tol = float(cfg["assumptions"]["holdout_share_tolerance"])
    big, off, small = 0, [], []
    for c in camps:
        n = c.sizing["selected_sample"]
        if not n:
            continue
        share = c.sizing["held_back_sample"] / n
        planned = float(c.sizing["holdout_share"])
        if n >= 1000:
            big += 1
            if abs(share - planned) > max(tol, 3 * math.sqrt(planned * (1 - planned) / n)):
                off.append("%s %.3f" % (c.campaign_id, share))
        else:
            small.append("%s %.3f of %d (planned %.3f)" % (c.campaign_id, share, n, planned))
    rows.append(_row("held-back share within sampling tolerance (campaigns of 1,000 or more selected sample customers)", "05_campaigns",
                     "the held-back share of each large campaign's selected sample is within tolerance of its [pilot.arms] weights; smaller campaigns are reported below",
                     rules.TEAM_ASSUMPTION, big, len(off), examples=off))
    rows.append(_row("held-back share of the smaller campaigns (reported, not failed)", "05_campaigns", "selected sample under 1,000: the share drawn by stable_bucket", rules.CHECK_WE_RAN,
                     len(small), 0, INFO, examples=small))
    failing = [c.campaign_id for c in camps if c.verdict != checker.PASS]
    rows.append(_row("every example campaign passes the checker", "05_campaigns", "the recommended variant of each example campaign passes with zero findings and every QA item passes or is manual",
                     rules.brand_guide("cannot go live"), len(camps), len(failing), examples=failing))
    exp = refusals[refusals["expected_rule"] != ""] if len(refusals) else refusals
    bad_ref = list(exp.loc[~exp["as_expected"].astype(bool), "brief_id"]) if len(exp) else []
    rows.append(_row("every must-refuse brief refused with its expected rule", "05_refusals", "R1 to R9 each produce a refusal naming the expected rule", rules.CHECK_WE_RAN, len(exp), len(bad_ref), examples=bad_ref))
    missed = [name for name, rule, caught in planted_rows if not caught]
    rows.append(_row("every planted case blocked with its expected rule", "05_check_findings", "each planted draft (a banned claim, a wrong price, an invented phone number, footer text in a slot, an em dash, a discount) is blocked by the rule planted",
                     rules.brand_guide("covers every AI draft before review"), len(planted_rows), len(missed), examples=missed))
    over = int(led.reserved_total() > led.budget + 1e-6) + int(led.calls_per_month() > led.call_cap + 1e-6)
    rows.append(_row("ledger inside NT$2.5M and 2,000 calls a month", "05_ledger", "pilot-funded campaigns reserve NT$%s of NT$%s; %s calls a month of %s; regular-budget campaigns (NT$%s) are outside" % (
        "{:,}".format(int(round(led.reserved_total()))), "{:,}".format(int(led.budget)), "{:,}".format(int(round(led.calls_per_month()))), "{:,}".format(int(led.call_cap)),
        "{:,}".format(int(round(led.regular_total())))),
        rules.fact_sheet("NT$2.5 million for a 90-day pilot, all in"), 2, over))
    call_camps = [c for c in camps if c.channel == rules.CALL_CHANNEL and c.audience is not None]
    bad_cap = [c.campaign_id for c in call_camps if abs(float(c.sizing["capacity"]) - float(cfg["facts"]["call_cap_per_month"]["value"]) * c.sizing["send_window_days"] / 30) > 1e-6
               or c.sizing["calls_per_month"] > float(cfg["facts"]["call_cap_per_month"]["value"]) + 1e-6]
    rows.append(_row("call capacity pro rata to the send window", "05_campaigns", "a call campaign's capacity = the call cap a month x send window days / 30 and its calls a month never exceed the cap",
                     rules.fact_sheet("about 2,000 outbound calls a month, including care call-backs"), len(call_camps), len(bad_cap), examples=bad_cap))
    strata = [c for c in camps if c.audience is not None and c.audience.audience_id in ("A1", "A1M") and c.send_list is not None]
    both = set()
    for i, a in enumerate(strata):
        for b in strata[i + 1:]:
            both |= set(a.send_list["sub_id"]) & set(b.send_list["sub_id"])
    rows.append(_row("no customer in two contact strata", "05_audience_members", "the call stratum (A1) and the message stratum (A1M) share no customer",
                     rules.case_document("Give each customer one offer at a time"), len(strata), len(both), examples=sorted(both)))
    leaks = []
    for c in camps:
        text = drafts.canonical_json(c.sizing["request"])
        hits = drafts.customer_data_in(text)
        if hits or "free_text_note" in text or "marketer" in c.sizing["request"]["brief"]:
            leaks.append("%s: %s" % (c.campaign_id, ", ".join(hits[:3]) or "a customer field"))
    rows.append(_row("no customer field in any drafting request", "campaign_drafts/requests", "no sub_id, ticket id, note text or marketer name in the request given to the model",
                     rules.TEAM_ASSUMPTION, len(camps), len(leaks), examples=leaks))
    unknown = int(aud_table["notes_unknown"].sum())
    rows.append(_row("window notes without a saved label (review queue)", "05_audiences", "notes of audience customers in the window with no saved AI label; they flag nobody and wait in the review queue",
                     rules.case_document("Notes it has not read may wait in a review queue"), len(aud_table), unknown, INFO, examples=["%d notes" % unknown]))
    return pd.DataFrame(rows, columns=CHECK_COLUMNS)


# ---------------------------------------------------------------- charts and headline numbers

def write_charts(ctx, audit_table: pd.DataFrame, aud_table: pd.DataFrame, ledger_table: pd.DataFrame, cfg: dict) -> None:
    by = audit.footer_by_channel(audit_table)
    missing, n = int(by["missing"].sum()), int(by["campaigns"].sum())
    worst = by.sort_values("missing", ascending=False).iloc[0]
    fig = stacked_bar_chart(list(by["channel"]), {"footer missing": list(by["missing"]), "full footer": list(by["full"])},
                            title="The legal footer is missing from %d of %d past campaigns, on every channel (%s worst: %d of %d)" % (missing, n, worst["channel"], int(worst["missing"]), int(worst["campaigns"])),
                            unit="campaigns", footnote="Source: 05_audit_campaigns.csv (campaign_copy.csv, Jul 2024 to Jun 2026, n = %d); state from the same checker that gates new copy" % n,
                            accent_names=("footer missing",), figsize=(11, 5.5))
    ctx.write_png("chart_audit_footer_by_channel", fig)
    labels = ["%s %s" % (r["audience_id"], str(r["goal"]).split(":")[0]) for _, r in aud_table.iterrows()]
    at_scale = [float(r["customers_at_scale"]) for _, r in aud_table.iterrows()]
    sms = [float(r["reach_SMS"]) for _, r in aud_table.iterrows()]
    calls = [float(r["reach_Outbound_Call"]) for _, r in aud_table.iterrows()]
    from formosa.report.charts import grouped_bar_chart

    fig = grouped_bar_chart(labels, {"customers at scale": at_scale, "reachable by SMS": sms, "reachable by call": calls},
                            title="Today's audiences at full scale: %s customers; reach is the fact-sheet consent share" % ", ".join(
                                "%s %s" % (a, "{:,}".format(int(v))) for a, v in zip(aud_table["audience_id"], at_scale)),
                            unit="customers (sample x 130; A1M: stock plus flow minus the call stratum)", footnote=SOURCE_FOOT + "; reach = customers x consent share (A3: a stated assumption)",
                            figsize=(11, 5.5))
    ctx.write_png("chart_audiences", fig)
    totals = ledger_table[ledger_table["line"] == "total"]
    pilot = totals[totals["funding"] == ledger.PILOT]
    regular = totals[totals["funding"] != ledger.PILOT]
    left = float(ledger_table[ledger_table["line"] == "total reserved"].iloc[0]["reserve_left_twd"])
    labels = list(pilot["campaign_id"]) + ["reserve left"] + ["%s (regular)" % c for c in regular["campaign_id"]]
    values = list(pilot["reserved_twd"].astype(float)) + [left] + list(regular["reserved_twd"].astype(float))
    reserved = float(ledger_table[ledger_table["line"] == "total reserved"].iloc[0]["reserved_twd"])
    title = "The %d pilot campaigns reserve NT$%s of the NT$%s pilot, leaving NT$%s for moves under the stop rule" % (
        len(pilot), "{:,}".format(int(round(reserved))), "{:,}".format(int(cfg["facts"]["pilot_budget_twd"]["value"])), "{:,}".format(int(round(left))))
    if len(regular):
        title += "; %d run from the regular budget" % len(regular)
    fig = bar_chart(labels, values, title=title, unit="NT$ reserved (a card hold, not spend)",
                    footnote="Source: 05_ledger.csv; sends, offers at the reservation rate, media, creative from a named campaign, fee 0; regular-budget campaigns are outside the pilot",
                    accent=[False] * len(pilot) + [True] + [False] * len(regular), figsize=(11, 5.5))
    ctx.write_png("chart_ledger", fig)


def add_headline_numbers(ctx, cat, audiences, audit_table, camps, refusals, led, draft_rows, checks) -> None:
    add = ctx.headline.add
    add("engine.offers", int(len(cat)), "offers", STAGE, "Approved offers in the catalogue")
    for aid in sorted(audiences):
        add("engine.audience_%s_sample" % aid, int(audiences[aid].customers_sample), "customers", STAGE, "Audience %s in the sample after exclusions" % aid)
    add("engine.audit_footer_missing", int((audit_table["footer_state"] == "missing").sum()), "campaigns", STAGE, "Past campaigns whose body lacks the legal footer")
    add("engine.audit_banned_headlines", int((audit_table["banned_or_paraphrase"] != "").sum()), "campaigns", STAGE, "Past campaigns with a banned claim or close paraphrase")
    add("engine.audit_offer_not_allowed", int((~audit_table["offer_allowed"]).sum()), "campaigns", STAGE, "Past campaigns whose offer the fact sheet does not allow for the audience")
    add("engine.campaigns_built", int(sum(c.verdict == checker.PASS for c in camps)), "campaigns", STAGE, "Example campaigns that pass the checker")
    add("engine.briefs_refused", int((refusals["refused"] == True).sum()) if len(refusals) else 0, "briefs", STAGE, "Briefs refused with a rule")  # noqa: E712
    add("engine.ledger_reserved_twd", float(round(led.reserved_total(), 2)), "NT$", STAGE, "Total reserved by the pilot-funded example campaigns", tolerance={"type": "abs", "value": 1.0})
    add("engine.ledger_regular_twd", float(round(led.regular_total(), 2)), "NT$", STAGE, "Total reserved by the regular-budget example campaigns (outside the pilot)", tolerance={"type": "abs", "value": 1.0})
    add("engine.drafts_passed", int(sum(r["variants_passed"] for r in draft_rows)), "variants", STAGE, "Saved AI draft variants that pass the checker")
    add("checks.part5_fail", int((checks["status"] == FAIL).sum()), "checks", STAGE, "Part 5 checks with status fail (expected 0)")
