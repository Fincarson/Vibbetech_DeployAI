"""Stage notes (Part 3): match the saved AI labels to every support note. Reads 3_ai_outputs, never writes it.

Reads:  ctx.tables clean.notes, clean.customers; the files under <ai dir>/note_labels/outputs/*.jsonl,
        <ai dir>/note_labels/consistency/rerun_outputs.jsonl and <ai dir>/hand_labels/hand_labels_A.csv, _B.csv
        when they exist. A missing folder or file means "no saved labels", never an error.
Writes: ctx.tables notes.read, notes.review_queue, notes.agreement, notes.label_status, notes.labels (one row
        per labelled note_sha256, for the analysis stage).
Files (prefix 03_): read_notes, review_queue, label_status, label_agreement, label_confusion (only when hand
        labels and AI labels both exist).
read_notes columns: ticket_id, sub_id, date, date_known, category, source, note_sha256, status, leave_signal,
        reasons (codes joined by ";" in codebook order), evidence (label=quote joined by " | "), confidence,
        model, prompt_version, needs_review, review_reason. No note text.
Status per ticket: labelled, unknown, invalid_output, quote_not_found, conflicting_outputs, unclear, no_text,
        safety_review. needs_review is True for every status except labelled and no_text, and for labelled
        rows with confidence low. Only labelled rows feed the analysis.
review_queue: the needs_review rows plus the note text; priority 1 safety_review, 2 active postpaid customers,
        3 the rest; newest date first inside a priority; queue_order is the position.
Headline numbers: labels.labelled_tickets, labels.coverage_pct, labels.unknown_tickets, labels.needs_review,
        labels.leave_decided_tickets, labels.leave_considering_tickets.
"""
import pandas as pd

from formosa.ai.agreement import agreement_table, confusion_table, read_hand_sheet
from formosa.ai.codebook import Codebook
from formosa.ai.outputs import match_outputs, output_files
from formosa.cleaning import rules
from formosa.manifest import hash_folder

READS = ("clean.notes", "clean.customers")
WRITES = ("notes.read", "notes.review_queue", "notes.agreement", "notes.label_status", "notes.labels")
STAGE = "notes"

NOTE_LABELS_DIR = "note_labels"
OUTPUTS_DIR = "outputs"
CONSISTENCY_DIR = "consistency"
RERUN_FILE = "rerun_outputs.jsonl"
HAND_LABELS_DIR = "hand_labels"
HAND_SHEETS = {"A": "hand_labels_A.csv", "B": "hand_labels_B.csv"}

LABELLED, UNKNOWN, INVALID, QUOTE, CONFLICT, UNCLEAR, NO_TEXT, SAFETY = (
    "labelled", "unknown", "invalid_output", "quote_not_found", "conflicting_outputs", "unclear", "no_text",
    "safety_review")
STATUS_ORDER = [LABELLED, UNCLEAR, UNKNOWN, INVALID, QUOTE, CONFLICT, SAFETY, NO_TEXT]
LOW_CONFIDENCE = "low confidence"
READ_COLUMNS = ["ticket_id", "sub_id", "date", "date_known", "category", "source", "note_sha256", "status",
                "leave_signal", "reasons", "evidence", "confidence", "model", "prompt_version", "needs_review",
                "review_reason"]
QUEUE_COLUMNS = ["queue_order", "priority", "ticket_id", "sub_id", "date", "category", "status", "review_reason",
                 "active_postpaid", "free_text_note"]
STATUS_COLUMNS = ["status", "source", "tickets", "pct_of_non_blank", "note"]


def ai_paths(ctx) -> dict:
    base = ctx.paths.ai_outputs_dir()
    return {
        "outputs": base / NOTE_LABELS_DIR / OUTPUTS_DIR,
        "rerun": base / NOTE_LABELS_DIR / CONSISTENCY_DIR / RERUN_FILE,
        "hand": {k: base / HAND_LABELS_DIR / v for k, v in HAND_SHEETS.items()},
    }


