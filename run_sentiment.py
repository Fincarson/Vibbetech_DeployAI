"""Score cleaned English support notes locally for exploratory case review."""

import argparse
import csv
import hashlib
import io
import json
import math
import random
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from case_paths import AI_OUTPUT_DIR, OUTPUT_DIR, WORK_DIR, existing_analysis_output
from run import csv_write, json_write

DIRECT_EXPORT = "cardiff-sentiment-f3ec4d0"
CONTEXT_EXPORT = "modernbert-sentiment-d421c45"
MODEL_FILES = ("config.json", "tokenizer.json", "onnx/model_quantized.onnx")
MODEL_HASHES = {
    DIRECT_EXPORT: (
        "cdf2b36e0066bd9996e3b9fb3f7c095dc656a0e62c6e3a7327d4ff5541e55b51",
        "1e6506713f00e34406a757acb80f9f3233c1c3950857d32bbc41bcd419d5d8b6",
        "046f7e4cc46b399558fa9b2de966f6b0d42c69e4b01f582bfb4099b01a0bb5d7",
    ),
    CONTEXT_EXPORT: (
        "d5c53ad1e5a23066144e958db475b1f8df7e8e45bf0ef6aba8a842c7f6450be1",
        "6c8aaa9a542084f2457eab775d4eeb51f92a70c0fd9de28d5edb0ddec3c08d30",
        "d49899e1fa3b04701a3e38b8040119d5b089ca9c0774736a23d1f5c9d9e6571f",
    ),
}
POLARITIES = ("negative", "neutral", "positive")
LABELS = (*POLARITIES, "unknown")
CATEGORIES = {"billing", "coverage", "plan_change", "cancel_inquiry", "device", "roaming", "other"}
HYPOTHESES = (
    "The customer reports a problem, an adverse service experience, or dissatisfaction.",
    "The customer makes a routine request or reports a status, without a complaint or praise.",
    "The customer explicitly praises the service or expresses satisfaction with it.",
)
CONFLICT_SCORE = 0.65


def read_notes(path):
    raw = path.read_bytes()
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    required = {"ticket_id", "date", "category", "free_text_note", "date_raw"}
    if not required.issubset(reader.fieldnames or ()):
        raise ValueError("Use clean/support_tickets.csv produced by run.py.")

    seen = set()
    notes = []
    for row in reader:
        ticket_id = row["ticket_id"]
        if not ticket_id or ticket_id in seen:
            raise ValueError("The cleaned notes must have unique, nonempty ticket IDs.")
        seen.add(ticket_id)
        text = row["free_text_note"].strip()
        note_date = date.fromisoformat(row["date"]).isoformat() if row["date"] else ""
        notes.append({
            "ticket_id": ticket_id,
            "input_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "date": note_date,
            "category": row["category"] if row["category"] in CATEGORIES else "uncategorized",
            "free_text_note": text,
        })
    return notes, hashlib.sha256(raw).hexdigest()


def score_unique_notes(texts, models_dir, export, hypotheses=(), batch_size=32):
    """Run local inference once per distinct text and return the two highest scores."""
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    model_dir = models_dir / export
    for name, expected in zip(MODEL_FILES, MODEL_HASHES[export], strict=True):
        with (model_dir / name).open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != expected:
                raise ValueError(f"Model file {name} does not match the pinned revision.")
    config = json.loads((model_dir / "config.json").read_text())
    tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=256, strategy="only_first")
    pad_id = config["pad_token_id"]
    tokenizer.enable_padding(pad_id=pad_id, pad_token=tokenizer.id_to_token(pad_id))
    ort.disable_telemetry_events()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    session = ort.InferenceSession(
        str(model_dir / "onnx/model_quantized.onnx"),
        sess_options=options,
        providers=["CPUExecutionProvider"],
    )

    print(f"Scoring {len(texts):,} distinct notes with {export}.", file=sys.stderr, flush=True)
    scores = {}
    for start in range(0, len(texts), batch_size):
        batch = texts[start:start + batch_size]
        encoded = tokenizer.encode_batch(
            [(text, hypothesis) for text in batch for hypothesis in hypotheses]
            if hypotheses else batch
        )
        logits, = session.run(["logits"], {
            "input_ids": np.array([item.ids for item in encoded], dtype=np.int64),
            "attention_mask": np.array([item.attention_mask for item in encoded], dtype=np.int64),
        })
        if logits.shape != (len(encoded), 2 if hypotheses else 3) or not np.isfinite(logits).all():
            raise ValueError("The sentiment model returned invalid scores.")
        probabilities = np.exp(logits - logits.max(axis=1, keepdims=True))
        probabilities /= probabilities.sum(axis=1, keepdims=True)
        if hypotheses:
            # Class 0 is entailment in the pinned ModernBERT export.
            probabilities = probabilities[:, 0].reshape(len(batch), len(POLARITIES))
        stride = len(hypotheses) or 1
        for index, (text, row) in enumerate(zip(batch, probabilities, strict=True)):
            if any(item.overflowing for item in encoded[index * stride:(index + 1) * stride]):
                scores[text] = (None, None, None)
            else:
                second, best = row.argsort()[-2:]
                scores[text] = (POLARITIES[best], float(row[best]), float(row[second]))
    return scores


