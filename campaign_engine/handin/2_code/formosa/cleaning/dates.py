"""Explicit date parsing. Three fully anchored patterns and nothing else; a value that matches none is unparsed.

parse_dates(series) -> (iso text Series, format Series)
    formats: iso (YYYY-MM-DD), day_month_year (D/M/YYYY, the data sheet rule), chinese (YYYY年M月D日),
    blank, unparsed. An unparsed value (2026/07/03, 31/02/2026, 2026-13-01, words) becomes blank text and
    is flagged by its format name, never guessed.
day_first_evidence(series) -> dict with the counts that show slash dates are day-first.
FORMAT_NAMES lists the format names in a fixed order for tables.
"""
import datetime as dt
import re

import pandas as pd

FORMAT_NAMES = ["iso", "day_month_year", "chinese", "blank", "unparsed"]
ISO = r"(\d{4})-(\d{2})-(\d{2})"
DAY_MONTH_YEAR = r"(\d{1,2})/(\d{1,2})/(\d{4})"
CHINESE = "(\\d{4})年(\\d{1,2})月(\\d{1,2})日"  # the characters for year, month and day


PATTERNS = (("iso", re.compile(ISO), (0, 1, 2)), ("day_month_year", re.compile(DAY_MONTH_YEAR), (2, 1, 0)),
            ("chinese", re.compile(CHINESE), (0, 1, 2)))


def parse_one(value) -> tuple:
    """(ISO text or '', format name) for one cell."""
    if not isinstance(value, str) or value == "":
        return "", "blank"
    for name, pattern, (year, month, day) in PATTERNS:
        m = pattern.fullmatch(value)
        if m:
            parts = m.groups()
            try:
                date = dt.date(int(parts[year]), int(parts[month]), int(parts[day]))
            except ValueError:
                return "", "unparsed"  # a well-shaped but impossible date, such as 31/02/2026
            return date.isoformat(), name
    return "", "unparsed"


def parse_dates(series: pd.Series) -> tuple:
    """Return (ISO text or '', format name) for every value of a text Series."""
    parsed = [parse_one(v) for v in series.to_numpy(dtype=object)]
    iso = pd.Series([p[0] for p in parsed], index=series.index, dtype=object)
    fmt = pd.Series([p[1] for p in parsed], index=series.index, dtype=object)
    return iso, fmt


def day_first_evidence(series: pd.Series) -> dict:
    """Among D/M/YYYY values: how many have a first number above 12 (so day-first exists), how many a second
    number above 12 (would contradict the data sheet), and how many could be read either way."""
    pattern = re.compile(DAY_MONTH_YEAR)
    total = first_above = second_above = ambiguous = 0
    for value in series.to_numpy(dtype=object):
        m = pattern.fullmatch(value) if isinstance(value, str) else None
        if not m:
            continue
        first, second = int(m.group(1)), int(m.group(2))
        total += 1
        first_above += first > 12
        second_above += second > 12
        ambiguous += first <= 12 and second <= 12
    return {"slash_dates": total, "first_number_above_12": first_above, "second_number_above_12": second_above,
            "ambiguous_either_way": ambiguous}


def format_counts(fmt: pd.Series) -> dict:
    """{format name: rows} with every format name present."""
    counts = fmt.value_counts()
    return {name: int(counts.get(name, 0)) for name in FORMAT_NAMES}