def status_for(notes: pd.DataFrame, labels: pd.DataFrame, status_by_sha: dict, ctx) -> pd.DataFrame:
    """One row per note with its status and label columns (blank when there is no label)."""
    out = notes[["ticket_id", "sub_id", "date", "date_known", "category", "source", "note_sha256"]].copy()
    label_cols = ["leave_signal", "reasons", "evidence", "confidence", "model", "prompt_version"]
    right = labels[["note_sha256"] + label_cols].copy()
    for col in right.columns:
        right[col] = right[col].astype(str)
    right["note_sha256"] = right["note_sha256"].astype(out["note_sha256"].dtype)
    joined = ctx.merge(out.reset_index(), right, on="note_sha256", how="left", validate="many_to_one",
                       name="notes to saved labels").set_index("index")
    for col in label_cols:
        out[col] = joined[col].where(joined[col].notna(), "").astype(str)
    blank = notes["note_blank"].fillna(False).astype(bool)
    flagged = notes["scan_flags"].fillna("").astype(str) != ""
    has_label = out["leave_signal"] != ""
    sha_status = out["note_sha256"].map(status_by_sha).fillna("")
    status = pd.Series(UNKNOWN, index=out.index, dtype=object)
    status[sha_status == INVALID] = INVALID
    status[sha_status == QUOTE] = QUOTE
    status[sha_status == CONFLICT] = CONFLICT
    status[has_label] = LABELLED
    status[has_label & (out["leave_signal"] == "unclear")] = UNCLEAR
    status[flagged] = SAFETY
    status[blank] = NO_TEXT
    not_feeding = status != LABELLED
    for col in label_cols:
        out.loc[(status == SAFETY) | (status == NO_TEXT), col] = ""
    out["status"] = status
    low = (status == LABELLED) & (out["confidence"] == "low")
    out["needs_review"] = ((not_feeding & (status != NO_TEXT)) | low).astype("boolean")
    reason = status.where(not_feeding & (status != NO_TEXT), "")
    reason[low] = LOW_CONFIDENCE
    out["review_reason"] = reason.astype(str)
    return out[READ_COLUMNS]


def build_queue(read: pd.DataFrame, notes: pd.DataFrame, customers: pd.DataFrame) -> pd.DataFrame:
    rows = read[read["needs_review"].fillna(False).astype(bool)].copy()
    text = notes.set_index("ticket_id")["free_text_note"]
    rows["free_text_note"] = rows["ticket_id"].map(text).fillna("")
    active_postpaid = customers.loc[customers["active_on_2026_07_01"].fillna(False).astype(bool)
                                    & customers["is_postpaid"].fillna(False).astype(bool), "sub_id"]
    rows["active_postpaid"] = rows["sub_id"].isin(set(active_postpaid)).astype("boolean")
    priority = pd.Series(3, index=rows.index)
    priority[rows["active_postpaid"].fillna(False).astype(bool)] = 2
    priority[rows["status"] == SAFETY] = 1
    rows["priority"] = priority
    rows = rows.sort_values(["priority", "date", "ticket_id"], ascending=[True, False, True], kind="mergesort")
    rows["queue_order"] = range(1, len(rows) + 1)
    return rows[QUEUE_COLUMNS].reset_index(drop=True)


def build_status_table(read: pd.DataFrame, notes: pd.DataFrame) -> pd.DataFrame:
    rows = []
    sources = sorted(read["source"].unique().tolist())
    for source in sources + ["all"]:
        subset = read if source == "all" else read[read["source"] == source]
        non_blank = int((subset["status"] != NO_TEXT).sum())
        for status in STATUS_ORDER:
            n = int((subset["status"] == status).sum())
            pct = round(100.0 * n / non_blank, 2) if non_blank and status != NO_TEXT else float("nan")
            note = {LABELLED: "coverage: labelled share of non-blank notes", UNKNOWN: "no saved AI output for this text",
                    UNCLEAR: "the model could not decide; counted as no leave signal known"}.get(status, "")
            rows.append({"status": status, "source": source, "tickets": n, "pct_of_non_blank": pct, "note": note})
        rows.append({"status": "all_non_blank", "source": source, "tickets": non_blank, "pct_of_non_blank": 100.0 if non_blank else float("nan"),
                     "note": "non-blank notes (the denominator of coverage)"})
    return pd.DataFrame(rows, columns=STATUS_COLUMNS)


