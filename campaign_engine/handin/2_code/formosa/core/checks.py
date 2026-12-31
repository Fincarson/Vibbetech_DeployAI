"""Checks that fail loudly and show the offending rows, plus the one audited merge every join goes through.

audited_merge records left rows, right rows, matched, left only, right only and result rows in an AuditLog.
"""
import pandas as pd

from formosa.core.errors import InvariantError

SHOW_ROWS = 10


def _show(df: pd.DataFrame) -> str:
    return df.head(SHOW_ROWS).to_string()


def assert_unique(df: pd.DataFrame, cols, name: str) -> None:
    """Raise InvariantError (showing up to 10 duplicated rows) unless `cols` identify every row of `df`."""
    cols = [cols] if isinstance(cols, str) else list(cols)
    dup = df[df.duplicated(subset=cols, keep=False)]
    if len(dup):
        raise InvariantError("%s: %d rows share a key in %s. First rows:\n%s"
                             % (name, len(dup), cols, _show(dup.sort_values(cols))))


def assert_row_count(df: pd.DataFrame, expected: int, name: str) -> None:
    """Raise InvariantError unless `df` has exactly `expected` rows."""
    if len(df) != expected:
        raise InvariantError("%s: expected %d rows, found %d. First rows:\n%s" % (name, expected, len(df), _show(df)))


def check_columns(df: pd.DataFrame, expected, name: str) -> dict:
    """Return {'missing': [...], 'extra': [...]} comparing df.columns with `expected` (order ignored)."""
    have = list(df.columns)
    return {"missing": [c for c in expected if c not in have], "extra": [c for c in have if c not in expected]}


def audited_merge(left, right, on, how, validate, name, audit, allow_null_keys=False,
                  expect_left_only=None, expect_right_only=None) -> pd.DataFrame:
    """Merge with pandas' validate= and indicator=True, record the counts, and refuse the usual traps.

    Refuses null keys unless `allow_null_keys` (pandas matches nulls to each other, unlike SQL) and refuses
    key dtype mismatches. `expect_left_only` / `expect_right_only`, when given, must equal the counts found.
    Returns the merged frame without the indicator column.
    """
    on = [on] if isinstance(on, str) else list(on)
    for side, df in (("left", left), ("right", right)):
        missing = [c for c in on if c not in df.columns]
        if missing:
            raise InvariantError("%s: %s frame lacks key columns %s" % (name, side, missing))
        if not allow_null_keys:
            nulls = df[df[on].isna().any(axis=1)]
            if len(nulls):
                raise InvariantError("%s: %d %s rows have a null key in %s. First rows:\n%s"
                                     % (name, len(nulls), side, on, _show(nulls)))
    for c in on:
        if left[c].dtype != right[c].dtype:
            raise InvariantError("%s: key %s has dtype %s on the left and %s on the right"
                                 % (name, c, left[c].dtype, right[c].dtype))
    if "_merge" in left.columns or "_merge" in right.columns:
        raise InvariantError("%s: a frame already has a _merge column" % name)
    merged = pd.merge(left, right, on=on, how=how, validate=validate, indicator=True)
    counts = merged["_merge"].value_counts()
    matched = int(counts.get("both", 0))
    left_only = int(counts.get("left_only", 0))
    right_only = int(counts.get("right_only", 0))
    audit.record(table=name, step="merge", rule="%s on %s (%s)" % (how, ",".join(on), validate),
                 source="check we ran", rows_before=len(left), rows_after=len(merged), action="merge",
                 note="left=%d right=%d matched=%d left_only=%d right_only=%d"
                      % (len(left), len(right), matched, left_only, right_only))
    if expect_left_only is not None and left_only != expect_left_only:
        raise InvariantError("%s: expected %d left-only rows, found %d. First rows:\n%s"
                             % (name, expect_left_only, left_only, _show(merged[merged["_merge"] == "left_only"])))
    if expect_right_only is not None and right_only != expect_right_only:
        raise InvariantError("%s: expected %d right-only rows, found %d. First rows:\n%s"
                             % (name, expect_right_only, right_only, _show(merged[merged["_merge"] == "right_only"])))
    return merged.drop(columns="_merge")
