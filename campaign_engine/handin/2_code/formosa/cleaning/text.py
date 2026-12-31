"""Text-level tools: trimming, exact dedupe, key conflicts and ID patterns.

trim_frame(df)                 -> (trimmed df, {column: cells changed}); inner text is never changed
dedupe_exact(df)               -> (df without exact duplicate rows, rows removed); keeps the first copy
resolve_key_conflicts(df, key) -> (df with one row per key, the rows set aside); most complete row survives
id_pattern_ok(series, key)     -> boolean Series, True where the value matches the key's pattern
Every function keeps the original index of the surviving rows, so a caller can line them up with the raw rows.
"""
import pandas as pd

from formosa.cleaning.rules import ID_PATTERNS


def trim_frame(df: pd.DataFrame) -> tuple:
    """Strip leading and trailing whitespace from every cell; count the cells that changed, per column."""
    out = df.copy()
    changed = {}
    for col in out.columns:
        values = out[col].to_numpy(dtype=object)
        stripped = [v.strip() if isinstance(v, str) else v for v in values]
        n = sum(1 for a, b in zip(values, stripped) if a != b)
        if n:
            changed[col] = n
        out[col] = pd.Series(stripped, index=out.index, dtype=out[col].dtype)
    return out, changed


def dedupe_exact(df: pd.DataFrame) -> tuple:
    """Drop rows that equal an earlier row in every column. Returns (df, rows removed)."""
    keep = ~df.duplicated(keep="first")
    return df[keep], int((~keep).sum())


def completeness(df: pd.DataFrame) -> pd.Series:
    """Number of non-blank cells per row (text frames: blank is '')."""
    return (df.astype(str) != "").sum(axis=1)


def resolve_key_conflicts(df: pd.DataFrame, key: str) -> tuple:
    """Rows that share `key` but differ: keep the most complete row (ties: the first in file order).

    Returns (survivors, set_aside). set_aside carries the rejected rows with a `reason` column.
    """
    dup_mask = df.duplicated(subset=[key], keep=False)
    if not dup_mask.any():
        return df, df.iloc[0:0].assign(reason=pd.Series(dtype=str))
    scored = df.assign(_complete=completeness(df), _order=range(len(df)))
    scored = scored.sort_values([key, "_complete", "_order"], ascending=[True, False, True], kind="mergesort")
    winner = ~scored.duplicated(subset=[key], keep="first")
    survivors = scored[winner].sort_values("_order", kind="mergesort").drop(columns=["_complete", "_order"])
    set_aside = scored[~winner].sort_values("_order", kind="mergesort").drop(columns=["_complete", "_order"])
    set_aside = set_aside.assign(reason="%s already used with different content" % key)
    return survivors, set_aside


def id_pattern_ok(series: pd.Series, key: str) -> pd.Series:
    """True where the value matches the ID pattern of `key` (sub_id, ticket_id, campaign_id, contact_id)."""
    return series.str.fullmatch(ID_PATTERNS[key].pattern).fillna(False).astype(bool)