def run(ctx) -> dict:
    cfg = ctx.config
    notes = ctx.tables["clean.notes"]
    customers = ctx.tables["clean.customers"]
    codebook = Codebook(cfg["ai"]["note_prompt_version"])
    paths = ai_paths(ctx)
    base = ctx.paths.ai_outputs_dir()
    ctx.ai_hash_before = hash_folder(base) if base.is_dir() else {}  # the analysis stage checks nothing changed

    files = output_files(paths["outputs"])
    outcome, labels, status_by_sha = match_outputs(files, notes, codebook, cfg)
    if outcome.problems:
        ctx.logger.warning("Warning: %d saved label lines could not be used (%d invalid, %d quote not found, %d for an "
                           "unknown note, %d notes with conflicting outputs); those notes go to the review queue",
                           len(outcome.problems), outcome.invalid, outcome.quote_not_found, outcome.unknown_note,
                           outcome.conflicting)
        for name, number, status, problems in outcome.problems[:50]:
            ctx.logger.debug("%s line %d: %s: %s", name, number, status, "; ".join(problems))
    rerun_outcome, rerun_labels, _ = match_outputs([paths["rerun"]] if paths["rerun"].is_file() else [], notes, codebook, cfg)
    if rerun_outcome.problems:
        ctx.logger.warning("Warning: %d lines of the repeat-labelling file could not be used", len(rerun_outcome.problems))

    sheets, invalid = {}, {}
    for key, path in paths["hand"].items():
        if path.is_file():
            sheet, bad = read_hand_sheet(path, codebook)
            sheets[key] = sheet
            invalid[key] = bad
            if bad:
                ctx.logger.warning("Warning: hand-label sheet %s has %d rows with a value outside the codebook; they are "
                                   "left out of the agreement table", path.name, len(bad))
        else:
            sheets[key] = None

    read = status_for(notes, labels, status_by_sha, ctx)
    queue = build_queue(read, notes, customers)
    status_table = build_status_table(read, notes)
    agreement = agreement_table(labels, sheets, rerun_labels, codebook, invalid)
    confusion = confusion_table(labels, sheets, codebook)

    ctx.tables["notes.read"] = read
    ctx.tables["notes.review_queue"] = queue
    ctx.tables["notes.agreement"] = agreement
    ctx.tables["notes.label_status"] = status_table
    ctx.tables["notes.labels"] = labels
    ctx.write_table("read_notes", read, sort_by="ticket_id")
    ctx.write_table("review_queue", queue, sort_by="queue_order")
    ctx.write_table("label_status", status_table, sort_by=["source", "status"])
    ctx.write_table("label_agreement", agreement, sort_by=["comparison", "field"])
    if len(confusion):
        ctx.write_table("label_confusion", confusion, sort_by=["ai_leave_signal", "consensus_leave_signal"])

    non_blank = int((read["status"] != NO_TEXT).sum())
    labelled = int((read["status"] == LABELLED).sum())
    unknown = int((read["status"] == UNKNOWN).sum())
    coverage = round(100.0 * labelled / non_blank, 4) if non_blank else 0.0
    ctx.record_step("notes", "match saved AI labels", "every note matched to the saved outputs by note_sha256; a note "
                    "without a valid saved output is unknown and goes to the review queue",
                    rules.case_document("Notes it has not read may wait in a review queue"), "flag",
                    len(notes), len(notes), cells_changed=labelled, guarded_by="test_notes_stage.py",
                    note="files %d; lines %d; valid %d; labelled tickets %d; unknown %d; coverage %.2f%%"
                         % (outcome.files, outcome.lines, outcome.valid, labelled, unknown, coverage))
    ctx.logger.info("Notes: %d of %d non-blank notes labelled from saved AI outputs (coverage %.1f%%); %d in the review queue"
                    % (labelled, non_blank, coverage, len(queue)))
    add = ctx.headline.add
    add("labels.labelled_tickets", labelled, "tickets", STAGE, "Support notes with a valid saved AI label")
    add("labels.coverage_pct", float(coverage), "percent", STAGE, "Labelled share of non-blank support notes",
        tolerance={"type": "abs", "value": 0.01})
    add("labels.unknown_tickets", unknown, "tickets", STAGE, "Non-blank notes with no saved AI output (status unknown)")
    add("labels.needs_review", int(len(queue)), "tickets", STAGE, "Notes in the review queue")
    add("labels.leave_decided_tickets", int((read["leave_signal"] == "decided").sum()), "tickets", STAGE,
        "Notes labelled leave_signal decided")
    add("labels.leave_considering_tickets", int((read["leave_signal"] == "considering").sum()), "tickets", STAGE,
        "Notes labelled leave_signal considering")
    return {"rows_in": len(notes), "rows_out": len(read)}
