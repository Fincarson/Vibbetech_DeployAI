"""Read, validate and match the saved AI outputs (3_ai_outputs/note_labels/outputs/*.jsonl).

A saved line: {"note_sha256", "prompt_version", "model", "labelled_on", "label": {leave_signal, reasons,
evidence: [{label, quote}], confidence}}.
validate_label(label, codebook) -> list of problems (empty when the object passes the schema).
check_evidence(label, note_text, min_ratio) -> list of problems (one item per reason and for a decided or
    considering leave_signal, none otherwise; every quote found in the note).
quote_found(quote, note, min_ratio) -> (found, how): exact substring after collapsing whitespace and lowercasing,
    or difflib's best word-window ratio at or above min_ratio.
validate_line(text, codebook, notes_by_sha, cfg) -> LineResult (status, problems, record).
output_files(folder) -> the *.jsonl files directly under a folder, in name order.
read_output_files(paths) -> list of (file name, line number, text) for the given files.
match_outputs(paths, notes, codebook, cfg) -> (Outcome, labels DataFrame, status by note_sha256): one row per
    note_sha256 with a valid, agreed label (note_sha256, leave_signal, reasons, evidence, confidence, model,
    prompt_version, labelled_on).
"""
import difflib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from formosa.core.hashing import is_os_file

STATUS_VALID = "valid"
STATUS_INVALID = "invalid_output"
STATUS_QUOTE = "quote_not_found"
STATUS_UNKNOWN_NOTE = "unknown_note"
LINE_STATUSES = (STATUS_VALID, STATUS_INVALID, STATUS_QUOTE, STATUS_UNKNOWN_NOTE)
TOP_KEYS = ("note_sha256", "prompt_version", "model", "labelled_on", "label")
LABEL_LEAVE_SIGNAL = "leave_signal"
SIGNAL_WITH_EVIDENCE = ("decided", "considering")
DATE_RX = re.compile(r"\d{4}-\d{2}-\d{2}")
_WS = re.compile(r"\s+")


def _norm(text: str) -> str:
    return _WS.sub(" ", str(text)).strip().lower()


def quote_found(quote: str, note: str, min_ratio: float) -> tuple:
    """(True, 'exact') when the normalised quote is a substring of the normalised note; else the best ratio over
    word windows of the quote's length (and one word more or less) must reach min_ratio."""
    q = _norm(quote)
    n = _norm(note)
    if not q:
        return False, "empty quote"
    if q in n:
        return True, "exact"
    words = n.split(" ")
    q_words = q.split(" ")
    best = 0.0
    for size in sorted({len(q_words), max(1, len(q_words) - 1), len(q_words) + 1}):
        if size > len(words):
            continue
        for i in range(0, len(words) - size + 1):
            window = " ".join(words[i:i + size])
            matcher = difflib.SequenceMatcher(None, q, window, autojunk=False)
            if matcher.real_quick_ratio() < min_ratio or matcher.quick_ratio() < min_ratio:
                continue
            ratio = matcher.ratio()
            if ratio > best:
                best = ratio
                if best >= 1.0:
                    break
    if best >= min_ratio:
        return True, "fuzzy %.3f" % best
    return False, "best window ratio %.3f" % best


