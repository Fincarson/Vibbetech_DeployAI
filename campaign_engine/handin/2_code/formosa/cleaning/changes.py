"""ValueChanges: one row per changed cell, so any cleaned value can be traced to its raw text.

ValueChanges.add(table, keys, column, raw, clean, rule): records the rows where raw != clean (vectorised).
ValueChanges.to_frame(): table, key, column, raw_value, clean_value, rule, sorted by table, key, column.
Raw values with outer spaces are shown with visible markers: "[ ]Taipei[ ]" for " Taipei ".
DateFormats: the rows of 02_date_formats.csv (table, column, format, rows_raw, rows_clean).
Type conversions ("50.0" to 50) are not value changes; the cleaning log counts them per column.
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

CHANGE_COLUMNS = ["table", "key", "column", "raw_value", "clean_value", "rule"]
FORMAT_COLUMNS = ["table", "column", "format", "rows_raw", "rows_clean"]


def show_spaces(value: str) -> str:
    """Make leading and trailing spaces visible: one '[ ]' per space."""
    stripped = value.strip()
    lead = len(value) - len(value.lstrip())
    trail = len(value) - len(value.rstrip())
    if lead + trail == 0 or stripped == "":
        return "[ ]" * len(value) if stripped == "" and value else value
    return "[ ]" * lead + stripped + "[ ]" * trail


@dataclass
class ValueChanges:
    frames: list = field(default_factory=list)

    def add(self, table: str, keys: pd.Series, column: str, raw: pd.Series, clean: pd.Series, rule: str) -> int:
        """Record every position where raw and clean differ (both text). Returns the count."""
        raw_values = raw.to_numpy(dtype=object)
        clean_values = clean.to_numpy(dtype=object)
        raw_values = np.where(pd.isna(raw_values), "", raw_values)
        clean_values = np.where(pd.isna(clean_values), "", clean_values)
        changed = raw_values != clean_values
        n = int(changed.sum())
        if n:
            self.frames.append(pd.DataFrame({
                "table": table, "key": keys.to_numpy()[changed], "column": column,
                "raw_value": [show_spaces(str(v)) for v in raw_values[changed]],
                "clean_value": [str(v) for v in clean_values[changed]], "rule": rule,
            }))
        return n

    def __len__(self):
        return sum(len(f) for f in self.frames)

    def to_frame(self) -> pd.DataFrame:
        if not self.frames:
            return pd.DataFrame(columns=CHANGE_COLUMNS)
        out = pd.concat(self.frames, ignore_index=True)[CHANGE_COLUMNS]
        return out.sort_values(["table", "key", "column"], kind="mergesort").reset_index(drop=True)


@dataclass
class DateFormats:
    rows: list = field(default_factory=list)

    def add(self, table: str, column: str, fmt: str, rows_raw: int, rows_clean: int) -> None:
        self.rows.append({"table": table, "column": column, "format": fmt, "rows_raw": int(rows_raw),
                          "rows_clean": int(rows_clean)})

    def to_frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.rows, columns=FORMAT_COLUMNS)
