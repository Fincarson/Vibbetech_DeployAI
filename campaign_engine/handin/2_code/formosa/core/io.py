"""Safe reading and writing. Every write goes to a temporary file in the same folder, then os.replace.

Readers:  read_csv_text (our own raw files, utf-8-sig, every column text, blanks kept as "")
          read_csv_flexible (a judge's notes file: encoding and separator detected, headers normalised)
Writers:  write_csv (utf-8-sig, LF), write_json (UTF-8, sorted keys), write_text (UTF-8, LF),
          write_png (fixed metadata and dpi, no timestamps), write_xlsx (openpyxl, fixed document dates, formulas
          written as given, optional recalculate-on-open).
A file held open by another program becomes LockedFileError after about two seconds of retries.
"""
import csv
import datetime as dt
import io
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from formosa.core.errors import InputError, LockedFileError

REPLACE_ATTEMPTS = 8
REPLACE_WAIT_S = 0.25
PNG_DPI = 100
XLSX_DOCUMENT_TIME = dt.datetime(2026, 7, 1, 0, 0, 0)
CHINESE_DATE_MARKS = ("年", "月", "日")  # the characters for year, month, day


def read_csv_text(path) -> pd.DataFrame:
    """Read a CSV as text: dtype=str, keep_default_na=False, encoding utf-8-sig. InputError if missing."""
    path = Path(path)
    if not path.is_file():
        raise InputError("Cannot find the file %s. Check that the data folder is complete." % path.name)
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")


@dataclass
class FlexibleRead:
    """What read_csv_flexible found: the frame (headers trimmed and lower-cased) and how it was read."""

    frame: pd.DataFrame
    encoding: str
    separator: str
    skipped_rows: int = 0
    notes: list = field(default_factory=list)


def _decode(raw: bytes):
    """utf-8-sig first; then cp950 only if the text holds a Chinese date mark; otherwise cp1252."""
    try:
        return raw.decode("utf-8-sig"), "utf-8-sig"
    except UnicodeDecodeError:
        pass
    try:
        text = raw.decode("cp950")
        if any(mark in text for mark in CHINESE_DATE_MARKS):
            return text, "cp950"
    except UnicodeDecodeError:
        pass
    return raw.decode("cp1252", errors="replace"), "cp1252"


def _detect_separator(header_line: str) -> str:
    counts = {sep: header_line.count(sep) for sep in (",", ";", "\t")}
    best = max(counts.values())
    if best == 0:
        return ","
    for sep in (",", ";", "\t"):
        if counts[sep] == best:
            return sep
    return ","


def read_csv_flexible(path) -> FlexibleRead:
    """Read a CSV someone else made. Never raises on bad rows: they are skipped and counted."""
    path = Path(path)
    if not path.is_file():
        raise InputError("Cannot find the notes file %s." % path.name)
    text, encoding = _decode(path.read_bytes())
    first_line = text.split("\n", 1)[0].rstrip("\r")
    sep = _detect_separator(first_line)
    skipped = []

    def on_bad_line(fields):
        skipped.append(fields)
        return None

    try:
        frame = pd.read_csv(io.BytesIO(text.encode("utf-8")), encoding="utf-8", sep=sep, dtype=str,
                            keep_default_na=False, engine="python", on_bad_lines=on_bad_line)
    except pd.errors.EmptyDataError as exc:
        raise InputError("The notes file %s is empty. It needs a header row with ticket_id, sub_id, date, category and "
                         "free_text_note, then one row per note." % path.name) from exc
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    frame = frame.fillna("")  # a short row leaves blanks, never NaN
    result = FlexibleRead(frame=frame, encoding=encoding, separator={",": "comma", ";": "semicolon", "\t": "tab"}[sep],
                          skipped_rows=len(skipped))
    if skipped:
        result.notes.append("%d rows had the wrong number of fields and were skipped" % len(skipped))
    return result


def read_checksums(path) -> dict:
    """Read a file,bytes,sha256 CSV into {file: (bytes, sha256)}."""
    out = {}
    with open(path, encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            out[row["file"]] = (int(row["bytes"]), row["sha256"])
    return out


def _replace_with_retry(tmp: Path, path: Path) -> None:
    last = None
    for attempt in range(REPLACE_ATTEMPTS):
        try:
            os.replace(tmp, path)
            return
        except PermissionError as exc:
            last = exc
            time.sleep(REPLACE_WAIT_S)
    try:
        tmp.unlink()
    except OSError:
        pass
    raise LockedFileError("Cannot write %s. Close it (it may be open in Excel) and run again." % path.name) from last


def _atomic(path, writer) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".tmp")
    writer(tmp)
    _replace_with_retry(tmp, path)
    return path


