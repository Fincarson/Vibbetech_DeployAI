"""The output index (00_index.csv) and the code map: one plain sentence per file the run writes.

DESCRIPTIONS: {file name: (what it is, basis)} for every file a stage can write, kept next to the stages' WRITES.
    basis is one of measured, estimated, credited, simulated, input check, or "" when the file mixes them.
CONDITIONAL: files written only in some runs (a new notes file, hand labels, the message stratum switch).
build_index(ctx) -> DataFrame with columns file, part, what, rows, written_by, basis, one row per file in the run
    folder (the index itself, headline_numbers.json, run_manifest.json and run_log.txt included), sorted by file.
code_map() -> one dict per stage of pipeline.STAGES: stage, part, module, what, files.
code_map_markdown() -> the code map as the Markdown table the README carries (a test keeps the two equal).
"""
import re

import pandas as pd

INDEX_FILE = "index"
INDEX_COLUMNS = ["file", "part", "what", "rows", "written_by", "basis"]
MEASURED, ESTIMATED, CREDITED, SIMULATED, INPUT_CHECK, MIXED = "measured", "estimated", "credited", "simulated", "input check", ""
PREFIX = re.compile(r"^(\d\d)_")

STAGE_MODULES = {
    "inventory": "formosa/stages/inventory.py",
    "clean": "formosa/stages/clean.py and formosa/cleaning/",
    "notes": "formosa/stages/notes.py and formosa/ai/",
    "analysis": "formosa/stages/analysis.py and formosa/analysis/",
    "sizing": "formosa/stages/sizing.py and formosa/sizing/",
    "engine": "formosa/stages/engine.py and formosa/engine/",
    "pilot": "formosa/stages/pilot.py and formosa/pilot/",
}
STAGE_WHAT = {
    "inventory": "reads the five raw files as text, checks their columns and counts rows and sample messages",
    "clean": "cleans every table with a logged rule per step, flags what cannot be trusted and ties out to the fact sheet",
    "notes": "matches the saved AI labels to every support note; a note without one is unknown and goes to the review queue",
    "analysis": "the base and segments, who leaves and the early-warning test at five cutoffs, what past campaigns caused, room to earn, acquisition",
    "sizing": "each goal in NT$ at full scale as a range, from a register of inputs with their sources",
    "engine": "audiences by written rules, the example campaigns from briefs, the copy checker, the audit of past campaigns, the ledger",
    "pilot": "ranges on what past campaigns earned, the pilot cells, budget, power, expected impact, stop rules and the test card",
}
RUN_FILE_MODULES = {
    "headline_numbers.json": "formosa/headline.py",
    "run_manifest.json": "formosa/manifest.py",
    "run_log.txt": "formosa/runlog.py",
}
AUDIT_LOG_MODULE = "formosa/pipeline.py (from formosa/core/auditlog.py)"
INDEX_MODULE = "formosa/index.py"

