"""Compare a finished run with a reference folder (normally 4_outputs) and write verify_report.txt.

Headline numbers: every reference number must exist in the run and agree within its tolerance; a number
only in the run is a difference too. Data files: those listed in the reference run_manifest.json must exist
in the run with the same row count, and the run must list no extra data files (manifests are compared, never
folder listings, so stray OS files never count). A changed SHA-256 with the same row count is a warning;
input hashes that differ between the manifests are a warning.
"""
import json
from dataclasses import dataclass, field
from pathlib import Path

from formosa.core.errors import InputError
from formosa.core.io import write_text
from formosa.core.hashing import sha256_file
from formosa.headline import values_agree

NOTHING_TO_COMPARE = ("No 4_outputs folder with our results next to 2_code, so there is nothing to compare with. "
                      "If you downloaded only 2_code, download the whole folder, or compare with: "
                      "python run.py verify <run folder> --against <folder>.")
REPRODUCE_NOTE = "A match proves the run reproduces our results, not that the analysis is right."


@dataclass
class VerifyResult:
    status: str  # MATCH, DIFFERENT or NOTHING_TO_COMPARE
    exit_code: int
    against: str
    summary: str
    short: str = ""
    differences: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    numbers_total: int = 0
    numbers_agree: int = 0
    files_total: int = 0
    files_agree: int = 0
    new_notes: bool = False
    report_path: str | None = None

    def to_dict(self) -> dict:
        return {
            "status": self.status, "exit_code": self.exit_code, "against": self.against, "summary": self.summary,
            "short": self.short, "differences": list(self.differences), "warnings": list(self.warnings),
            "numbers_total": self.numbers_total, "numbers_agree": self.numbers_agree,
            "files_total": self.files_total, "files_agree": self.files_agree, "new_notes": self.new_notes,
            "report_path": self.report_path,
        }


def _load_json(path: Path) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _data_outputs(manifest: dict) -> dict:
    return {name: rec for name, rec in manifest.get("outputs", {}).items() if rec.get("kind") == "data"}