def validate_label(label, codebook) -> list:
    """Schema check in plain code (no extra package): keys, enums, list sizes, uniqueness, quote lengths."""
    problems = []
    if not isinstance(label, dict):
        return ["label is not a JSON object"]
    missing = [k for k in codebook.required if k not in label]
    extra = [k for k in label if k not in codebook.required]
    if missing:
        problems.append("label is missing %s" % ", ".join(missing))
    if extra:
        problems.append("label has unexpected keys %s" % ", ".join(sorted(extra)))
    signal = label.get("leave_signal")
    if signal not in codebook.leave_signals:
        problems.append("leave_signal %r is not one of %s" % (signal, ", ".join(codebook.leave_signals)))
    reasons = label.get("reasons")
    if not isinstance(reasons, list):
        problems.append("reasons is not a list")
    else:
        if len(reasons) > codebook.max_reasons:
            problems.append("reasons has %d items; at most %d allowed" % (len(reasons), codebook.max_reasons))
        if len(set(map(str, reasons))) != len(reasons):
            problems.append("reasons repeats a code")
        for r in reasons:
            if r not in codebook.reasons:
                problems.append("reason %r is not in the codebook" % (r,))
    evidence = label.get("evidence")
    if not isinstance(evidence, list):
        problems.append("evidence is not a list")
    else:
        if len(evidence) > codebook.max_evidence:
            problems.append("evidence has %d items; at most %d allowed" % (len(evidence), codebook.max_evidence))
        for item in evidence:
            if not isinstance(item, dict) or set(item) != {"label", "quote"}:
                problems.append("an evidence item is not {label, quote}")
                continue
            if item["label"] not in codebook.evidence_labels:
                problems.append("evidence label %r is not allowed" % (item["label"],))
            quote = item["quote"]
            if not isinstance(quote, str) or len(quote) < 1 or len(quote) > codebook.max_quote_length:
                problems.append("an evidence quote is empty or longer than %d characters" % codebook.max_quote_length)
    if label.get("confidence") not in codebook.confidences:
        problems.append("confidence %r is not one of %s" % (label.get("confidence"), ", ".join(codebook.confidences)))
    return problems


def check_evidence(label: dict, note_text: str, min_ratio: float) -> tuple:
    """(structure problems, quote problems) for a label that already passes the schema."""
    structure, quotes = [], []
    labels = [item["label"] for item in label["evidence"]]
    expected = []
    if label["leave_signal"] in SIGNAL_WITH_EVIDENCE:
        expected.append(LABEL_LEAVE_SIGNAL)
    expected.extend(label["reasons"])
    for name in expected:
        count = labels.count(name)
        if count == 0:
            structure.append("no evidence for %s" % name)
        elif count > 1:
            structure.append("%d evidence items for %s; exactly one expected" % (count, name))
    for name in labels:
        if name not in expected:
            structure.append("evidence for %s, which is not a reason given%s"
                             % (name, " (leave_signal is %s)" % label["leave_signal"] if name == LABEL_LEAVE_SIGNAL else ""))
    for item in label["evidence"]:
        found, how = quote_found(item["quote"], note_text, min_ratio)
        if not found:
            quotes.append("quote for %s not found in the note (%s): %r" % (item["label"], how, item["quote"][:80]))
    return structure, quotes


@dataclass
class LineResult:
    status: str
    problems: list = field(default_factory=list)
    record: dict | None = None
    note_sha256: str = ""


def validate_line(text: str, codebook, notes_by_sha: dict, cfg: dict) -> LineResult:
    """Check one saved line. notes_by_sha maps note_sha256 to the note text."""
    text = text.strip()
    if not text:
        return LineResult(STATUS_INVALID, ["empty line"])
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as exc:
        return LineResult(STATUS_INVALID, ["not valid JSON (%s)" % exc.msg])
    if not isinstance(obj, dict):
        return LineResult(STATUS_INVALID, ["line is not a JSON object"])
    problems = []
    missing = [k for k in TOP_KEYS if k not in obj]
    if missing:
        problems.append("line is missing %s" % ", ".join(missing))
    sha = str(obj.get("note_sha256", ""))
    if sha and sha not in notes_by_sha:
        return LineResult(STATUS_UNKNOWN_NOTE, ["note_sha256 %s matches no note" % sha[:12]], note_sha256=sha)
    version = cfg["ai"]["note_prompt_version"]
    if obj.get("prompt_version") != version:
        problems.append("prompt_version %r is not %s" % (obj.get("prompt_version"), version))
    if not isinstance(obj.get("model"), str) or not obj.get("model"):
        problems.append("model is missing")
    if not isinstance(obj.get("labelled_on"), str) or not DATE_RX.fullmatch(obj.get("labelled_on", "")):
        problems.append("labelled_on is not a YYYY-MM-DD date")
    problems.extend(validate_label(obj.get("label"), codebook))
    if problems:
        return LineResult(STATUS_INVALID, problems, note_sha256=sha)
    structure, quotes = check_evidence(obj["label"], notes_by_sha[sha], float(cfg["assumptions"]["quote_match_min_ratio"]))
    if structure:
        return LineResult(STATUS_INVALID, structure + quotes, note_sha256=sha)
    if quotes:
        return LineResult(STATUS_QUOTE, quotes, note_sha256=sha)
    return LineResult(STATUS_VALID, [], record=obj, note_sha256=sha)


