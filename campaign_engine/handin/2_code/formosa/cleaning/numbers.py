"""Number conversion: text cells ("50.0", "424667", "") to pandas Int64, with the count of cells converted.

to_int64(series) -> (Int64 Series, cells converted, unparseable mask)
    Blank stays <NA>. A value that is not a whole number (text, 1.5) becomes <NA> and is reported in the mask,
    so the caller can flag it; the run never stops on a judge's odd cell.
"""
import pandas as pd


def to_int64(series: pd.Series) -> tuple:
    text = series.fillna("").astype(str).str.strip()
    numeric = pd.to_numeric(text.where(text != "", None), errors="coerce")
    whole = numeric.notna() & (numeric == numeric.round())
    unparseable = (text != "") & ~whole
    values = pd.Series(pd.NA, index=series.index, dtype="Int64")
    values[whole] = numeric[whole].astype("int64")
    converted = int(whole.sum())
    return values, converted, unparseable.astype(bool)


def int_text(series: pd.Series) -> pd.Series:
    """Int64 back to text ('' for <NA>), for value-level comparisons."""
    return series.astype(object).where(series.notna(), "").astype(str).str.replace(r"\.0$", "", regex=True)
