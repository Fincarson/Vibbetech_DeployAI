"""Environment and input checks: Python version, package versions, data files, raw checksums, AI folder.

check(paths, config, logger) returns an EnvReport and raises InputError when a data file is missing.
Everything else is a warning the report lists; the run carries on.
"""
import platform
import sys
from dataclasses import dataclass, field
from importlib import metadata

from formosa.core.errors import EnvironmentProblem
from formosa.core.hashing import iter_data_files, sha256_file
from formosa.core.io import read_checksums
from formosa.manifest import pinned_names
from formosa.paths import RAW_CSV_FILES, SAMPLE_MESSAGES_DIR

MIN_PYTHON = (3, 12)


@dataclass
class EnvReport:
    python_version: str
    python_in_tested_range: bool
    tested_python: list
    platform: str
    package_mismatches: list = field(default_factory=list)
    data_files: int = 0
    sample_messages: int = 0
    checksums_checked: int = 0
    checksum_mismatches: list = field(default_factory=list)
    input_hashes: dict = field(default_factory=dict)
    ai_dir_status: str = "not found"
    warnings: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "python_version": self.python_version, "python_in_tested_range": self.python_in_tested_range,
            "tested_python": list(self.tested_python), "platform": self.platform,
            "package_mismatches": list(self.package_mismatches), "data_files": self.data_files,
            "sample_messages": self.sample_messages, "checksums_checked": self.checksums_checked,
            "checksum_mismatches": list(self.checksum_mismatches), "ai_dir_status": self.ai_dir_status,
            "warnings": list(self.warnings),
        }

    def summary(self) -> str:
        if self.checksums_checked == 0:
            sums = "no checksum file"
        elif self.checksum_mismatches:
            sums = "%d checksums differ" % len(self.checksum_mismatches)
        else:
            sums = "checksums match"
        return "ok (%d data files, %d sample messages, %s)" % (self.data_files, self.sample_messages, sums)


def python_version_text() -> str:
    return "%d.%d.%d" % sys.version_info[:3]


def check(paths, config, logger) -> EnvReport:
    """Run every check. Raises InputError (missing data) or EnvironmentProblem (Python too old)."""
    tested = [str(v) for v in config["run"]["tested_python"]]
    major_minor = "%d.%d" % sys.version_info[:2]
    report = EnvReport(python_version=python_version_text(), python_in_tested_range=major_minor in tested,
                       tested_python=tested, platform="%s %s" % (platform.system(), platform.machine()))
    if sys.version_info[:2] < MIN_PYTHON:
        raise EnvironmentProblem("This needs Python %s to %s; you have %s. Install Python 3.14 from python.org "
                                 "and run again." % (tested[0], tested[-1], report.python_version))
    if not report.python_in_tested_range:
        report.warnings.append("Python %s is outside the tested range %s to %s; the run continues, but results "
                               "were only checked on the tested versions." % (major_minor, tested[0], tested[-1]))

    for name, pinned in pinned_names(paths.requirements_file).items():
        try:
            installed = metadata.version(name)
        except metadata.PackageNotFoundError:
            installed = "missing"
        if installed != pinned:
            report.package_mismatches.append("%s: pinned %s, installed %s" % (name, pinned, installed))
    if report.package_mismatches:
        report.warnings.append("Installed packages differ from requirements.txt (%s). Results may differ slightly; "
                               "install with: python -m pip install -r requirements.txt"
                               % "; ".join(report.package_mismatches))

    paths.require_data()
    report.data_files = len(RAW_CSV_FILES)
    report.input_hashes = {rel: sha256_file(p) for rel, p in iter_data_files(paths.data_dir)}
    report.sample_messages = sum(1 for rel in report.input_hashes if rel.startswith(SAMPLE_MESSAGES_DIR + "/"))

    if paths.checksums_file.is_file():
        expected = read_checksums(paths.checksums_file)
        report.checksums_checked = len(expected)
        for rel, (_, sha) in expected.items():
            found = report.input_hashes.get(rel)
            if found is None:
                report.checksum_mismatches.append(rel + " (missing)")
            elif found != sha:
                report.checksum_mismatches.append(rel + " (content differs)")
        if report.checksum_mismatches:
            report.warnings.append("These raw files differ from the copy we shipped: %s. The run continues, but "
                                   "results may differ from ours." % ", ".join(report.checksum_mismatches))
    else:
        report.warnings.append("data/raw_checksums.csv not found, so the raw files were not checked against ours.")

    if paths.ai_dir.is_dir():
        report.ai_dir_status = "found"
    else:
        report.ai_dir_status = "not found"
        report.warnings.append("The saved AI outputs folder was not found (%s); nothing needs it yet."
                               % paths.describe(paths.ai_dir, paths.ai_arg))

    for w in report.warnings:
        logger.warning("Warning: %s", w)
    return report
