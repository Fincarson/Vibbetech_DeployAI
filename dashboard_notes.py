"""Load offline case notes and reuse the engine's validation for saved labels."""
import csv
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from campaign_bridge import CODE
from case_paths import OUTPUT_DIR, saved_notes_path
from formosa_notes import note_digest, read_cache
from run import clean_keyed_rows

NOTE_FIELDS = ("ticket_id", "sub_id", "date", "category", "free_text_note")
INTENTS = {"decided": "explicit", "considering": "possible", "none": "not_stated"}
REASONS = {
    "price_value": "price_competition", "competitor": "price_competition", "cheaper_plan": "price_competition",
    "bill_problem": "billing_problem", "billing_admin": "billing_problem", "network": "network_quality",
    "device_upgrade": "upgrade_intent", "more_data": "upgrade_intent", "travel": "roaming_interest",
}


def _engine_records(data, ai):
    if str(CODE) not in sys.path:
        sys.path.insert(0, str(CODE))
    from formosa.ai.__main__ import clean_notes_table
    from formosa.ai.codebook import Codebook
    from formosa.ai.outputs import match_outputs, output_files
    from formosa.config import load_settings
    from formosa.context import RunContext
    from formosa.core.errors import FormosaError
    from formosa.paths import Paths
    from formosa.runlog import get_logger
    from formosa.stages.notes import LABELLED, status_for

    paths = Paths.resolve(data_dir=data, ai_dir=ai)
    cfg = load_settings()
    try:
        with TemporaryDirectory(prefix="vibbetech-notes-") as folder:
            notes = clean_notes_table(paths, cfg, folder)
            book = Codebook(cfg["ai"]["note_prompt_version"])
            files = output_files(paths.ai_outputs_dir() / "note_labels/outputs")
            _, labels, statuses = match_outputs(files, notes, book, cfg)
            ctx = RunContext(paths=paths, config=cfg, logger=get_logger(), out_dir=Path(folder))
            labelled = status_for(notes, labels, statuses, ctx)
    except FormosaError as error:
        raise ValueError("The case notes could not be loaded.") from error

    rows = notes[list(NOTE_FIELDS)].fillna("")
    records = []
    for note, result in zip(rows.itertuples(), labelled.itertuples(), strict=True):
        if result.status != LABELLED:
            continue
        quotes = [entry.partition("=")[2] for entry in result.evidence.split(" | ")]
        evidence = next((quote for quote in quotes if quote and quote in note.free_text_note), "")
        reason = result.reasons.partition(";")[0]
        intent = INTENTS[result.leave_signal]
        if not evidence and (reason or intent != "not_stated"):
            continue
        records.append({"ticket_id": note.ticket_id, "input_sha256": result.note_sha256,
                        "reason": REASONS.get(reason, "other") if reason else "unknown",
                        "cancel_intent": intent, "evidence": evidence, "model": result.model})
    return records


def load_notes(data, ai, *, use_engine=True):
    with (data / "support_tickets.csv").open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        columns = reader.fieldnames or []
        if not set(NOTE_FIELDS).issubset(columns):
            raise ValueError("The original support_tickets.csv is missing required columns.")
        clean, _ = clean_keyed_rows(reader, columns, "ticket_id")

    local_notes = [{field: note[field] for field in NOTE_FIELDS} for note in clean]
    records = _engine_records(data, ai) if use_engine and (ai / "note_labels" / "outputs").is_dir() else []

    cached = read_cache(saved_notes_path(OUTPUT_DIR / "formosa"))["records"]
    identities = {(note["ticket_id"], note_digest(note["free_text_note"].strip())) for note in local_notes}
    records.extend(record for record in cached if isinstance(record, dict)
                   and all(isinstance(record.get(key), str) for key in ("ticket_id", "input_sha256"))
                   and (record["ticket_id"], record["input_sha256"]) in identities)
    return {"notes": local_notes, "records": records}
