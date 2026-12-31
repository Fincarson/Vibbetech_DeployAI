"""Label mapping: raw spellings to clean values through an explicit mapping; unexpected values are kept and
flagged, never invented and never a crash.

map_labels(series, column) -> (clean Series, unexpected boolean Series, mapping dict)
    The mapping is built from the allowed set of `column` (rules.ALLOWED): every spelling that equals an
    allowed value after trimming maps to that value. A blank stays blank. Anything else is kept as given
    and marked unexpected, so the caller can count it, warn and carry on.
"""
import pandas as pd

from formosa.cleaning.rules import ALLOWED


def build_mapping(series: pd.Series, allowed) -> dict:
    """{raw spelling: clean value} for every spelling seen that trims to an allowed value."""
    mapping = {}
    for raw in pd.unique(series.fillna("").astype(str)):
        trimmed = raw.strip()
        if trimmed in allowed:
            mapping[raw] = trimmed
    return mapping


def map_labels(series: pd.Series, column: str) -> tuple:
    allowed = ALLOWED[column]
    text = series.fillna("").astype(str)
    mapping = build_mapping(text, allowed)
    clean = text.map(lambda v: mapping.get(v, v.strip()))
    unexpected = (clean != "") & ~clean.isin(allowed)
    return clean, unexpected.astype(bool), mapping