DESCRIPTIONS = {
    # part 0
    "00_inventory.csv": ("Each raw file as delivered: rows, columns, bytes and SHA-256.", INPUT_CHECK),
    "00_index.csv": ("This index: one row per file in the output folder, what it is and which module writes it.", MIXED),
    "headline_numbers.json": ("The numbers a rerun must reproduce, each with its tolerance, unit and stage.", MIXED),
    "run_manifest.json": ("What ran: versions, seed, input hashes, every output file with its hash and row count, stage timings.", MIXED),
    "run_log.txt": ("The run log at debug level, with every file written; paths relative to the hand-in folder.", MIXED),
    # Part 2
    "02_customers.csv": ("One row per customer with clean labels, parsed dates, the unlimited-data flag, contract status on 1 Jul 2026 and trust flags.", INPUT_CHECK),
    "02_support_notes.csv": ("One row per support note with a parsed date, the trimmed text, its SHA-256 and safety-scan flags.", INPUT_CHECK),
    "02_campaigns.csv": ("The 240 past campaigns with approved-offer keys, audience-label quality and spend and send-cost checks.", INPUT_CHECK),
    "02_campaign_copy.csv": ("The stored words of each past campaign with the footer facts and the matching sample message file.", INPUT_CHECK),
    "02_contacts.csv": ("One row per campaign contact with the campaign's type, offer, the tracking-window, duplicate-credit and exposure flags.", INPUT_CHECK),
    "02_new_notes_review.csv": ("Rows of a new notes file held back for a person, each with the reason (written only with --new-notes).", INPUT_CHECK),
    "02_checks.csv": ("Every rule that must hold on the clean tables and every fact we keep, with its status and example keys.", INPUT_CHECK),
    "02_tieouts.csv": ("Raw rows to clean rows to the fact sheet: bills by plan, monthly churn, scale and control totals.", INPUT_CHECK),
    "02_leaky_columns.csv": ("The columns that hold latest values and cannot be read as of a past date, with what to use instead.", INPUT_CHECK),
    "02_issues.csv": ("One row per data problem with its count, how it was handled, its source and the check that guards it.", INPUT_CHECK),
    "02_value_changes.csv": ("Every cell the cleaning changed, with its raw and clean value.", INPUT_CHECK),
    "02_date_formats.csv": ("How many dates came in each format, with the evidence that slash dates are day-first.", INPUT_CHECK),
    "02_data_dictionary.csv": ("Every column of every clean table: type, meaning, example, blanks and how it was derived.", INPUT_CHECK),
    "02_cleaning_log.csv": ("Every cleaning step in order with rows before and after and the rule's source.", INPUT_CHECK),
    "02_merge_log.csv": ("Every join of Part 2 with how it was done and the matched and unmatched counts.", INPUT_CHECK),
    "02_chart_rows_before_after.png": ("Chart: rows kept and duplicates removed per raw file.", INPUT_CHECK),
    "02_chart_problems.png": ("Chart: the data problems by rows affected, the subtle ones marked.", INPUT_CHECK),
    "02_cleaning_summary.md": ("One page: what was wrong in the data, what we did and what guards it.", INPUT_CHECK),
    # Part 3, notes
    "03_read_notes.csv": ("Every support note with its saved AI label (leave signal, reasons, evidence, confidence) or its status.", MIXED),
    "03_review_queue.csv": ("The notes a person should read, in priority order, with the reason and the note text.", MIXED),
    "03_label_status.csv": ("Label coverage: tickets per status and source.", MIXED),
    "03_label_agreement.csv": ("Agreement between the AI labels, a repeat labelling and the two hand-label sheets (pending until filled).", MIXED),
    "03_label_confusion.csv": ("The confusion table of AI against hand labels (written only when both exist).", MIXED),
    "03_cleaning_log.csv": ("The one step the notes stage records: labels matched to notes.", MIXED),
    "03_merge_log.csv": ("Every join of Part 3 with the matched and unmatched counts.", MIXED),
    # Part 3, analysis
    "03_base_by_plan.csv": ("The base on 1 Jul 2026 by plan: active, left, bills, at scale.", MIXED),
    "03_segments.csv": ("Twenty segments with a plain rule, counts in the sample and at scale, offers that fit and reach per channel.", MIXED),
    "03_monthly_churn.csv": ("Postpaid churn per month Jan to Jun 2026 by the client's definition.", MIXED),
    "03_churn_mix_rate.csv": ("Churn split between the mix of customers and the rate within each group.", MIXED),
    "03_churn_drivers.csv": ("Six-month churn by plan, phone tier, tenure band, contract status and data allowance, with ranges.", MIXED),
    "03_tenure_time_honest.csv": ("Churn by tenure band measured at a cutoff, so tenure is not read after the fact.", MIXED),
    "03_cutoff_tests.csv": ("The early-warning test: flags from data dated before each cutoff and churn in the next 60 days.", MEASURED),
    "03_note_reasons.csv": ("What the labelled notes say: leave signals and reasons, with churn afterwards.", MIXED),
    "03_category_vs_intent.csv": ("The agent's category against the leave signal the note states.", MIXED),
    "03_lead_times.csv": ("Days between the first leave note and leaving.", MIXED),
    "03_holdout_balance.csv": ("Treated and held-back groups compared before the send.", MEASURED),
    "03_campaign_lift.csv": ("Treated minus held-back conversion per pool, with the Newcombe range and the caused share.", MEASURED),
    "03_campaign_halves.csv": ("The held-back result split into two halves of the period.", MEASURED),
    "03_campaign_money.csv": ("Spend, credited and caused revenue and six-month profit per pool.", MIXED),
    "03_contact_harm.csv": ("Churn within 90 days of a contact, treated against held back.", MEASURED),
    "03_targeting_waste.csv": ("Messages sent to customers who could not take the offer.", CREDITED),
    "03_late_credit.csv": ("Conversions credited after the tracking window.", CREDITED),
    "03_room_to_earn.csv": ("Per offer: the pool, the lift needed to break even and what a taker earns.", ESTIMATED),
    "03_acquisition_channels.csv": ("Paid acquisition per channel: spend, new lines, cost per line, ROAS, payback.", CREDITED),
    "03_acquisition_trend.csv": ("Paid acquisition per month.", CREDITED),
    "03_new_line_mix.csv": ("What plans new lines take.", CREDITED),
    "03_winback.csv": ("Win-back campaigns: spend, returns, ROAS.", CREDITED),
    "03_checks.csv": ("The Part 3 checks, including the shuffled-label control.", INPUT_CHECK),
    "03_findings_summary.md": ("One page of the Part 3 findings with every number read from the tables.", MIXED),
    "03_chart_base_by_plan.png": ("Chart: the base by plan.", MIXED),
    "03_chart_monthly_churn.png": ("Chart: monthly postpaid churn.", MIXED),
    "03_chart_churn_drivers.png": ("Chart: churn by driver.", MIXED),
    "03_chart_cutoff_tests.png": ("Chart: the early-warning lift at five cutoffs.", MEASURED),
    "03_chart_credited_vs_caused.png": ("Chart: credited against caused conversions.", MEASURED),
    "03_chart_lift_by_offer.png": ("Chart: held-back lift by offer.", MEASURED),
    "03_chart_reach_vs_eligible.png": ("Chart: who past sends reached against who could take the offer.", CREDITED),
    "03_chart_paid_channels.png": ("Chart: paid channels against break-even.", CREDITED),
    "03_chart_paid_trend.png": ("Chart: paid acquisition over time.", CREDITED),
    "03_chart_note_reasons.png": ("Chart: the reasons in the labelled notes.", MIXED),
    "03_chart_lead_times.png": ("Chart: days from the first leave note to leaving.", MIXED),
    # Part 4
    "04_assumptions.csv": ("The register: every sizing input with its low, base and high, unit, type and source.", MIXED),
    "04_unit_economics.csv": ("Per offer, channel and kept-customer stratum: costs, earnings and value.", ESTIMATED),
    "04_goal1_retention.csv": ("Goal 1 per arm and scenario: value per contacted customer and per year.", ESTIMATED),
    "04_goal2_upsell.csv": ("Goal 2 per item and scenario: stop-doing savings and the plan upgrade.", ESTIMATED),
    "04_goal3_new_customers.csv": ("Goal 3: win-back value, paid scenarios and the plan mix.", ESTIMATED),
    "04_scenarios.csv": ("Which end of each input every scenario uses.", ESTIMATED),
    "04_tornado.csv": ("Each input moved to its low and high, ranked by how far the goal moves.", ESTIMATED),
    "04_break_evens.csv": ("The break-evens per goal, item and scenario.", ESTIMATED),
    "04_value_claims.csv": ("The value claim per goal: owner role, baseline, P&L line, date to prove.", ESTIMATED),
    "04_overlap.csv": ("The one-offer rules and the count each removes.", ESTIMATED),
    "04_page_one.csv": ("The page-one row per goal: range, base, the assumption that matters most.", ESTIMATED),
    "04_checks.csv": ("The Part 4 checks.", INPUT_CHECK),
    "04_sizing_summary.md": ("One page: each goal in NT$ as a range with the assumptions that matter.", ESTIMATED),
    "04_sizing_workbook.xlsx": ("The workbook: page one, assumptions, each goal and a calculator with live formulas.", ESTIMATED),
    "04_chart_goal_ranges.png": ("Chart: the three goals as ranges.", ESTIMATED),
    "04_chart_tornado_goal1.png": ("Chart: Goal 1 tornado.", ESTIMATED),
    "04_chart_tornado_goal2.png": ("Chart: Goal 2 tornado.", ESTIMATED),
    "04_chart_tornado_goal3.png": ("Chart: Goal 3 tornado.", ESTIMATED),
    "04_chart_goal1_breakeven.png": ("Chart: Goal 1 value against the save rate with the break-evens.", ESTIMATED),
    # Part 5
    "05_offers.csv": ("The nine approved offers: cost per taker, the named past campaign, who can get them, allowed numbers.", MIXED),
    "05_channels.csv": ("Per channel: send cost, consent share, creative cost from a named campaign, footer rule, slots.", MIXED),
    "05_audiences.csv": ("The audiences as written rules with every exclusion counted, scale, reach, evidence and priority.", MIXED),
    "05_audience_members.csv": ("One sample customer per audience with priority order, group or arm, offer and reason group.", MIXED),
    "05_call_list_month1.csv": ("The A1 customers the first month's call capacity reaches.", MIXED),
    "05_campaigns.csv": ("The example campaigns that passed: who, offer, channel, timing, counts, reserved lines, expected range, break-even.", MIXED),
    "05_messages.csv": ("One field of one variant per row (slots, offer line, footer, assembled body) with its source and verdict.", MIXED),
    "05_check_findings.csv": ("Every checker finding on new copy, saved drafts and the planted cases.", MIXED),
    "05_draft_verdicts.csv": ("One saved AI draft per row: request hash, model, schema result, verdict, variants passed.", MIXED),
    "05_qa_checklist.csv": ("The 14 QA items per campaign: pass, fail or manual.", MIXED),
    "05_audit_campaigns.csv": ("All 240 past campaigns through the checker: footer state, banned claims, offer allowed.", MIXED),
    "05_audit_findings.csv": ("The ranked audit findings with count, share, why it matters and what the engine does.", MIXED),
    "05_conflicts.csv": ("Which rule wins when rules meet, and how many customers each removes.", MIXED),
    "05_ledger.csv": ("Reservations by line against NT$2.5M and calls per month against 2,000.", MIXED),
    "05_refusals.csv": ("The nine must-refuse briefs: the rule expected, the rule found, the message and the fix.", MIXED),
    "05_needs_live_run.csv": ("Example briefs without a valid saved draft (empty once the drafts are saved).", MIXED),
    "05_decision_records.csv": ("One decision record per campaign; approver and date blank until signed.", MIXED),
    "05_checks.csv": ("The Part 5 checks.", INPUT_CHECK),
    "05_engine_summary.md": ("One page: the campaigns, the audiences, the refusals, the audit findings.", MIXED),
    "05_pack_B1.xlsx": ("The campaign pack for B1 (retention care call): Summary, Brief, Audience, Messages, QA, Money, Stop rule, Decision record, Send list.", MIXED),
    "05_pack_B1.md": ("The B1 pack as text.", MIXED),
    "05_pack_B1M.xlsx": ("The campaign pack for B1M (retention care message).", MIXED),
    "05_pack_B1M.md": ("The B1M pack as text.", MIXED),
    "05_pack_B2.xlsx": ("The campaign pack for B2 (plan upgrade).", MIXED),
    "05_pack_B2.md": ("The B2 pack as text.", MIXED),
    "05_pack_B3.xlsx": ("The campaign pack for B3 (win-back).", MIXED),
    "05_pack_B3.md": ("The B3 pack as text.", MIXED),
    "05_pack_B4.xlsx": ("The campaign pack for B4 (Google Search held-back test).", MIXED),
    "05_pack_B4.md": ("The B4 pack as text.", MIXED),
    "05_chart_audit_footer_by_channel.png": ("Chart: past campaigns missing the legal footer, by channel.", MIXED),
    "05_chart_audiences.png": ("Chart: the audiences and their exclusions.", MIXED),
    "05_chart_ledger.png": ("Chart: the reservations against the pilot budget.", MIXED),
    # Part 6
    "06_past_earned.csv": ("What past campaigns caused per pool, with the Newcombe and bootstrap ranges.", MEASURED),
    "06_pooling_check.csv": ("Raw pooled lift against the campaign-stratified lift, with Cochran's Q.", MEASURED),
    "06_harm_check.csv": ("Churn within 90 days of a contact by objective, treated against held back.", MEASURED),
    "06_pilot_cells.csv": ("Each pilot campaign x eligibility cell x arm: selected and contacted at scale and in the sample.", ESTIMATED),
    "06_balance_sample.csv": ("The sample assignment per arm with the sample-ratio test.", MIXED),
    "06_pilot_budget.csv": ("Every budget line per pilot campaign and scenario, the totals, the unreserved remainder, calls a month.", ESTIMATED),
    "06_base_churn.csv": ("The pilot's own base churn: flagged postpaid customers who left within 30, 60 and 90 days of a cutoff.", MEASURED),
    "06_power.csv": ("Per comparison and base-churn scenario: the detectable drop against the break-even.", ESTIMATED),
    "06_expected_impact.csv": ("Expected six-month-credit margin per cell over save rates and the Part 4 scenarios.", ESTIMATED),
    "06_harm_boundary.csv": ("The weekly harm boundary per arm from the seeded simulation.", SIMULATED),
    "06_stop_rules.csv": ("The seven stop rules: trigger, threshold, cadence, data, action.", MIXED),
    "06_calendar.csv": ("The pilot calendar from setup to the six-month read.", MIXED),
    "06_risks.csv": ("Thirteen risks with likelihood, effect, mitigation, owner and the stop rule that catches each.", MIXED),
    "06_merge_log.csv": ("Every join of Part 6 with the matched and unmatched counts.", MIXED),
    "06_checks.csv": ("The Part 6 checks.", INPUT_CHECK),
    "06_test_card.md": ("The pre-registration: what the pilot tests, how it is read and when it stops.", MIXED),
    "06_pilot_plan.json": ("The plan the readout tool reads: dates, cells, shares, reservations, boundaries, break-evens.", MIXED),
    "06_pilot_summary.md": ("One page: what past campaigns earned, the pilot's cost, impact, break-even, risks and measurement.", MIXED),
    "06_readout_demo_SIMULATED_outcomes.csv": ("Synthetic daily records that show the readout tool's input format (SIMULATED DATA).", SIMULATED),
    "06_readout_demo_SIMULATED_scorecard.csv": ("The weekly scorecard on the simulated records (SIMULATED DATA).", SIMULATED),
    "06_readout_demo_SIMULATED.csv": ("The day-90 readout on the simulated records (SIMULATED DATA).", SIMULATED),
    "06_readout_demo_SIMULATED.md": ("The simulated readout as text (SIMULATED DATA).", SIMULATED),
    "06_chart_credited_vs_caused.png": ("Chart: credited against caused profit with the ranges.", MEASURED),
    "06_chart_pilot_budget.png": ("Chart: the pilot budget by line.", ESTIMATED),
    "06_chart_power.png": ("Chart: detectable drops against break-evens.", ESTIMATED),
    "06_chart_pilot_timeline.png": ("Chart: the pilot timeline.", MIXED),
}
CONDITIONAL = {
    "02_new_notes_review.csv",  # only with --new-notes
    "03_label_confusion.csv",  # only when hand labels and AI labels both exist
    "03_chart_note_reasons.png", "03_chart_lead_times.png",  # only when labels exist
    "05_pack_B1M.xlsx", "05_pack_B1M.md",  # only with [pilot] message_stratum = true
}


