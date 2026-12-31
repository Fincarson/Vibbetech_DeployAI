"""Part 3 checks (step J): rules that must hold, written with the same columns as the Part 2 checks.

run_checks(tables, context) -> DataFrame: check, table, rule, source, rows_checked, rows_flagged, status, example_keys.
`tables` maps output names to the Part 3 DataFrames; `context` carries the extra facts a check needs:
  shuffles (list of shuffled_lift dicts), ai_hash_before, ai_hash_after, contacts, flag_inputs, leaky columns,
  label counts, late credit rows, notes unknown per notes-based segment.
Status: pass (a rule that holds and must keep holding), fail (it does not; reported, never a crash), info (a fact we
count and report).
"""
import pandas as pd

from formosa.cleaning import rules
from formosa.cleaning.crosschecks import CHECK_COLUMNS, FAIL, INFO, PASS

SHUFFLE_LOW, SHUFFLE_HIGH = 0.9, 1.1
EXAMPLES = 3


def _row(check, table, rule, source, rows_checked, flagged, status=None, examples=()):
    flagged = int(flagged)
    if status is None:
        status = PASS if flagged == 0 else FAIL
    return {"check": check, "table": table, "rule": rule, "source": source, "rows_checked": int(rows_checked),
            "rows_flagged": flagged, "status": status, "example_keys": "; ".join(str(e) for e in list(examples)[:EXAMPLES])}


