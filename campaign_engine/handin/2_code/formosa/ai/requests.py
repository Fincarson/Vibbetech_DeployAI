"""Labelling requests: one request per distinct note text, in batches, plus the consistency sample.

build_requests(notes, cfg) -> (requests, excluded)
    notes: the clean notes table (ticket_id, free_text_note, note_sha256, note_blank, scan_flags).
    requests: list of {"note_sha256", "ticket_ids": [sorted], "note"} ordered by first ticket_id.
    excluded: {"blank": n, "safety_review": n} counted in tickets.
split_batches(requests, size) -> list of lists.
write_requests(requests, excluded, codebook, cfg, folder) -> manifest dict; writes batch_NNNN.jsonl files and
    manifest.json into `folder` (UTF-8, LF, one JSON object per line, ensure_ascii False).
consistency_sample(requests, size, salt) -> the `size` requests first in stable_bucket(note_sha256, salt) order.
write_jsonl(rows, path) writes any list of dicts as JSON lines.
"""
import json
from pathlib import Path

import pandas as pd

from formosa.core.hashing import stable_bucket
from formosa.core.io import write_text

BUCKETS = 2 ** 31
EXCLUDE_REASONS = ("blank", "safety_review")


def build_requests(notes: pd.DataFrame, cfg: dict) -> tuple:
    blank = notes["note_blank"].fillna(False).astype(bool)
    flagged = notes["scan_flags"].fillna("").astype(str) != ""
    excluded = {"blank": int(blank.sum()), "safety_review": int((flagged & ~blank).sum())}
    usable = notes[~blank & ~flagged]
    groups = {}
    for ticket, sha, text in zip(usable["ticket_id"], usable["note_sha256"], usable["free_text_note"]):
        entry = groups.setdefault(sha, {"note_sha256": sha, "ticket_ids": [], "note": text})
        entry["ticket_ids"].append(ticket)
    requests = []
    for entry in groups.values():
        entry["ticket_ids"] = sorted(entry["ticket_ids"])
        requests.append(entry)
    requests.sort(key=lambda r: (r["ticket_ids"][0], r["note_sha256"]))
    return requests, excluded


def split_batches(requests: list, size: int) -> list:
    size = max(1, int(size))
    return [requests[i:i + size] for i in range(0, len(requests), size)]


def write_jsonl(rows, path) -> Path:
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    return write_text(text, path)


def batch_name(number: int) -> str:
    return "batch_%04d.jsonl" % number


def write_requests(requests: list, excluded: dict, codebook, cfg: dict, folder) -> dict:
    folder = Path(folder)
    size = int(cfg["assumptions"]["label_batch_size"])
    batches = split_batches(requests, size)
    for number, batch in enumerate(batches, start=1):
        write_jsonl(batch, folder / batch_name(number))
    tickets = sum(len(r["ticket_ids"]) for r in requests)
    manifest = {
        "prompt_version": codebook.version,
        "prompt_file": "2_code/prompts/" + codebook.prompt_path.name,
        "schema_file": "2_code/prompts/" + codebook.schema_path.name,
        "prompt_sha256": codebook.prompt_sha256,
        "distinct_notes": len(requests),
        "tickets_covered": tickets,
        "excluded": {reason: int(excluded.get(reason, 0)) for reason in EXCLUDE_REASONS},
        "batch_size": size,
        "batches": len(batches),
        "batch_files": [batch_name(n) for n in range(1, len(batches) + 1)],
        "line_format": {"note_sha256": "SHA-256 of the note text", "ticket_ids": "every ticket with this exact text",
                        "note": "the note text to label"},
        "output_line_format": {"note_sha256": "copied from the request", "prompt_version": codebook.version,
                               "model": "model id", "labelled_on": "YYYY-MM-DD",
                               "label": "the JSON object the prompt file asks for"},
    }
    text = json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    write_text(text, folder / "manifest.json")
    return manifest


def consistency_sample(requests: list, size: int, salt: str) -> list:
    ordered = sorted(requests, key=lambda r: (stable_bucket(r["note_sha256"], salt, BUCKETS), r["note_sha256"]))
    return ordered[:int(size)]
