#!/usr/bin/env python3
"""Run Vincent's pinned cleaner, then the website's offline aggregate analysis.

No API calls, model downloads, or raw-data uploads. Only workspace.json is for
the browser. SQLite, prepared inputs and row-level exports stay in work/.
"""
import argparse
import csv
import hashlib
import json
import math
import os
import re
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

import run as analysis
from case_paths import OUTPUT_DIR, REPO_ROOT, WORK_DIR, add_case_arguments, resolve_case_data, saved_notes_path

SOURCE_COMMIT = "53e6833966a5229fe9d57e0ad8de87df1bb463f4"
DOCUMENTS = ("FACT_SHEET.md", "DATA_SHEET.md", "brand_guidelines.md")


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect_input(name, path, cleaner):
    """Validate before pandas coercion; diagnostics never include customer values."""
    derived = {
        "subscribers": {"profile_incomplete", "is_postpaid", "excluded_from_pilot_plan", "unlimited_data"},
        "support_tickets": {"note_review_status"},
        "campaign_contacts": {"subscriber_in_2026_sample", "conversion_lag_days"},
    }
    expected = set(cleaner.TABLE_COLUMNS[name]) - derived.get(name, set())
    flags = {"churn_flag", "delivered", "opened", "clicked", "converted", "offer_redeemed"}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = reader.fieldnames or []
        if len(columns) != len(set(columns)) or set(columns) != expected:
            raise ValueError(f"{name}: unsupported columns; use the original case schema")
        count = 0
        for row in reader:
            count += 1
            if None in row or any(v is None for v in row.values()):
                raise ValueError(f"{name}: malformed CSV row")
            domains = {
                "plan_type": {"prepaid", "postpaid_basic", "postpaid_premium", "family", "business"},
                "channel_type": {"owned", "paid"},
                "group": {"treatment", "holdout"},
            }
            for field, allowed in domains.items():
                if field in row and row[field].strip() not in allowed:
                    raise ValueError(f"{name}.{field}: unsupported category")
            if name == "campaigns" and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", row["month"].strip()):
                raise ValueError("campaigns.month: expected an ISO year-month")
            for field in cleaner.NUMERIC_FIELDS[name]:
                value = row[field].strip()
                if not value:
                    continue
                try:
                    number = float(value)
                except ValueError:
                    raise ValueError(f"{name}.{field}: invalid number") from None
                if not math.isfinite(number) or number < 0 or not number.is_integer() or number > 2**53 - 1:
                    raise ValueError(f"{name}.{field}: expected a finite nonnegative safe integer")
                if field in flags and number not in (0, 1):
                    raise ValueError(f"{name}.{field}: expected a binary flag")
                if field == "holdout_pct" and number > 100:
                    raise ValueError("campaigns.holdout_pct: expected a percentage from 0 to 100")
    return {"file": f"{name}.csv", "raw_rows": count, "columns": columns, "sha256": fingerprint(path)}


def build_workspace(data, output, ai_notes=None, new_notes=None):
    # Lazy import keeps the independent stdlib pipeline available without pandas.
    from backend.vincent import clean as cleaner

    data, output = Path(data).resolve(), Path(output).resolve()
    private_roots = (OUTPUT_DIR.resolve(), WORK_DIR.resolve())
    if not any(output != root and output.is_relative_to(root) for root in private_roots):
        raise ValueError("Processor output must be a subfolder of this checkout's ignored Output/ or work/ directory")
    if data == output or data.is_relative_to(output) or output.is_relative_to(data):
        raise ValueError("Input and output folders must not overlap")
    if output.exists() and not (output / "processor_manifest.json").is_file():
        raise ValueError("Existing output is not a processor run; choose a new Output/ subfolder")
    output.parent.mkdir(parents=True, exist_ok=True)
    lock = output.with_name(output.name + ".lock")
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError("Another processor run holds this output lock; choose another output folder") from None
    try:
        return _build(data, output, ai_notes, new_notes, cleaner)
    finally:
        lock.rmdir()


