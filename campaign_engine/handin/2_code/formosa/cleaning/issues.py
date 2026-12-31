"""IssueRegister: one row per data problem, with its count, handling, source and guarding check.

Columns: issue_id, table, columns, what_is_wrong, kind, rows_affected, handling, rule_source, what_it_changes,
guarded_by, subtle.
kind: unclean (badly formatted, fixed by a rule), unreliable (well formatted but cannot be trusted, flagged),
by_design (looks odd but is documented, kept), missing (not in the data at all), checked_ok (tested for and
not found). handling: fix, drop, flag, keep. what_it_changes names the later figure a problem would distort
if left alone (blank for checked_ok). subtle is True for problems most teams miss.
"""
from dataclasses import dataclass, field

import pandas as pd

ISSUE_COLUMNS = ["issue_id", "table", "columns", "what_is_wrong", "kind", "rows_affected", "handling",
                 "rule_source", "what_it_changes", "guarded_by", "subtle"]
KINDS = ("unclean", "unreliable", "by_design", "missing", "checked_ok")
HANDLINGS = ("fix", "drop", "flag", "keep")


@dataclass
class IssueRegister:
    rows: list = field(default_factory=list)

    def add(self, issue_id, table, columns, what_is_wrong, kind, rows_affected, handling, rule_source,
            what_it_changes="", guarded_by="", subtle=False):
        if kind not in KINDS:
            raise ValueError("issue kind must be one of %s, not %r" % (KINDS, kind))
        if handling not in HANDLINGS:
            raise ValueError("issue handling must be one of %s, not %r" % (HANDLINGS, handling))
        if any(r["issue_id"] == issue_id for r in self.rows):
            raise ValueError("issue %s was added twice" % issue_id)
        self.rows.append({
            "issue_id": issue_id, "table": table, "columns": columns, "what_is_wrong": what_is_wrong,
            "kind": kind, "rows_affected": int(rows_affected), "handling": handling, "rule_source": rule_source,
            "what_it_changes": what_it_changes, "guarded_by": guarded_by, "subtle": bool(subtle),
        })

    def __len__(self):
        return len(self.rows)

    def to_frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.rows, columns=ISSUE_COLUMNS)
