"""Stage inventory (part 0): read each raw file as text, check its columns, count rows and sample messages.

Reads:  the five raw CSV files in data/raw and the sample_messages folder; the new notes file if given.
Writes: ctx.tables["raw.<name>"] (every column text, blanks as ""), and raw.new_notes when a file was given.
Output: 00_inventory.csv with columns file, rows, columns, bytes, sha256 (sorted by file).
Headline numbers: raw_rows.<table> for the five files (and raw_rows.new_notes), raw_files.sample_messages.
"""
import re

import pandas as pd

from formosa.core.checks import check_columns
from formosa.core.errors import InputError
from formosa.core.hashing import is_os_file, sha256_file
from formosa.core.io import read_csv_flexible, read_csv_text
from formosa.paths import RAW_CSV_FILES, SAMPLE_MESSAGES_DIR

# Column lists as the data sheet gives them; tests/test_inventory.py checks them against DATA_SHEET.md.
EXPECTED_COLUMNS = {
    "subscribers.csv": ["sub_id", "plan_type", "monthly_arpu_twd", "tenure_months", "data_gb", "contract_end",
                        "region", "device_tier", "churn_flag", "churn_date"],
    "support_tickets.csv": ["ticket_id", "sub_id", "date", "category", "free_text_note"],
    "campaigns.csv": ["campaign_id", "month", "objective", "target_segment", "channel", "channel_type", "offer",
                      "spend_twd", "media_twd", "messaging_twd", "offer_twd", "creative_twd", "sent", "reach",
                      "clicks", "conversions", "revenue_twd", "launched_days_after_brief", "impressions",
                      "holdout_pct"],
    "campaign_contacts.csv": ["contact_id", "campaign_id", "sub_id", "group", "contact_date", "channel",
                              "delivered", "opened", "clicked", "converted", "conversion_date", "offer_redeemed",
                              "revenue_twd", "attribution"],
    "campaign_copy.csv": ["campaign_id", "headline", "body", "cta"],
}
NOTES_COLUMNS = EXPECTED_COLUMNS["support_tickets.csv"]
SAMPLE_MESSAGE_NAME = re.compile(r"CMP\d{4}_[a-z_]+\.txt")

READS = ()
WRITES = tuple("raw." + name[:-4] for name in RAW_CSV_FILES)


def run(ctx) -> dict:
    rows = []
    rows_in = 0
    for name in RAW_CSV_FILES:
        path = ctx.paths.data_dir / name
        df = read_csv_text(path)
        table = name[:-4]
        cols = check_columns(df, EXPECTED_COLUMNS[name], name)
        if cols["missing"] or cols["extra"]:
            raise InputError("%s does not have the columns the case data sheet lists. Missing: %s. Unexpected: %s. "
                             "Use the organizers' file as delivered, or point --data at a folder that holds it."
                             % (name, ", ".join(cols["missing"]) or "none", ", ".join(cols["extra"]) or "none"))
        ctx.tables["raw." + table] = df
        rows_in += len(df)
        rows.append({"file": name, "rows": len(df), "columns": len(df.columns), "bytes": path.stat().st_size,
                     "sha256": ctx.input_hashes.get(name, "")})
        ctx.headline.add("raw_rows." + table, len(df), "rows", "inventory", "Rows in %s as delivered" % name)
        ctx.logger.debug("%s: %d rows, %d columns", name, len(df), len(df.columns))

    messages = count_sample_messages(ctx)
    ctx.headline.add("raw_files.sample_messages", messages, "files", "inventory",
                     "Files named like CMP0001_line.txt in data/raw/sample_messages")

    if ctx.new_notes is not None:
        rows.append(read_new_notes(ctx))

    inventory = pd.DataFrame(rows, columns=["file", "rows", "columns", "bytes", "sha256"])
    ctx.write_table("inventory", inventory, sort_by="file")
    return {"rows_in": rows_in, "rows_out": len(inventory)}


def count_sample_messages(ctx) -> int:
    folder = ctx.paths.data_dir / SAMPLE_MESSAGES_DIR
    count = 0
    for p in sorted(folder.iterdir()):
        if p.is_file() and SAMPLE_MESSAGE_NAME.fullmatch(p.name):
            count += 1
        else:
            kind = "OS file" if is_os_file(p.name) else "file"
            ctx.logger.warning("Warning: ignored %s %s in sample_messages (not named like CMP0001_line.txt)", kind, p.name)
    return count


def read_new_notes(ctx) -> dict:
    """Validate a judge's notes file: columns present in any order, bad rows kept out, never a crash."""
    path = ctx.new_notes
    result = read_csv_flexible(path)
    ctx.logger.info("New notes file %s read as %s, %s-separated", path.name, result.encoding, result.separator)
    for note in result.notes:
        ctx.logger.warning("Warning: %s: %s", path.name, note)
    cols = check_columns(result.frame, NOTES_COLUMNS, path.name)
    if cols["missing"]:
        raise InputError("The new notes file is missing: %s. It needs: %s."
                         % (", ".join(cols["missing"]), ", ".join(NOTES_COLUMNS)))
    if cols["extra"]:
        ctx.logger.warning("Warning: ignored extra columns in %s: %s", path.name, ", ".join(cols["extra"]))
    df = result.frame[NOTES_COLUMNS].copy()
    ctx.tables["raw.new_notes"] = df
    ctx.new_notes_skipped = result.skipped_rows
    ctx.input_hashes[path.name] = sha256_file(path)
    ctx.headline.add("raw_rows.new_notes", len(df), "rows", "inventory", "Rows in the new notes file as given")
    return {"file": path.name, "rows": len(df), "columns": len(df.columns), "bytes": path.stat().st_size,
            "sha256": ctx.input_hashes[path.name]}
