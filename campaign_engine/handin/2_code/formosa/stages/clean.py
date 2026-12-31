"""Stage clean (Part 2): the five raw tables in, the clean tables and every piece of Part 2 evidence out.

Reads:  ctx.tables raw.subscribers, raw.support_tickets, raw.campaigns, raw.campaign_copy, raw.campaign_contacts;
        raw.new_notes when a file was given (not a declared read: it is optional).
Writes: ctx.tables clean.customers, clean.notes, clean.campaigns, clean.copy, clean.contacts, clean.issues,
        clean.new_notes_review (empty with its columns when no new notes file was given).
Files (prefix 02_ added by the writer): customers, support_notes, campaigns, campaign_copy, contacts,
        new_notes_review (only with a new notes file), checks, tieouts, leaky_columns, issues, value_changes,
        date_formats, data_dictionary, chart_rows_before_after.png, chart_problems.png, cleaning_summary.md.
        The cleaning and merge logs are written by the pipeline from ctx.cleaning_log and ctx.merge_log.
Headline numbers: clean_rows.*, duplicates_removed.*, customers.*, dates.contract_end_ambiguous_slash,
        contacts.*, issues.count, checks.fail, tieouts.failing, churn.postpaid_monthly_mean, bill.active_mean.<plan>,
        calls.cost_per_dial, calls.cost_per_conversation.
"""
import pandas as pd

from formosa.cleaning import rules
from formosa.cleaning.campaigns import clean_campaigns, clean_copy
from formosa.cleaning.contacts import clean_contacts
from formosa.cleaning.crosschecks import run_checks
from formosa.cleaning.dictionary import build_dictionary
from formosa.cleaning.evidence import evidence
from formosa.cleaning.notes import CASE_PACK, NEW_NOTES, REVIEW_COLUMNS, clean_notes, empty_review
from formosa.cleaning.register import build_issues
from formosa.cleaning.subscribers import clean_subscribers
from formosa.cleaning.summary import build_summary
from formosa.cleaning.tieouts import postpaid_monthly_churn, run_tieouts
from formosa.report.charts import bar_chart, stacked_bar_chart

RAW_TABLES = {"subscribers": "raw.subscribers", "support_tickets": "raw.support_tickets", "campaigns": "raw.campaigns",
              "campaign_copy": "raw.campaign_copy", "campaign_contacts": "raw.campaign_contacts"}
READS = tuple(RAW_TABLES.values())
WRITES = ("clean.customers", "clean.notes", "clean.campaigns", "clean.copy", "clean.contacts", "clean.issues",
          "clean.new_notes_review")
STAGE = "clean"