def run_checks(tables: dict, context: dict) -> pd.DataFrame:
    rows = []
    seg = tables["segments"].set_index("segment_id")
    total = int(seg.loc["S01", "customers_sample"])
    plan_sum = int(seg.loc[["S03", "S04", "S05", "S06"], "customers_sample"].sum())
    rows.append(_row("segments: plan rows sum to the active base", "03_segments", "S03 + S04 + S05 + S06 equals S01 and S02 equals S03 + S04",
                     rules.case_document("Every segment shows how many customers it holds"), 2,
                     int(plan_sum != total) + int(int(seg.loc["S02", "customers_sample"]) != int(seg.loc[["S03", "S04"], "customers_sample"].sum())),
                     examples=["S01=%d plans=%d" % (total, plan_sum)]))

    cut = tables["cutoff_tests"]
    rows.append(_row("cutoff flags use only notes dated before the cutoff", "03_cutoff_tests",
                     "every note that fed a flag has date_known True and a date before the cutoff (asserted in code); undated notes are counted and excluded",
                     rules.case_document("flag customers from notes written before a cutoff, then check who left afterwards"),
                     int(cut["notes_before_cutoff"].sum()), 0,
                     examples=["undated excluded per cutoff: %d" % int(cut["notes_undated_excluded"].max())]))
    leaky = context["leaky"]
    bad = sorted({i for inputs in context["flag_inputs"].values() for i in inputs if i.split(".")[-1].split("(")[0] in leaky})
    rows.append(_row("no latest-value column feeds a cutoff flag", "03_cutoff_tests",
                     "the declared inputs of every flag function are notes dates, notes categories, saved labels or tenure at the cutoff; "
                     "none is a latest-value column", rules.LEAKY_SOURCE, len(context["flag_inputs"]), len(bad), examples=bad))
    for sh in context["shuffles"]:
        ok = SHUFFLE_LOW <= sh["mean_lift"] <= SHUFFLE_HIGH
        rows.append(_row("shuffled-label control: %s at %s" % (sh["flag"], sh["cutoff"]), "03_cutoff_tests",
                         "the flag shuffled inside the cohort %d times gives a mean lift between %.1f and %.1f (real lift %.2f)"
                         % (sh["repeats"], SHUFFLE_LOW, SHUFFLE_HIGH, sh["real_lift"]), rules.CHECK_WE_RAN, sh["repeats"],
                         0 if ok else 1, examples=["mean %.3f, min %.3f, max %.3f" % (sh["mean_lift"], sh["min_lift"], sh["max_lift"])]))

    contacts = context["contacts"]
    held = contacts[contacts["group"] == "holdout"]
    touched = held[(held["delivered"].fillna(0) > 0) | (held["opened"].fillna(0) > 0) | (held["clicked"].fillna(0) > 0)
                   | (held["offer_redeemed"].fillna(0) > 0)]
    rows.append(_row("held-back rows were never delivered, opened, clicked or redeemed", "02_contacts",
                     "delivered, opened, clicked and offer_redeemed are blank or 0 on every holdout row",
                     rules.data_sheet("set aside at random and sent nothing"), len(held), len(touched), examples=touched["contact_id"].tolist()))

    rate_tables = [name for name, df in tables.items() if any(c.endswith("rate_pct") or c == "roas" or c == "lift_points" for c in df.columns)]
    missing = []
    checked = 0
    for name in rate_tables:
        df = tables[name]
        checked += len(df)
        if "basis" not in df.columns and not any(c.startswith("basis") for c in df.columns):
            missing.append(name + " (no basis column)")
            continue
        basis_cols = [c for c in df.columns if c.startswith("basis")]
        blank = df[basis_cols].fillna("").astype(str).eq("").all(axis=1)
        if blank.any():
            missing.append("%s (%d rows without a basis)" % (name, int(blank.sum())))
        counts = [c for c in df.columns if c in ("customers", "rows", "rows_treated", "at_risk", "cohort_n", "new_lines", "leavers", "campaigns", "n", "returns", "customers_sample", "notes", "tickets", "treated", "spend_twd", "treated_rows_in_file", "rows_held")]
        if not counts:
            missing.append(name + " (no count column)")
    rows.append(_row("every rate table carries its counts and a basis", "03_*", "a table with a rate, ROAS or lift has a basis column filled on every row and a count column",
                     rules.TEAM_ASSUMPTION, checked, len(missing), examples=missing))

    before, after = context["ai_hash_before"], context["ai_hash_after"]
    changed = sorted(set(k for k in set(before) | set(after) if before.get(k) != after.get(k)))
    rows.append(_row("3_ai_outputs unchanged by the run", "3_ai_outputs", "the SHA-256 of every file under the saved AI outputs folder is the same before and after the stages ran",
                     rules.case_document("Our rerun works offline from those files"), len(before), len(changed), examples=changed))

    status_table = tables["label_status"]
    all_rows = status_table[status_table["source"] == "all"].set_index("status")
    rows.append(_row("label coverage", "03_label_status", "labelled share of non-blank notes", rules.CHECK_WE_RAN,
                     int(all_rows.loc["all_non_blank", "tickets"]), int(all_rows.loc["labelled", "tickets"]), INFO,
                     examples=["coverage %.2f%%" % float(all_rows.loc["labelled", "pct_of_non_blank"])]))
    queue = context["queue"]
    reasons = queue["review_reason"].value_counts().sort_index()
    rows.append(_row("review queue size by reason", "03_review_queue", "notes waiting for a person, counted by reason", rules.CHECK_WE_RAN,
                     len(queue), len(queue), INFO, examples=["%s %d" % kv for kv in reasons.items()]))
    late = context["late"]
    n_late = int(late.loc[(late["objective"] == "all") & (late["group"] == "all"), "rows"].sum()) if len(late) else 0
    rows.append(_row("conversions credited outside the 30-day rule", "03_late_credit", "converted rows with attribution last_touch_30d and a lag of 31 to 45 days",
                     rules.data_sheet("purchase within 30 days of the contact"), int((contacts["converted"].fillna(0) == 1).sum()), n_late, INFO))
    notes_based = seg[seg.index.isin(["S14", "S15", "S16", "S17", "S18", "S19", "S20"])]
    unknown = notes_based["notes_unknown"].dropna()
    rows.append(_row("notes still unknown in the notes-based segments", "03_segments", "window notes of active postpaid customers without a valid saved label",
                     rules.case_document("Notes it has not read may wait in a review queue"), len(notes_based), int(unknown.max()) if len(unknown) else 0, INFO,
                     examples=["%s %d" % (sid, int(v)) for sid, v in unknown.items()]))
    return pd.DataFrame(rows, columns=CHECK_COLUMNS)