def part_of(name: str) -> int:
    m = PREFIX.match(name)
    return int(m.group(1)) if m else 0


def written_by(name: str, stage: str) -> str:
    if name == "00_" + INDEX_FILE + ".csv":
        return INDEX_MODULE
    if name in RUN_FILE_MODULES:
        return RUN_FILE_MODULES[name]
    if stage == "run":
        return AUDIT_LOG_MODULE
    return STAGE_MODULES.get(stage, "formosa/stages/%s.py" % stage)


def describe(name: str) -> tuple:
    """(what, basis) for a file name; a file without a description is an invariant break (a test guards it)."""
    if name not in DESCRIPTIONS:
        raise KeyError("No description for output file %s: add it to formosa/index.py DESCRIPTIONS" % name)
    return DESCRIPTIONS[name]


def build_index(ctx) -> pd.DataFrame:
    """One row per file the run wrote so far, plus the index itself and the three run files."""
    rows = []
    for rec in ctx.outputs:
        what, basis = describe(rec.name)
        rows.append({"file": rec.name, "part": part_of(rec.name), "what": what, "rows": "" if rec.rows is None else int(rec.rows),
                     "written_by": written_by(rec.name, rec.stage), "basis": basis})
    for name in RUN_FILE_MODULES:
        what, basis = describe(name)
        rows.append({"file": name, "part": 0, "what": what, "rows": "", "written_by": written_by(name, "run"), "basis": basis})
    index_name = "00_" + INDEX_FILE + ".csv"
    what, basis = describe(index_name)
    rows.append({"file": index_name, "part": 0, "what": what, "rows": len(rows) + 1, "written_by": INDEX_MODULE, "basis": basis})
    return pd.DataFrame(rows, columns=INDEX_COLUMNS)