def output_files(folder) -> list:
    """Every *.jsonl file directly under `folder`, in name order (empty when the folder is absent)."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    return [p for p in sorted(folder.glob("*.jsonl")) if not is_os_file(p.name)]


def read_output_files(paths) -> list:
    """(file name, line number, text) for every non-blank line of the given files, in the order given."""
    lines = []
    for path in paths:
        path = Path(path)
        if not path.is_file():
            continue
        with open(path, encoding="utf-8") as fh:
            for number, text in enumerate(fh, start=1):
                if text.strip():
                    lines.append((path.name, number, text))
    return lines


def _signature(label: dict) -> tuple:
    return label["leave_signal"], tuple(sorted(label["reasons"]))


@dataclass
class Outcome:
    files: int = 0
    lines: int = 0
    valid: int = 0
    invalid: int = 0
    quote_not_found: int = 0
    unknown_note: int = 0
    conflicting: int = 0
    duplicates_agreeing: int = 0
    problems: list = field(default_factory=list)  # (file, line, status, problems)

    def to_dict(self) -> dict:
        return {"files": self.files, "lines": self.lines, "valid": self.valid, "invalid": self.invalid,
                "quote_not_found": self.quote_not_found, "unknown_note": self.unknown_note,
                "conflicting": self.conflicting, "duplicates_agreeing": self.duplicates_agreeing}


LABEL_COLUMNS = ["note_sha256", "leave_signal", "reasons", "evidence", "confidence", "model", "prompt_version",
                 "labelled_on"]


def match_outputs(paths, notes: pd.DataFrame, codebook, cfg: dict) -> tuple:
    """Read the given saved files, validate every line against the notes, and resolve duplicates.

    Returns (Outcome, labels DataFrame, status_by_sha): labels holds one row per note_sha256 with a valid and
    agreed label (reasons joined by ';' in codebook order, evidence as label=quote joined by ' | ');
    status_by_sha maps every note_sha256 that appeared in the files to its final status (valid,
    invalid_output, quote_not_found or conflicting_outputs; a valid line wins over an invalid one for the same
    note, so a bad retry never removes a good label).
    """
    notes_by_sha = {}
    for sha, text in zip(notes["note_sha256"], notes["free_text_note"]):
        notes_by_sha.setdefault(sha, text)
    outcome = Outcome()
    lines = read_output_files(paths)
    outcome.files = len({name for name, _, _ in lines})
    outcome.lines = len(lines)
    valid_by_sha = {}
    status_by_sha = {}
    for name, number, text in lines:
        result = validate_line(text, codebook, notes_by_sha, cfg)
        if result.status == STATUS_VALID:
            outcome.valid += 1
            valid_by_sha.setdefault(result.note_sha256, []).append(result.record)
        else:
            if result.status == STATUS_INVALID:
                outcome.invalid += 1
            elif result.status == STATUS_QUOTE:
                outcome.quote_not_found += 1
            else:
                outcome.unknown_note += 1
            outcome.problems.append((name, number, result.status, result.problems))
            if result.note_sha256 and result.note_sha256 not in valid_by_sha:
                status_by_sha[result.note_sha256] = result.status
    rows = []
    for sha, records in valid_by_sha.items():
        signatures = {_signature(r["label"]) for r in records}
        if len(signatures) > 1:
            status_by_sha[sha] = "conflicting_outputs"
            outcome.conflicting += 1
            continue
        if len(records) > 1:
            outcome.duplicates_agreeing += len(records) - 1
        status_by_sha[sha] = STATUS_VALID
        rec = records[0]
        label = rec["label"]
        reasons = [r for r in codebook.reasons if r in label["reasons"]]
        rows.append({
            "note_sha256": sha, "leave_signal": label["leave_signal"], "reasons": ";".join(reasons),
            "evidence": " | ".join("%s=%s" % (e["label"], e["quote"]) for e in label["evidence"]),
            "confidence": label["confidence"], "model": rec["model"], "prompt_version": rec["prompt_version"],
            "labelled_on": rec["labelled_on"],
        })
    labels = pd.DataFrame(rows, columns=LABEL_COLUMNS).sort_values("note_sha256", kind="mergesort").reset_index(drop=True)
    return outcome, labels, status_by_sha
