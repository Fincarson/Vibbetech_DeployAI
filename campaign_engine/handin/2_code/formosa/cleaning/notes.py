"""clean_notes(raw, ctx, source, customers=None, existing=None) -> (notes table, review rows).

Used for the case-pack notes (source "case_pack") and for a judge's new file (source "new_notes", with the
case-pack notes as `existing`). The same rules and checks run on both.
Input columns (text): ticket_id, sub_id, date, category, free_text_note.
Output columns: ticket_id, sub_id, date (ISO or blank), date_format, date_known, category, category_missing,
  category_unexpected, free_text_note (trimmed, inner text untouched), note_sha256, note_blank, source,
  in_customer_file, after_churn, date_in_window, id_pattern_ok, scan_flags.
note_sha256 is sha256_text(free_text_note) of the trimmed note exactly as written in this table, blank notes
included. Later parts match saved AI outputs to notes by (ticket_id, note_sha256).
Review rows (new notes only, plus any case-pack key conflicts): row_in_file, ticket_id, sub_id, reason, date,
  category, free_text_note. row_in_file counts data rows from 1 (the header is row 0).
New rows: same ticket_id and content as an existing note or an earlier row in the file -> dropped as a
duplicate; blank ticket_id, or a ticket_id already used with different content -> held back with the reason;
everything else is added with source new_notes and flags.
"""
import pandas as pd

from formosa.cleaning import rules
from formosa.cleaning.dates import day_first_evidence, format_counts, parse_dates
from formosa.cleaning.evidence import evidence
from formosa.cleaning.labels import map_labels
from formosa.cleaning.text import dedupe_exact, id_pattern_ok, resolve_key_conflicts, trim_frame
from formosa.core.hashing import sha256_text

INPUT_COLUMNS = ["ticket_id", "sub_id", "date", "category", "free_text_note"]
OUTPUT_COLUMNS = ["ticket_id", "sub_id", "date", "date_format", "date_known", "category", "category_missing",
                  "category_unexpected", "free_text_note", "note_sha256", "note_blank", "source",
                  "in_customer_file", "after_churn", "date_in_window", "id_pattern_ok", "scan_flags"]
REVIEW_COLUMNS = ["row_in_file", "ticket_id", "sub_id", "reason", "date", "category", "free_text_note"]
CASE_PACK = "case_pack"
NEW_NOTES = "new_notes"
REASON_BLANK_ID = "blank ticket_id"
REASON_REUSED_ID = "ticket_id already used with different content"


def empty_review() -> pd.DataFrame:
    return pd.DataFrame({c: pd.Series(dtype=object) for c in REVIEW_COLUMNS})


def scan_flags(notes: pd.Series) -> pd.Series:
    """Semicolon list of the safety-scan names that hit each note ('' when none)."""
    hits = {name: notes.str.contains(rx.pattern, regex=True).fillna(False) for name, rx in rules.SCAN_PATTERNS.items()}
    out = pd.Series("", index=notes.index, dtype=object)
    for name, mask in hits.items():
        out = out.where(~mask, out.where(out == "", out + ";") + name)
    return out


def _content_key(frame: pd.DataFrame) -> pd.Series:
    """One string per row from the five normalised columns, for same-content comparisons."""
    return pd.Series(["\x1f".join(row) for row in frame[INPUT_COLUMNS].astype(str).itertuples(index=False, name=None)], index=frame.index, dtype=object)


