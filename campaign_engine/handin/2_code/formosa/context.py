"""RunContext: everything a stage needs, and the one output writer every file goes through.

Holds paths, config, logger, the cleaning and merge audit logs, the headline numbers, in-memory
tables (ctx.tables, DataFrames handed from stage to stage) and the output folder.
The writer adds the part prefix ("00_" for part 0, "02_" for Part 2) from the stage that is running,
requires a sort order for every table, and registers each file (bytes, SHA-256, rows) for the manifest.
"""
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from formosa.core.auditlog import AuditLog
from formosa.core.checks import audited_merge
from formosa.core.errors import InvariantError
from formosa.core.hashing import sha256_file
from formosa.core.io import write_csv, write_json, write_png, write_text, write_xlsx
from formosa.headline import HeadlineNumbers
from formosa.paths import Paths

RUN_FILES = ("headline_numbers.json", "run_manifest.json", "run_log.txt", "verify_report.txt")


@dataclass
class OutputRecord:
    name: str
    kind: str  # "data" or "run"
    stage: str
    bytes: int
    sha256: str
    rows: int | None = None


@dataclass
class RunContext:
    paths: Paths
    config: dict
    logger: object
    out_dir: Path
    new_notes: Path | None = None
    new_notes_skipped: int = 0
    tables: dict = field(default_factory=dict)
    cleaning_log: AuditLog = field(default_factory=AuditLog)
    merge_log: AuditLog = field(default_factory=AuditLog)
    headline: HeadlineNumbers = None
    outputs: list = field(default_factory=list)
    input_hashes: dict = field(default_factory=dict)
    current_stage: str = "setup"
    current_part: int = 0
    tables_source: str = "rebuilt"  # the brief command: "4_outputs" when the tables came from the published run

    def __post_init__(self):
        if self.headline is None:
            self.headline = HeadlineNumbers(default_rel=float(self.config["verify"]["default_float_rel_tol"]))

    # ---------------------------------------------------------------- audit helpers
    def record_step(self, table, step, rule, source, action, rows_before, rows_after, cells_changed=None,
                    guarded_by="", note=""):
        """One cleaning-log row for the running part. action: fix, drop, flag, check, convert."""
        self.cleaning_log.record(table=table, step=step, rule=rule, source=source, rows_before=rows_before,
                                 rows_after=rows_after, cells_changed=cells_changed, note=note,
                                 part=self.current_part, action=action, guarded_by=guarded_by)

    def merge(self, left, right, on, how, validate, name, **kwargs):
        """audited_merge recorded in the merge log under the running part."""
        self.merge_log.current_part = self.current_part
        return audited_merge(left, right, on=on, how=how, validate=validate, name=name, audit=self.merge_log,
                             **kwargs)

    # ---------------------------------------------------------------- prefixes and registration
    def prefix(self) -> str:
        return "%02d_" % self.current_part

    def output_path(self, name: str) -> Path:
        """Path of a data output file for the running stage: <out_dir>/<NN>_<name>."""
        return self.out_dir / (self.prefix() + name)

    def _register(self, path: Path, kind: str, rows=None) -> OutputRecord:
        rec = OutputRecord(name=path.name, kind=kind, stage=self.current_stage, bytes=path.stat().st_size,
                           sha256=sha256_file(path), rows=rows)
        self.outputs = [o for o in self.outputs if o.name != rec.name] + [rec]
        self.logger.debug("wrote %s (%d bytes, sha256 %s)", self.paths.rel(path), rec.bytes, rec.sha256[:12])
        return rec

    # ---------------------------------------------------------------- data outputs (prefixed)
    def write_table(self, name: str, df: pd.DataFrame, sort_by) -> Path:
        """Write a CSV sorted by `sort_by` (required) with the stage's part prefix."""
        sort_by = [sort_by] if isinstance(sort_by, str) else list(sort_by)
        if not sort_by:
            raise InvariantError("write_table(%s) needs a sort order" % name)
        missing = [c for c in sort_by if c not in df.columns]
        if missing:
            raise InvariantError("write_table(%s): sort columns %s are not in the table" % (name, missing))
        ordered = df.sort_values(sort_by, kind="mergesort").reset_index(drop=True)
        path = write_csv(ordered, self.output_path(name + ".csv"))
        self._register(path, "data", rows=len(ordered))
        return path

    def write_png(self, name: str, fig) -> Path:
        path = write_png(fig, self.output_path(name + ".png"))
        self._register(path, "data")
        return path

    def write_xlsx(self, name: str, sheets, recalc_on_open: bool = False) -> Path:
        path = write_xlsx(sheets, self.output_path(name + ".xlsx"), recalc_on_open=recalc_on_open)
        self._register(path, "data")
        return path

    def write_markdown(self, name: str, text: str) -> Path:
        path = write_text(text, self.output_path(name + ".md"))
        self._register(path, "data")
        return path

    def write_data_json(self, name: str, obj) -> Path:
        path = write_json(obj, self.output_path(name + ".json"))
        self._register(path, "data")
        return path

    # ---------------------------------------------------------------- run files (no prefix)
    def write_run_json(self, name: str, obj) -> Path:
        if name not in RUN_FILES:
            raise InvariantError("%s is not one of the run files %s" % (name, RUN_FILES))
        path = write_json(obj, self.out_dir / name)
        if name != "run_manifest.json":
            self._register(path, "run")
        return path

    def files_by_stage(self, stage: str) -> list:
        return [o.name for o in self.outputs if o.stage == stage]