def write_csv(df: pd.DataFrame, path) -> Path:
    """utf-8-sig, no index, LF line endings."""
    return _atomic(path, lambda tmp: df.to_csv(tmp, index=False, encoding="utf-8-sig", lineterminator="\n"))


def write_json(obj, path) -> Path:
    """UTF-8, keys sorted, indent 2, ends with a newline."""
    text = json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    return write_text(text, path)


def write_text(text: str, path) -> Path:
    """UTF-8 with LF line endings."""

    def writer(tmp):
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)

    return _atomic(path, writer)


def write_png(fig, path) -> Path:
    """Save a matplotlib figure with fixed dpi and no software or date metadata, then close it."""
    import matplotlib
    import matplotlib.pyplot as plt

    matplotlib.use("Agg")
    try:
        return _atomic(path, lambda tmp: fig.savefig(tmp, format="png", dpi=PNG_DPI,
                                                     metadata={"Software": None, "Creation Time": None}))
    finally:
        plt.close(fig)


XLSX_MAX_COLUMN_WIDTH = 60


def add_sheet(wb, name, df):
    """Append a DataFrame as a sheet (header row, plain values, column widths capped). Returns the worksheet."""
    from openpyxl.utils import get_column_letter

    ws = wb.create_sheet(title=str(name)[:31])
    ws.append([str(c) for c in df.columns])
    widths = [len(str(c)) for c in df.columns]
    for row_number, row in enumerate(df.itertuples(index=False, name=None), start=2):
        values = [_plain(v) for v in row]
        ws.append(values)
        if not getattr(wb, "_allow_formulas", False):
            for column, value in enumerate(values, start=1):
                if isinstance(value, str):
                    ws.cell(row_number, column).data_type = "s"
        for i, v in enumerate(values):
            widths[i] = max(widths[i], len(str(v)) if v is not None else 0)
    for i, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = min(XLSX_MAX_COLUMN_WIDTH, width + 2)
    return ws


def write_workbook(fill, path, recalc_on_open: bool = False) -> Path:
    """Write an openpyxl workbook that `fill(wb)` builds (sheets, data validation, styles); document dates fixed at
    2026-07-01 and every zip member dated the same, so two runs give identical bytes."""
    from openpyxl import Workbook

    def writer(tmp):
        wb = Workbook()
        wb.remove(wb.active)
        fill(wb)
        if recalc_on_open:
            wb.calculation.fullCalcOnLoad = True
        wb.properties.created = XLSX_DOCUMENT_TIME
        wb.properties.modified = XLSX_DOCUMENT_TIME
        wb.save(tmp)
        _fix_zip_dates(tmp)

    return _atomic(path, writer)


def write_xlsx(sheets, path, recalc_on_open: bool = False) -> Path:
    """Write an ordered mapping of sheet name to DataFrame with openpyxl; document dates fixed at 2026-07-01.
    A cell whose text starts with "=" is written as a formula; `recalc_on_open` makes Excel recalculate every formula
    when the file opens (openpyxl stores no cached results). Column widths follow the longest cell, capped."""

    def fill(wb):
        wb._allow_formulas = recalc_on_open
        for name, df in sheets.items():
            add_sheet(wb, name, df)

    return write_workbook(fill, path, recalc_on_open=recalc_on_open)


def _fix_zip_dates(path: Path) -> None:
    """Rewrite a zip (an .xlsx) with every member dated XLSX_DOCUMENT_TIME, so two runs give identical bytes."""
    import zipfile

    import re

    stamp = XLSX_DOCUMENT_TIME.timetuple()[:6]
    fixed_time = XLSX_DOCUMENT_TIME.strftime("%Y-%m-%dT%H:%M:%SZ").encode("ascii")
    with zipfile.ZipFile(path) as src:
        members = [(info.filename, src.read(info.filename)) for info in src.infolist()]
    members = [(name, re.sub(rb"(<dcterms:(?:modified|created)[^>]*>)[^<]*", rb"\g<1>" + fixed_time, data) if name == "docProps/core.xml" else data)
               for name, data in members]  # openpyxl stamps the save time into modified; pin it
    fixed = path.with_name(path.name + ".zip")
    with zipfile.ZipFile(fixed, "w", zipfile.ZIP_DEFLATED) as dst:
        for name, data in members:
            info = zipfile.ZipInfo(name, date_time=stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            dst.writestr(info, data)
    os.replace(fixed, path)


def _plain(value):
    """Turn numpy scalars into plain Python values for openpyxl."""
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            return value.item()
        except (ValueError, AttributeError):
            return value
    if value is pd.NaT:
        return None
    return value