def verify_run(run_dir, against_dir, paths) -> VerifyResult:
    """Compare `run_dir` with `against_dir`. Raises InputError when the run folder is not a finished run."""
    run_dir = Path(run_dir).resolve()
    against_dir = Path(against_dir).resolve()
    run_numbers_path = run_dir / "headline_numbers.json"
    run_manifest_path = run_dir / "run_manifest.json"
    if not run_numbers_path.is_file() or not run_manifest_path.is_file():
        raise InputError("%s is not a finished run folder: it needs headline_numbers.json and run_manifest.json. "
                         "Give the folder a rebuild printed as 'Outputs written to'." % paths.rel(run_dir))
    against_name = paths.rel(against_dir)
    run_manifest = _load_json(run_manifest_path)
    new_notes = bool((run_manifest.get("arguments") or {}).get("new_notes"))

    if not against_dir.is_dir() or not (against_dir / "headline_numbers.json").is_file():
        result = VerifyResult(status="NOTHING_TO_COMPARE", exit_code=0, against=against_name,
                              summary=NOTHING_TO_COMPARE, short="nothing to compare with", new_notes=new_notes)
        result.report_path = paths.rel(_write_report(run_dir, result))
        return result

    ref_numbers = _load_json(against_dir / "headline_numbers.json").get("numbers", {})
    run_numbers = _load_json(run_numbers_path).get("numbers", {})
    result = VerifyResult(status="MATCH", exit_code=0, against=against_name, summary="", new_notes=new_notes)

    for key in sorted(ref_numbers):
        ref = ref_numbers[key]
        result.numbers_total += 1
        if key not in run_numbers:
            result.differences.append("%s: reference %r, run: missing (tolerance %s)"
                                      % (key, ref["value"], _tol(ref)))
            continue
        run_value = run_numbers[key]["value"]
        if values_agree(ref["value"], run_value, ref.get("tolerance", {"type": "exact"})):
            result.numbers_agree += 1
        else:
            result.differences.append("%s: reference %r, run %r (tolerance %s)" % (key, ref["value"], run_value, _tol(ref)))
    for key in sorted(set(run_numbers) - set(ref_numbers)):
        result.differences.append("%s: reference: missing, run %r (number only in the run)" % (key, run_numbers[key]["value"]))

    against_manifest_path = against_dir / "run_manifest.json"
    if against_manifest_path.is_file():
        ref_manifest = _load_json(against_manifest_path)
        ref_files = _data_outputs(ref_manifest)
        run_files = _data_outputs(run_manifest)
        for name in sorted(ref_files):
            result.files_total += 1
            ref_rec = ref_files[name]
            if Path(name).name != name or not (against_dir / name).is_file():
                result.differences.append("%s: reference file is missing or its path is unsafe" % name)
                continue
            if name not in run_files or not (run_dir / name).is_file():
                result.differences.append("%s: reference lists it, run: missing" % name)
                continue
            run_rec = run_files[name]
            if sha256_file(run_dir / name) != run_rec.get("sha256"):
                result.differences.append("%s: run file differs from its manifest" % name)
                continue
            if sha256_file(against_dir / name) != ref_rec.get("sha256"):
                result.differences.append("%s: reference file differs from its manifest" % name)
                continue
            if ref_rec.get("rows") != run_rec.get("rows"):
                result.differences.append("%s: reference %s rows, run %s rows" % (name, ref_rec.get("rows"), run_rec.get("rows")))
                continue
            result.files_agree += 1
            if ref_rec.get("sha256") != run_rec.get("sha256"):
                result.warnings.append("%s: same row count but the content differs (SHA-256 changed)" % name)
        for name in sorted(set(run_files) - set(ref_files)):
            result.differences.append("%s: data output only in the run" % name)
        ref_inputs = ref_manifest.get("inputs", {})
        run_inputs = run_manifest.get("inputs", {})
        for name in sorted(set(ref_inputs) | set(run_inputs)):
            if ref_inputs.get(name) != run_inputs.get(name):
                result.warnings.append("input %s differs between the two runs (%s)" % (
                    name, "missing in one run" if name not in ref_inputs or name not in run_inputs else "SHA-256 changed"))
    else:
        result.warnings.append("%s has no run_manifest.json, so data files were not compared" % against_name)

    counts = "%d of %d headline numbers and %d of %d data files agree with %s" % (
        result.numbers_agree, result.numbers_total, result.files_agree, result.files_total, against_name)
    if result.differences:
        result.status = "DIFFERENT"
        n_numbers = sum(1 for d in result.differences if not d.endswith("rows") and "data output" not in d and "lists it" not in d)
        result.short = "DIFFERENT (%d of %d numbers differ)" % (n_numbers, result.numbers_total) if n_numbers else \
            "DIFFERENT (%d file differences)" % len(result.differences)
        result.summary = "DIFFERENT: %d differences; first: %s" % (len(result.differences), result.differences[0])
        if new_notes:
            result.exit_code = 0
            result.summary += ". Differences are expected: this run used a new notes file, so its numbers include the new notes."
        else:
            result.exit_code = 1
            result.summary += ". %s" % counts
    else:
        result.short = "MATCH (%d of %d headline numbers, %d of %d data files)" % (
            result.numbers_agree, result.numbers_total, result.files_agree, result.files_total)
        result.summary = "MATCH: " + counts
    result.report_path = paths.rel(_write_report(run_dir, result))
    return result


def _tol(entry: dict) -> str:
    tol = entry.get("tolerance", {"type": "exact"})
    return tol["type"] if "value" not in tol else "%s %s" % (tol["type"], tol["value"])


def _write_report(run_dir: Path, result: VerifyResult) -> Path:
    lines = ["Verify report", "Compared with: " + result.against, ""]
    if result.differences:
        lines.append("Differences:")
        lines.extend("  " + d for d in result.differences)
        lines.append("")
    if result.warnings:
        lines.append("Warnings:")
        lines.extend("  " + w for w in result.warnings)
        lines.append("")
    lines.append(result.summary)
    lines.append(REPRODUCE_NOTE)
    return write_text("\n".join(lines) + "\n", run_dir / "verify_report.txt")