def code_map() -> list:
    """The stages in run order with their module folder, what they do and the files they write."""
    from formosa.pipeline import STAGES

    out = []
    for stage in STAGES:
        prefix = "%02d_" % stage.part
        files = sorted(name for name in DESCRIPTIONS if name.startswith(prefix) and name not in CONDITIONAL
                       and name != "00_" + INDEX_FILE + ".csv" and _owner(name) == stage.name)
        out.append({"stage": stage.name, "part": stage.part, "module": STAGE_MODULES[stage.name], "what": STAGE_WHAT[stage.name],
                    "files": files})
    return out


NOTES_FILES = ("03_read_notes.csv", "03_review_queue.csv", "03_label_status.csv", "03_label_agreement.csv", "03_label_confusion.csv",
               "03_cleaning_log.csv", "03_merge_log.csv")


def _owner(name: str) -> str:
    """Which stage writes a file; Part 3 is split between the notes and analysis stages."""
    part = part_of(name)
    if part == 3:
        return "notes" if name in NOTES_FILES else "analysis"
    return {0: "inventory", 2: "clean", 4: "sizing", 5: "engine", 6: "pilot"}[part]


def code_map_markdown() -> str:
    lines = ["| Stage | Part | Code | What it does | Files it writes |", "|---|---|---|---|---|"]
    for row in code_map():
        lines.append("| %s | %d | %s | %s | %d files named %s... (each one listed in 00_index.csv) |"
                     % (row["stage"], row["part"], row["module"], row["what"], len(row["files"]), "%02d_" % row["part"]))
    return "\n".join(lines) + "\n"
