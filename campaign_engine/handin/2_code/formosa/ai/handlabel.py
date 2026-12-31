"""The hand-label sample: distinct notes drawn by stable buckets, stratified by agent category and period.

draw_sample(notes, size, salt) -> DataFrame with sample_no, ticket_id, note_sha256, note, stratum
    One row per distinct non-blank, unflagged, dated note text (the first ticket_id of each text represents it).
    Strata: category (the data sheet's seven values plus blank) x period (the note's year). Allocation is
    round-robin over the strata in a fixed order, each stratum ordered by stable_bucket(ticket_id, salt), so the
    sample is as equal across strata as the strata allow. Undated notes are left out (they cannot be placed
    in a period and never enter a cutoff test).
write_sheets(sample, codebook, folder) -> list of paths: hand_labels_A.csv, hand_labels_B.csv (same rows,
    columns sample_no, ticket_id, note_sha256, note, leave_signal, reasons, comment; label columns empty) and
    README.md. Refuses (SheetFilledError) to overwrite a sheet that already holds any label.
sheet_is_filled(path) -> True when any leave_signal or reasons cell is non-empty.
"""
from pathlib import Path

import pandas as pd

from formosa.cleaning import rules
from formosa.core.errors import FormosaError
from formosa.core.hashing import stable_bucket
from formosa.core.io import read_csv_text, write_csv, write_text

BUCKETS = 2 ** 31
SHEET_COLUMNS = ["sample_no", "ticket_id", "note_sha256", "note", "leave_signal", "reasons", "comment"]
SHEET_NAMES = ("hand_labels_A.csv", "hand_labels_B.csv")
README_NAME = "README.md"


class SheetFilledError(FormosaError):
    exit_code = 2


def draw_sample(notes: pd.DataFrame, size: int, salt: str) -> pd.DataFrame:
    usable = notes[~notes["note_blank"].fillna(False).astype(bool)
                   & (notes["scan_flags"].fillna("").astype(str) == "")
                   & notes["date_known"].fillna(False).astype(bool)]
    usable = usable.sort_values("ticket_id", kind="mergesort").drop_duplicates("note_sha256", keep="first")
    categories = list(rules.TICKET_CATEGORIES) + [""]
    periods = sorted(usable["date"].str[:4].unique())
    strata = [(c, p) for c in categories for p in periods]
    pools = {}
    for cat, period in strata:
        rows = usable[(usable["category"] == cat) & (usable["date"].str[:4] == period)]
        order = sorted(rows.itertuples(index=False),
                       key=lambda r: (stable_bucket(r.ticket_id, salt, BUCKETS), r.ticket_id))
        pools[(cat, period)] = order
    chosen = []
    while len(chosen) < int(size) and any(pools.values()):
        for key in strata:
            if pools[key] and len(chosen) < int(size):
                row = pools[key].pop(0)
                chosen.append({"ticket_id": row.ticket_id, "note_sha256": row.note_sha256, "note": row.free_text_note,
                               "stratum": "%s|%s" % (key[0] or "(blank)", key[1])})
    out = pd.DataFrame(chosen, columns=["ticket_id", "note_sha256", "note", "stratum"])
    out.insert(0, "sample_no", range(1, len(out) + 1))
    return out


def sheet_is_filled(path) -> bool:
    path = Path(path)
    if not path.is_file():
        return False
    df = read_csv_text(path)
    for col in ("leave_signal", "reasons"):
        if col in df.columns and (df[col].astype(str).str.strip() != "").any():
            return True
    return False


def readme_text(sample: pd.DataFrame, codebook) -> str:
    lines = [
        "# Hand labels for the support notes",
        "",
        "Two team members label the same %d notes, separately, without talking to each other and without opening "
        "any AI output (nothing under `note_labels/outputs/`). Each fills one sheet: `hand_labels_A.csv` and "
        "`hand_labels_B.csv`. The sheets hold the same notes in the same order." % len(sample),
        "",
        "## How to label",
        "- Open your sheet in a spreadsheet program and save it back as CSV (UTF-8). Do not change the first four columns.",
        "- `leave_signal`: one of decided, considering, none, unclear.",
        "- `reasons`: codes separated by semicolons (for example `price_value;competitor`), or empty.",
        "- `comment`: anything you want to say about the note (optional).",
        "- Label every note on its own text. The codebook below is copied word for word from the prompt file the AI "
        "model was given (`2_code/prompts/%s`)." % codebook.prompt_path.name,
        "",
        "## How the sample was drawn",
        "The sample is stratified: notes were drawn as equally as possible across the agent's category (the seven "
        "categories plus blank) and the year of the note, with the order inside each stratum fixed by a hash of the "
        "ticket id. So the sample over-represents rare categories, and the agreement rate is reported on this sample, "
        "not weighted to all notes. Blank, undated and safety-flagged notes are not in it.",
        "",
        "## Codebook (verbatim from the prompt file)",
        "",
        codebook.codebook_text.rstrip("\n"),
        "",
    ]
    return "\n".join(lines) + "\n"


def write_sheets(sample: pd.DataFrame, codebook, folder) -> list:
    folder = Path(folder)
    for name in SHEET_NAMES:
        if sheet_is_filled(folder / name):
            raise SheetFilledError("%s already holds labels, so it was not overwritten. Move it away first if you "
                                   "really want a fresh sheet." % name)
    sheet = pd.DataFrame({
        "sample_no": sample["sample_no"], "ticket_id": sample["ticket_id"], "note_sha256": sample["note_sha256"],
        "note": sample["note"], "leave_signal": "", "reasons": "", "comment": "",
    })[SHEET_COLUMNS]
    written = []
    for name in SHEET_NAMES:
        written.append(write_csv(sheet, folder / name))
    written.append(write_text(readme_text(sample, codebook), folder / README_NAME))
    return written