def _build(data, output, ai_notes, new_notes, cleaner):
    sources = {name: cleaner.locate_raw(data, name) for name in cleaner.FILE_STEMS}
    inventory = [inspect_input(name, path, cleaner) for name, path in sources.items()]
    docs = {name: data / name for name in DOCUMENTS}
    if not all(p.is_file() for p in docs.values()):
        raise ValueError("The original three case documents are required")
    tracked = list(sources.values()) + list(docs.values())
    if new_notes:
        new_notes = Path(new_notes).resolve()
        if new_notes.is_relative_to(output):
            raise ValueError("New notes must be outside the output folder")
        extra = inspect_input("support_tickets", new_notes, cleaner)
        tracked.append(new_notes)
        for item in inventory:
            if item["file"] == "support_tickets.csv":
                item["raw_rows"] += extra["raw_rows"]
    ai_notes_path = Path(ai_notes).resolve() if ai_notes else saved_notes_path(output).resolve()
    has_saved_notes = ai_notes_path.is_file()
    if ai_notes or has_saved_notes:
        if ai_notes_path.is_relative_to(output):
            raise ValueError("Saved interpretations must be outside the output folder")
        tracked.append(ai_notes_path)
    before = {p: fingerprint(p) for p in tracked}
    with tempfile.TemporaryDirectory(prefix=".processor-", dir=output.parent) as temporary:
        stage = Path(temporary)
        cleaned = cleaner.run_clean(data, stage / "cleaner", new_notes)
        # Cost/channel/date mismatches remain visible audit observations, not
        # invented corrections. The analysis layer applies its own eligibility
        # and complete-window checks; successful cleaning is not evidence approval.
        prepared = stage / "inputs"
        prepared.mkdir()
        for item in inventory:
            name = item["file"][:-4]
            frame = cleaned["tables"][name]
            item["clean_rows"] = len(frame)
            frame[item["columns"]].to_csv(prepared / item["file"], index=False, na_rep="")
        for name, path in docs.items():
            shutil.copyfile(path, prepared / name)
        # The cleaner rejects conflicting ticket IDs, including revised notes.
        # It never invokes the separate regex classifier in the website repo.
        analysis.run(SimpleNamespace(data=prepared, output=stage / "analysis", ai_notes=ai_notes_path, new_notes=None))
        snapshot_path = stage / "analysis" / "workspace.json"
        snapshot = json.loads(snapshot_path.read_text())
        audit = cleaned["audit"]
        processor = {
            "name": "Vincent Samuel cleaner",
            "sourceCommit": SOURCE_COMMIT,
            "status": "cleaning_verified",
            "inputHashesVerified": True,
            "databaseIntegrity": "ok",
            "tables": {name: cleaned["counts"][name] for name in cleaner.FILE_STEMS},
            "auditChecks": len(audit),
            "checksWithFindings": sum(r["affected"] > 0 for r in audit),
        }
        snapshot["analysis"]["processor"] = processor
        snapshot["analysis"]["inventory"] = inventory
        snapshot["analysis"]["limitations"].append(
            "Vincent's cleaner verifies storage and input integrity, not recommendation effectiveness. "
            "Its audit findings require review; analytical estimates use the existing website pipeline."
        )
        snapshot["provenance"]["description"] = (
            "Private case records processed locally by Vincent Samuel's pinned cleaner and the website analysis pipeline. "
            "Cleaning verified; recommendations still require review. No records uploaded."
        )
        if has_saved_notes != ai_notes_path.is_file() or before != {p: fingerprint(p) for p in tracked}:
            raise ValueError("Inputs changed during processing; previous output preserved")
        analysis.json_write(snapshot_path, snapshot)
        analysis.json_write(stage / "analysis" / "analysis_summary.json", snapshot["analysis"])
        analysis.json_write(stage / "analysis" / "inventory.json", inventory)
        analysis.json_write(stage / "processor_manifest.json", {
            "processor": processor, "sources": inventory,
            "documents": {name: before[path] for name, path in docs.items()},
            "newNotesSha256": before.get(new_notes), "savedInterpretationsSha256": before.get(ai_notes_path),
        })
        # Publish only after all validation passes. Keep the old run on failure.
        backup = stage / "previous"
        published = stage / "result"
        published.mkdir()
        for name in ("cleaner", "analysis", "processor_manifest.json"):
            shutil.move(str(stage / name), published / name)
        shutil.copyfile(published / "analysis" / "workspace.json", published / "workspace.json")
        if output.exists():
            os.replace(output, backup)
        try:
            os.replace(published, output)
        except BaseException:
            if backup.exists():
                os.replace(backup, output)
            raise
        return snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_case_arguments(parser)
    parser.add_argument("--output", type=Path, default=OUTPUT_DIR / "processor")
    parser.add_argument("--ai-notes", type=Path, help="Website-format saved interpretations; unmatched notes stay unknown")
    parser.add_argument("--new-notes", type=Path, help="Same-column new notes; conflicting IDs stop for reconciliation")
    args = parser.parse_args()
    try:
        build_workspace(resolve_case_data(args.data, args.foundation), args.output, args.ai_notes, args.new_notes)
    except ImportError as exc:
        raise SystemExit("Install requirements-processor.txt in a virtual environment first") from exc
    except (ValueError, FileNotFoundError) as exc:
        raise SystemExit(f"Processor stopped: {exc}") from None
    print(f"Open {args.output.resolve() / 'workspace.json'} in Data & models.")


if __name__ == "__main__":
    main()