def classify_notes(notes, direct_scores, context_scores, minimum):
    rows = []
    for note in notes:
        record = dict(note)
        text = record.pop("free_text_note")
        direct, direct_score, _ = direct_scores.get(text, (None, None, None))
        context, context_score, context_second = context_scores.get(text, (None, None, None))
        supported = {
            label for label, score in ((direct, direct_score), (context, context_score))
            if score is not None and score >= minimum
        }
        if not text:
            reason = "empty_note"
        elif direct_score is None or context_score is None:
            reason = "text_too_long"
        elif context_second >= CONFLICT_SCORE or len(supported) > 1:
            reason = "conflicting_signals"
        elif not supported:
            reason = "below_score_threshold"
        else:
            reason = ""
        rows.append({
            **record,
            "sentiment": "unknown" if reason else supported.pop(),
            "direct_label": direct,
            "direct_score": direct_score,
            "context_label": context,
            "context_score": context_score,
            "context_runner_up": context_second,
            "review_reason": reason,
        })
    return rows


def breakdown(rows):
    counts = Counter(row["sentiment"] for row in rows)
    return {"total": len(rows), **{label: counts[label] for label in LABELS}}


def group_breakdown(rows, field, key, transform):
    groups = defaultdict(list)
    for row in rows:
        value = transform(row[field])
        if value:
            groups[value].append(row)
    return [{key: value, **breakdown(items)} for value, items in sorted(groups.items())]


def make_review_sample(notes, per_category):
    groups = defaultdict(list)
    seen = set()
    for note in notes:
        digest = note["input_sha256"]
        if note["free_text_note"] and digest not in seen:
            seen.add(digest)
            groups[note["category"]].append(note)
    rng = random.Random(42)
    return [
        {**note, "review_label": ""}
        for _, items in sorted(groups.items())
        for note in rng.sample(items, min(per_category, len(items)))
    ]