def count_tests(ctx) -> int:
    """Number of test functions in the tests folder next to the package (0 when absent)."""
    folder = ctx.paths.code_dir / "tests"
    if not folder.is_dir():
        return 0
    count = 0
    for path in sorted(folder.glob("test_*.py")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("def test_"):
                count += 1
    return count


def run(ctx) -> dict:
    ev = evidence(ctx)
    cfg = ctx.config
    raw = {name: ctx.tables[key] for name, key in RAW_TABLES.items()}
    rows_in = sum(len(df) for df in raw.values())

    customers = clean_subscribers(raw["subscribers"], ctx)
    notes, review = clean_notes(raw["support_tickets"], ctx, CASE_PACK, customers=customers)
    new_notes_line = ""
    if "raw.new_notes" in ctx.tables:
        new_raw = ctx.tables["raw.new_notes"]
        new_notes, new_review = clean_notes(new_raw, ctx, NEW_NOTES, customers=customers, existing=notes)
        notes = pd.concat([notes, new_notes], ignore_index=True).sort_values("ticket_id", kind="mergesort").reset_index(drop=True)
        review = pd.concat([review, new_review], ignore_index=True)
        skipped = int(getattr(ctx, "new_notes_skipped", 0) or 0)
        new_notes_line = ("New notes: %d rows read, %d added, %d duplicates dropped, %d held back for review "
                          "(see 02_new_notes_review.csv)." % (len(new_raw) + skipped, len(new_notes),
                                                              ev.facts["new_notes.duplicates_dropped"],
                                                              ev.facts["new_notes.held_back"]))
        if skipped:
            new_notes_line += " %d rows with the wrong number of fields were skipped by the reader." % skipped
        ctx.logger.info(new_notes_line)
        ev.facts["new_notes.added"] = len(new_notes)
        ev.facts["new_notes.read"] = len(new_raw) + skipped
    elif len(review):
        ctx.logger.warning("Warning: %d case-pack notes share a ticket_id with different content; the most complete row "
                           "was kept and the others are listed in the issue register", len(review))

    campaigns = clean_campaigns(raw["campaigns"], ctx)
    copy = clean_copy(raw["campaign_copy"], campaigns, ctx)
    contacts = clean_contacts(raw["campaign_contacts"], campaigns, customers, ctx)
    incomplete = set(ev.facts["contacts.campaigns_with_incomplete_window"])
    campaigns["tracking_incomplete"] = campaigns["campaign_id"].isin(incomplete).astype("boolean")

    # one example for the issue register: who the "high-usage prepaid users" campaigns really reached
    example_ids = campaigns.loc[campaigns["target_segment"] == rules.SEGMENT_EXAMPLE, "campaign_id"]
    treated = contacts[contacts["campaign_id"].isin(example_ids) & (contacts["group"] == "treatment")]
    plans = treated[["contact_id", "sub_id"]].merge(customers[["sub_id", "plan_type"]], on="sub_id", how="left")
    ev.facts["campaigns.example_campaigns"] = int(len(example_ids))
    ev.facts["campaigns.example_treated"] = int(len(treated))
    ev.facts["campaigns.example_prepaid"] = int((plans["plan_type"] == "prepaid").sum())
    ev.facts["subscribers.rows"] = len(customers)
    ev.facts["notes.rows"] = int((notes["source"] == CASE_PACK).sum())

    tables = {"customers": customers, "notes": notes, "campaigns": campaigns, "copy": copy, "contacts": contacts}
    checks = run_checks(tables, cfg, ev.facts)
    for _, row in checks[checks["status"] == "fail"].iterrows():
        ctx.logger.warning("Warning: check failed: %s (%s): %d rows, for example %s", row["check"], row["table"],
                           row["rows_flagged"], row["example_keys"])
    tieouts = run_tieouts(raw, tables, ctx.cleaning_log, cfg, ev.facts)
    for _, row in tieouts[~tieouts["pass"].astype(bool)].iterrows():
        ctx.logger.warning("Warning: tie-out failed: %s: expected %s, actual %s", row["check"], row["expected"], row["actual"])
    issues = build_issues(ev.facts, cfg).to_frame()
    leaky = pd.DataFrame(rules.LEAKY_COLUMNS, columns=["column", "table", "why", "use_instead"])
    leaky["source"] = rules.LEAKY_SOURCE
    dictionary = build_dictionary(tables)

    ctx.tables["clean.customers"] = customers
    ctx.tables["clean.notes"] = notes
    ctx.tables["clean.campaigns"] = campaigns
    ctx.tables["clean.copy"] = copy
    ctx.tables["clean.contacts"] = contacts
    ctx.tables["clean.issues"] = issues
    ctx.tables["clean.new_notes_review"] = review if len(review) else empty_review()

    ctx.write_table("customers", customers, sort_by="sub_id")
    ctx.write_table("support_notes", notes, sort_by="ticket_id")
    ctx.write_table("campaigns", campaigns, sort_by="campaign_id")
    ctx.write_table("campaign_copy", copy, sort_by="campaign_id")
    ctx.write_table("contacts", contacts, sort_by="contact_id")
    if "raw.new_notes" in ctx.tables:
        ctx.write_table("new_notes_review", ctx.tables["clean.new_notes_review"][REVIEW_COLUMNS], sort_by="row_in_file")
    ctx.write_table("checks", checks, sort_by=["table", "check"])
    ctx.write_table("tieouts", tieouts, sort_by="check")
    ctx.write_table("leaky_columns", leaky, sort_by=["table", "column"])
    ctx.write_table("issues", issues, sort_by="issue_id")
    ctx.write_table("value_changes", ev.changes.to_frame(), sort_by=["table", "key", "column"])
    ctx.write_table("date_formats", ev.date_formats.to_frame(), sort_by=["table", "column", "format"])
    ctx.write_table("data_dictionary", dictionary, sort_by=["table", "column"])

    raw_rows = {name: len(df) for name, df in raw.items()}
    duplicates = {"subscribers": ev.facts["subscribers.duplicates_removed"], "support_tickets": ev.facts["notes.duplicates_removed"],
                  "campaigns": ev.facts["campaigns.duplicates_removed"], "campaign_copy": ev.facts["campaign_copy.duplicates_removed"],
                  "campaign_contacts": ev.facts["contacts.duplicates_removed"]}
    clean_rows = {"subscribers": len(customers), "support_tickets": ev.facts["notes.rows"], "campaigns": len(campaigns),
                  "campaign_copy": len(copy), "campaign_contacts": len(contacts)}
    write_charts(ctx, raw_rows, duplicates, clean_rows, issues)
    tests = count_tests(ctx)
    ctx.write_markdown("cleaning_summary", build_summary(raw_rows, clean_rows, duplicates, issues, checks, tieouts, tests,
                                                         new_notes_line))
    add_headline_numbers(ctx, tables, duplicates, checks, tieouts, issues)
    return {"rows_in": rows_in, "rows_out": sum(clean_rows.values())}


def write_charts(ctx, raw_rows, duplicates, clean_rows, issues) -> None:
    labels = list(raw_rows)
    total_removed = sum(duplicates.values())
    fig = stacked_bar_chart(
        labels, {"clean rows": [clean_rows[n] for n in labels], "duplicates removed": [duplicates[n] for n in labels]},
        title="Cleaning removed %s exact duplicate rows and kept every other row" % "{:,}".format(total_removed),
        unit="rows", footnote="Source: the five raw files as delivered; %s raw rows in all." % "{:,}".format(sum(raw_rows.values())),
        accent_names=("duplicates removed",))
    ctx.write_png("chart_rows_before_after", fig)

    shown = issues[(issues["rows_affected"] > 0) & (issues["kind"] != "missing")].copy()
    order = {"unclean": 0, "unreliable": 1, "by_design": 2, "checked_ok": 3}
    shown["order"] = shown["kind"].map(order)
    shown = shown.sort_values(["order", "rows_affected"], ascending=[True, False], kind="mergesort")
    labels = ["%s (%s)" % (row["issue_id"], row["kind"]) for _, row in shown.iterrows()]
    subtle = int(shown["subtle"].astype(bool).sum())
    fig = bar_chart(labels, shown["rows_affected"].tolist(),
                    title="%d of the %d problems with a count are subtle ones that look clean (in blue)" % (subtle, len(shown)),
                    unit="rows affected (log scale)", footnote="Source: 02_issues.csv; one bar per problem, grouped by kind.",
                    accent=shown["subtle"].astype(bool).tolist(), horizontal=True, log=True, figsize=(10, 9))
    ctx.write_png("chart_problems", fig)


def add_headline_numbers(ctx, tables, duplicates, checks, tieouts, issues) -> None:
    ev = evidence(ctx)
    f = ev.facts
    cfg = ctx.config
    add = ctx.headline.add
    for name, df in tables.items():
        add("clean_rows." + name, len(df), "rows", STAGE, "Rows in the clean %s table" % name)
    for name in ("subscribers", "support_tickets", "campaign_contacts"):
        add("duplicates_removed." + name, duplicates[name], "rows", STAGE, "Exact duplicate rows removed from %s.csv" % name)
    add("customers.active", f["subscribers.active"], "customers", STAGE, "Customers active on 1 July 2026 (churn_flag 0)")
    add("customers.active_postpaid", f["subscribers.active_postpaid"], "customers", STAGE, "Active postpaid customers")
    add("customers.left", f["subscribers.left"], "customers", STAGE, "Customers who left between 1 Jan and 30 Jun 2026")
    add("customers.unlimited_data", f["subscribers.unlimited"], "customers", STAGE, "Customers on unlimited data (data_gb 999)")
    add("customers.prepaid_contract_end", f["subscribers.prepaid_contract_end"], "customers", STAGE, "Prepaid customers with a contract_end")
    add("customers.contract_end_after_leaving", f["subscribers.contract_end_after_leaving"], "customers", STAGE,
        "Leavers whose contract_end is more than 730 days after churn_date")
    add("dates.contract_end_ambiguous_slash", f["subscribers.day_first_clean"]["ambiguous_either_way"], "dates", STAGE,
        "Slash contract_end dates that could be read either way (resolved as day-first by the data sheet)")
    add("contacts.not_in_customer_file", f["contacts.not_in_customer_file"], "rows", STAGE, "Contact rows whose sub_id is not in the customer file")
    add("contacts.window_incomplete", f["contacts.window_incomplete"], "rows", STAGE, "Contact rows after 31 May 2026 (unfinished tracking window)")
    add("contacts.duplicate_credit_rows", f["contacts.duplicate_credit_rows"], "rows", STAGE, "Converted rows credited to two campaigns")
    add("issues.count", len(issues), "issues", STAGE, "Rows in the issue register")
    add("checks.fail", int((checks["status"] == "fail").sum()), "checks", STAGE, "Checks with status fail (expected 0)")
    add("tieouts.failing", int((~tieouts["pass"].astype(bool)).sum()), "tie-outs", STAGE, "Tie-outs that do not pass (expected 0)")
    _, mean = postpaid_monthly_churn(tables["customers"], cfg)
    add("churn.postpaid_monthly_mean", float(mean), "percent", STAGE,
        "Mean monthly postpaid churn Jan to Jun 2026 by the client's definition", tolerance={"type": "rel", "value": 1e-6})
    active = tables["customers"][tables["customers"]["active_on_2026_07_01"].fillna(False).astype(bool)]
    means = active.groupby("plan_type")["monthly_arpu_twd"].mean()
    for plan in cfg["facts"]["avg_bill_twd"]["value"]:
        add("bill.active_mean." + plan, float(means.get(plan, float("nan"))), "NT$ per month", STAGE,
            "Mean monthly bill of active %s customers" % plan, tolerance={"type": "abs", "value": 0.05})
    fit = f["campaigns.call_fit"]
    add("calls.cost_per_dial", float(fit["per_dial"] or 0.0), "NT$", STAGE, "Fitted messaging cost per number dialled on Outbound Call campaigns",
        tolerance={"type": "abs", "value": 0.001})
    add("calls.cost_per_conversation", float(fit["per_conversation"] or 0.0), "NT$", STAGE,
        "Fitted messaging cost per conversation on Outbound Call campaigns", tolerance={"type": "abs", "value": 0.001})
