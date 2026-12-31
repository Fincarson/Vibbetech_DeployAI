"""AuditLog: one record per cleaning step or merge, with counts before and after.

to_frame() columns: part, step_no, table, step, rule, source, action, rows_before, rows_after, rows_removed,
cells_changed, guarded_by, note. step_no is the order the steps ran in (1, 2, 3, ...), never a sort by name.
action is one of fix, drop, flag, check, merge, convert. guarded_by names the test or runtime check that stops
the problem coming back. part is the report part of the stage that recorded the step (0 for setup).
"""
from dataclasses import dataclass, field

import pandas as pd

COLUMNS = ["part", "step_no", "table", "step", "rule", "source", "action", "rows_before", "rows_after",
           "rows_removed", "cells_changed", "guarded_by", "note"]
ACTIONS = ("fix", "drop", "flag", "check", "merge", "convert")


@dataclass
class AuditRecord:
    table: str
    step: str
    rule: str
    source: str
    rows_before: int
    rows_after: int
    cells_changed: int | None = None
    note: str = ""
    part: int = 0
    action: str = ""
    guarded_by: str = ""
    step_no: int = 0


@dataclass
class AuditLog:
    """Records kept in the order they were added. `current_part` is stamped on records that give no part."""

    records: list[AuditRecord] = field(default_factory=list)
    current_part: int = 0

    def record(self, table, step, rule, source, rows_before, rows_after, cells_changed=None, note="",
               part=None, action="", guarded_by=""):
        if action and action not in ACTIONS:
            raise ValueError("audit action must be one of %s, not %r" % (ACTIONS, action))
        self.records.append(AuditRecord(
            table, step, rule, source, int(rows_before), int(rows_after),
            None if cells_changed is None else int(cells_changed), note,
            self.current_part if part is None else int(part), action, guarded_by, len(self.records) + 1))

    def __len__(self):
        return len(self.records)

    def parts(self) -> list:
        return sorted({r.part for r in self.records})

    def to_frame(self, part=None) -> pd.DataFrame:
        """All records, or only those of one part, in the order they ran."""
        rows = []
        for r in self.records:
            if part is not None and r.part != part:
                continue
            rows.append({
                "part": r.part, "step_no": r.step_no, "table": r.table, "step": r.step, "rule": r.rule,
                "source": r.source, "action": r.action,
                "rows_before": r.rows_before, "rows_after": r.rows_after,
                "rows_removed": r.rows_before - r.rows_after,
                "cells_changed": "" if r.cells_changed is None else r.cells_changed,
                "guarded_by": r.guarded_by, "note": r.note,
            })
        return pd.DataFrame(rows, columns=COLUMNS)