def evaluate_labels(path, rows):
    predictions = {row["ticket_id"]: row for row in rows}
    reviewed = []
    seen = set()
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if not {"ticket_id", "input_sha256", "review_label"}.issubset(reader.fieldnames or ()):
            raise ValueError("The review file needs ticket_id, input_sha256 and review_label.")
        for row in reader:
            gold = row["review_label"].strip().lower()
            if not gold:
                continue
            record = predictions.get(row["ticket_id"])
            digest = row["input_sha256"]
            if gold not in LABELS or record is None or record["input_sha256"] != digest or digest in seen:
                raise ValueError("Review labels must match unique, unchanged note texts and use the defined labels.")
            seen.add(digest)
            reviewed.append((gold, record["sentiment"]))
    if not reviewed:
        raise ValueError("Fill at least one review_label before evaluating.")

    labeled = sum(predicted != "unknown" for _, predicted in reviewed)
    correct = sum(gold == predicted != "unknown" for gold, predicted in reviewed)
    metrics = {}
    for label in POLARITIES:
        support = sum(gold == label for gold, _ in reviewed)
        predicted_count = sum(predicted == label for _, predicted in reviewed)
        matched = sum(gold == predicted == label for gold, predicted in reviewed)
        metrics[label] = {
            "support": support,
            "precision": matched / predicted_count if predicted_count else None,
            "recall": matched / support if support else None,
            "f1": 2 * matched / (support + predicted_count) if support else None,
        }
    f1 = [metric["f1"] for metric in metrics.values()]
    return {
        "reviewed": len(reviewed),
        "scored": labeled,
        "coverage": labeled / len(reviewed),
        "accuracy_among_scored": correct / labeled if labeled else None,
        "macro_f1": sum(f1) / len(f1) if all(value is not None for value in f1) else None,
        "per_label": metrics,
        "scope": "Agreement with supplied reviewer labels. Verify reviewer provenance before treating this as validated accuracy.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=existing_analysis_output("formosa"), help="Completed output from run.py")
    parser.add_argument("--models-dir", type=Path, default=WORK_DIR / "models", help="Parent folder of both pinned local exports")
    parser.add_argument("--output", type=Path, help="Write all sentiment files here instead of the default AI_Output/ and Output/ folders")
    parser.add_argument("--min-score", type=float, default=0.8)
    parser.add_argument("--prepare-review", type=int, metavar="NOTES_PER_CATEGORY", help="Write a blind review sample without running inference")
    parser.add_argument("--labels", type=Path, help="Completed private review CSV for evaluation")
    args = parser.parse_args()
    predictions_dir = args.output or AI_OUTPUT_DIR / "sentiment"
    args.output = args.output or OUTPUT_DIR / "formosa-sentiment"
    if not math.isfinite(args.min_score) or not 0.5 <= args.min_score <= 1:
        parser.error("--min-score must be between 0.5 and 1.")
    if args.output.resolve() == args.run_dir.resolve():
        parser.error("Choose a separate output folder for sentiment.")
    try:
        notes, digest = read_notes(args.run_dir / "clean/support_tickets.csv")
        if args.prepare_review is not None:
            if args.prepare_review < 1 or args.labels:
                raise ValueError("Supply a positive review sample size without --labels.")
            sample = args.output / "review_sample.csv"
            if sample.exists():
                raise ValueError(f"Review sample already exists at {sample}. Choose a fresh output folder.")
            csv_write(sample, make_review_sample(notes, args.prepare_review))
            print(f"Private review sample written to {sample}")
            return

        workspace = json.loads((args.run_dir / "workspace.json").read_text())
        analysis = workspace.get("analysis", {})
        if workspace.get("mode") != "analysis" or workspace.get("schemaVersion") != 2 or analysis.get("notesTotal") != len(notes):
            raise ValueError("Clean notes and workspace.json must come from the same completed run.")
        texts = list(dict.fromkeys(note["free_text_note"] for note in notes if note["free_text_note"]))
        direct = score_unique_notes(texts, args.models_dir, DIRECT_EXPORT) if texts else {}
        context = score_unique_notes(texts, args.models_dir, CONTEXT_EXPORT, HYPOTHESES) if texts else {}
        rows = classify_notes(notes, direct, context, args.min_score)
        evaluation = evaluate_labels(args.labels, rows) if args.labels else None
        summary = {
            "model": "CardiffNLP RoBERTa + ModernBERT",
            "revision": "f3ec4d0 + d421c45",
            "minimumScore": args.min_score,
            "cleanNotesSha256": digest,
            **breakdown(rows),
            "byMonth": group_breakdown(rows, "date", "month", lambda value: value[:7]),
            "byCategory": group_breakdown(rows, "category", "category", lambda value: value),
        }
        analysis["sentiment"] = summary
        args.output.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=args.output) as staging:
            folder = Path(staging)
            fields = [
                "ticket_id", "input_sha256", "date", "category", "sentiment",
                "direct_label", "direct_score", "context_label", "context_score",
                "context_runner_up", "review_reason",
            ]
            csv_write(folder / "sentiment_predictions.csv", rows, fields)
            csv_write(folder / "sentiment_review_queue.csv", [row for row in rows if row["review_reason"]], fields)
            json_write(folder / "sentiment_summary.json", summary)
            json_write(folder / "sentiment_evaluation.json", evaluation)
            json_write(folder / "workspace.json", workspace)
            predictions_dir.mkdir(parents=True, exist_ok=True)
            (folder / "sentiment_predictions.csv").replace(predictions_dir / "sentiment_predictions.csv")
            for name in ("sentiment_review_queue.csv", "sentiment_summary.json", "sentiment_evaluation.json", "workspace.json"):
                (folder / name).replace(args.output / name)
        print(json.dumps({**breakdown(rows), "unique_texts_scored": len(texts), "evaluation": evaluation}, indent=2))
    except (ImportError, OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