def clean_notes(raw: pd.DataFrame, ctx, source: str, customers=None, existing=None) -> tuple:
    ev = evidence(ctx)
    cfg = ctx.config
    table = "support_tickets" if source == CASE_PACK else NEW_NOTES
    prefix = "notes." if source == CASE_PACK else "new_notes."
    n_raw = len(raw)
    raw = raw.reset_index(drop=True)
    row_in_file = pd.Series(range(1, n_raw + 1), index=raw.index)

    trimmed, changed = trim_frame(raw)
    ctx.record_step(table, "trim whitespace", "strip leading and trailing spaces in every text cell; inner text "
                    "is never changed", rules.data_sheet("expect duplicates, mixed formats, missing values and coded "
                                                          "values"), "fix", n_raw, n_raw,
                    cells_changed=sum(changed.values()), guarded_by="test_note_hash.py",
                    note="; ".join("%s %d" % kv for kv in sorted(changed.items())) or "no padded cells")
    ev.facts[prefix + "padded_cells"] = dict(changed)

    iso, fmt = parse_dates(trimmed["date"])
    counts_raw = format_counts(fmt)
    ctx.record_step(table, "parse date", "three explicit patterns (YYYY-MM-DD; D/M/YYYY day first; YYYY-M-D in "
                    "Chinese); anything else becomes blank and is flagged unparsed",
                    rules.data_sheet("Dates written with slashes are day/month/year."), "convert", n_raw, n_raw,
                    cells_changed=counts_raw["day_month_year"] + counts_raw["chinese"], guarded_by="test_dates.py",
                    note="; ".join("%s %d" % kv for kv in counts_raw.items()))
    ev.facts[prefix + "date_formats_raw"] = counts_raw
    ev.facts[prefix + "day_first_raw"] = day_first_evidence(trimmed["date"])

    category, unexpected, _ = map_labels(trimmed["category"], "category")
    if unexpected.any():
        ctx.logger.warning("Warning: %s.category has %d values outside the data sheet list, kept as given: %s",
                           table, int(unexpected.sum()), sorted(category[unexpected].unique())[:5])
    ctx.record_step(table, "map labels", "trimmed category to the data sheet value; values outside the list are "
                    "kept and flagged", rules.data_sheet("Tag the agent chose: `billing`, `cancel_inquiry`, "
                                                          "`coverage`, `device`, `plan_change`, `roaming`, `other`"),
                    "flag", n_raw, n_raw, cells_changed=int(unexpected.sum()), guarded_by="test_labels.py")

    norm = trimmed.copy()
    norm["date"] = iso.where(fmt != "unparsed", trimmed["date"])  # unparsed text kept for same-content tests
    norm["category"] = category
    norm_clean_date = iso

    deduped, removed = dedupe_exact(norm)
    ctx.record_step(table, "drop exact duplicates", "rows equal in every column after trimming and date "
                    "normalising; the first copy stays", rules.data_sheet("expect duplicates"), "drop", n_raw,
                    len(deduped), guarded_by="test_clean_known_answers.py")
    ev.facts[prefix + "duplicates_removed"] = removed

    review_frames = []
    if existing is None:
        rows, set_aside = resolve_key_conflicts(deduped, "ticket_id")
        ctx.record_step(table, "resolve key conflicts", "rows that share ticket_id but differ: the most complete "
                        "row stays (ties: first in file order); the other goes to the review file",
                        rules.TEAM_ASSUMPTION, "drop", len(deduped), len(rows), guarded_by="check keys unique",
                        note="%d rows set aside" % len(set_aside))
        if len(set_aside):
            review_frames.append(set_aside.assign(row_in_file=row_in_file[set_aside.index]))
        ev.facts[prefix + "key_conflicts"] = len(set_aside)
        blank_ids = rows["ticket_id"] == ""
        ev.facts[prefix + "blank_ids"] = int(blank_ids.sum())
    else:
        existing_keys = _content_key(existing[INPUT_COLUMNS])
        keys = _content_key(deduped)
        dup_existing = keys.isin(set(existing_keys))
        ctx.record_step(table, "drop duplicates of existing notes", "same ticket_id and same content as a note "
                        "already in the pipeline (all five columns equal after trimming and date normalising)",
                        rules.TEAM_ASSUMPTION, "drop", len(deduped), int((~dup_existing).sum()),
                        guarded_by="test_new_notes_cleaning.py")
        remaining = deduped[~dup_existing]
        blank_ids = remaining["ticket_id"] == ""
        used = set(existing["ticket_id"]) | set()
        reused = pd.Series(False, index=remaining.index)
        seen = set(used)
        for idx, tid in remaining["ticket_id"].items():
            if tid == "":
                continue
            if tid in seen:
                reused[idx] = True
            else:
                seen.add(tid)
        held = blank_ids | reused
        reasons = pd.Series("", index=remaining.index, dtype=object)
        reasons[blank_ids] = REASON_BLANK_ID
        reasons[reused] = REASON_REUSED_ID
        if held.any():
            review_frames.append(remaining[held].assign(reason=reasons[held], row_in_file=row_in_file[remaining.index[held]]))
        rows = remaining[~held]
        ctx.record_step(table, "hold back unusable rows", "blank ticket_id, or a ticket_id already used with "
                        "different content, goes to the review file with its reason; the run carries on",
                        rules.case_document("Notes it has not read may wait in a review queue"), "drop",
                        len(remaining), len(rows), guarded_by="test_new_notes_cleaning.py",
                        note="blank id %d; reused id %d" % (int(blank_ids.sum()), int(reused.sum())))
        ev.facts[prefix + "duplicates_dropped"] = removed + int(dup_existing.sum())
        ev.facts[prefix + "held_back"] = int(held.sum())
        ev.facts[prefix + "blank_ids"] = int(blank_ids.sum())
        ev.facts[prefix + "reused_ids"] = int(reused.sum())

    n = len(rows)
    out = pd.DataFrame(index=rows.index)
    out["ticket_id"] = rows["ticket_id"]
    out["sub_id"] = rows["sub_id"]
    out["date"] = norm_clean_date[rows.index]
    out["date_format"] = fmt[rows.index].astype(str)
    out["date_known"] = (out["date"] != "").astype("boolean")
    out["category"] = rows["category"]
    out["category_missing"] = (rows["category"] == "").astype("boolean")
    out["category_unexpected"] = unexpected[rows.index].astype("boolean")
    out["free_text_note"] = rows["free_text_note"]
    out["note_sha256"] = rows["free_text_note"].map(sha256_text)
    out["note_blank"] = (rows["free_text_note"] == "").astype("boolean")
    out["source"] = source

    if customers is not None:
        right = customers[["sub_id", "churn_date"]].assign(in_customer_file=True)
        merged = ctx.merge(out[["ticket_id", "sub_id", "date"]].reset_index(), right, on="sub_id", how="left",
                           validate="many_to_one", name="%s to customers" % table).set_index("index")
        out["in_customer_file"] = merged["in_customer_file"].fillna(False).astype("boolean")
        churn = merged["churn_date"].fillna("")
        out["after_churn"] = ((merged["date"] != "") & (churn != "") & (merged["date"] > churn)).astype("boolean")
    else:
        out["in_customer_file"] = pd.Series(pd.NA, index=out.index, dtype="boolean")
        out["after_churn"] = pd.Series(pd.NA, index=out.index, dtype="boolean")

    start = pd.Timestamp(cfg["facts"]["tickets_from"]["value"]).strftime("%Y-%m-%d")
    end = pd.Timestamp(cfg["facts"]["data_through"]["value"]).strftime("%Y-%m-%d")
    in_window = (out["date"] >= start) & (out["date"] <= end)
    out["date_in_window"] = pd.Series(in_window.to_numpy(), index=out.index).astype("boolean").where(out["date"] != "", pd.NA)
    out["id_pattern_ok"] = (id_pattern_ok(rows["ticket_id"], "ticket_id") & id_pattern_ok(rows["sub_id"], "sub_id")).astype("boolean")
    out["scan_flags"] = scan_flags(rows["free_text_note"])

    scans = {name: int(out["scan_flags"].str.contains(name).sum()) for name in rules.SCAN_PATTERNS}
    ev.facts[prefix + "scan_hits"] = scans
    ctx.record_step(table, "safety scans", "phone-like numbers, email addresses, URLs and instruction-like text "
                    "aimed at an AI are flagged (the text is never changed); flagged notes go to human review",
                    rules.TEAM_ASSUMPTION, "flag", n, n, cells_changed=int((out["scan_flags"] != "").sum()),
                    guarded_by="check notes safety scans",
                    note="; ".join("%s %d" % kv for kv in sorted(scans.items())))
    ev.facts[prefix + "blank_dates"] = int((out["date"] == "").sum())
    ev.facts[prefix + "unparsed_dates"] = int((out["date_format"] == "unparsed").sum())
    ev.facts[prefix + "blank_categories"] = int(out["category_missing"].sum())
    ev.facts[prefix + "unexpected_categories"] = int(out["category_unexpected"].sum())
    ev.facts[prefix + "blank_notes"] = int(out["note_blank"].sum())
    ev.facts[prefix + "blank_date_and_category"] = int((out["category_missing"] & (out["date"] == "")).sum())
    ev.facts[prefix + "blank_date_and_note"] = int((out["note_blank"] & (out["date"] == "")).sum())
    ev.facts[prefix + "blank_category_and_note"] = int((out["note_blank"] & out["category_missing"]).sum())
    ev.facts[prefix + "not_in_customer_file"] = int((~out["in_customer_file"].fillna(True)).sum())
    ev.facts[prefix + "after_churn"] = int(out["after_churn"].fillna(False).sum())
    ev.facts[prefix + "outside_window"] = int((~out["date_in_window"].fillna(True)).sum())
    ev.facts[prefix + "id_pattern_bad"] = int((~out["id_pattern_ok"]).sum())
    ev.facts[prefix + "date_min"] = out.loc[out["date"] != "", "date"].min() if (out["date"] != "").any() else ""
    ev.facts[prefix + "date_max"] = out.loc[out["date"] != "", "date"].max() if (out["date"] != "").any() else ""
    ev.facts[prefix + "date_formats_clean"] = format_counts(fmt[rows.index])
    ev.facts[prefix + "day_first_clean"] = day_first_evidence(trimmed.loc[rows.index, "date"])
    ctx.record_step(table, "flag blanks and timing", "blank date (date_known False: the note cannot be placed "
                    "before or after any cutoff), blank category, blank note, sub_id outside the customer file, "
                    "note dated after the customer left, date outside the file's window",
                    rules.data_sheet("Service contacts from October 2025 to 30 June 2026"), "flag", n, n,
                    cells_changed=ev.facts[prefix + "blank_dates"] + ev.facts[prefix + "blank_categories"]
                    + ev.facts[prefix + "blank_notes"], guarded_by="test_clean_known_answers.py",
                    note="blank date %d; blank category %d; blank note %d; not in customer file %d; after churn %d; "
                         "outside window %d" % (ev.facts[prefix + "blank_dates"], ev.facts[prefix + "blank_categories"],
                                                ev.facts[prefix + "blank_notes"], ev.facts[prefix + "not_in_customer_file"],
                                                ev.facts[prefix + "after_churn"], ev.facts[prefix + "outside_window"]))

    if source == CASE_PACK:
        for name, n_before in counts_raw.items():
            ev.date_formats.add(table, "date", name, n_before, ev.facts[prefix + "date_formats_clean"][name])
        raw_ev, clean_ev = ev.facts[prefix + "day_first_raw"], ev.facts[prefix + "day_first_clean"]
        for key in ("first_number_above_12", "second_number_above_12", "ambiguous_either_way"):
            ev.date_formats.add(table, "date", "day_month_year: " + key.replace("_", " "), raw_ev[key], clean_ev[key])
        kept_raw = raw.loc[rows.index]
        for col in ("category", "free_text_note", "sub_id", "ticket_id"):
            ev.changes.add(table, rows["ticket_id"], col, kept_raw[col], rows[col], "trim" if col != "category" else "trim and map label")
        ev.changes.add(table, rows["ticket_id"], "date", kept_raw["date"], out["date"], "date written as YYYY-MM-DD")

    review = pd.concat(review_frames, ignore_index=True) if review_frames else empty_review()
    review = review.reindex(columns=REVIEW_COLUMNS)
    out = out[OUTPUT_COLUMNS].sort_values("ticket_id", kind="mergesort").reset_index(drop=True)
    return out, review
