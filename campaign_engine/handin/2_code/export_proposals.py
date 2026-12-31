"""Export aggregate plans for the optional dashboard; no send-list rows leave Python."""
import argparse
import csv
import datetime as dt
import json
import math
import sqlite3
from pathlib import Path

FIELDS = {"id": "campaign_id", "objective": "objective", "channel": "channel", "offer": "offer_name",
          "reserved": "reserved_total_twd", "contacts": "contacts", "low": "expected_low_twd",
          "base": "expected_base_twd", "high": "expected_high_twd", "verdict": "verdict", "firstSend": "first_send", "lastSend": "last_send"}
NUMBERS = {"reserved", "contacts", "low", "base", "high"}


def proposal(row):
    out = {}
    for key, field in FIELDS.items():
        value = row[field]
        if key in NUMBERS:
            value = float(value)
            if not math.isfinite(value) or abs(value) > 9e15 or (key in ("reserved", "contacts") and value < 0):
                raise ValueError("Invalid proposal number: " + field)
        else:
            value = str(value)
        out[key] = value
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--run", type=Path)
    source.add_argument("--packs", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.run:
        with (args.run / "05_campaigns.csv").open(encoding="utf-8-sig", newline="") as file:
            rows = list(csv.DictReader(file))
    else:
        path = (args.packs / ".portfolio.sqlite3").resolve()
        with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
            rows = [json.loads(payload)["summary"] for (payload,) in db.execute("SELECT payload FROM reservations ORDER BY id")]
    if len(rows) > 1000:
        raise ValueError("Export at most 1,000 campaign proposals at once.")
    result = {"schemaVersion": 1, "kind": "campaign-proposals", "generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
              "campaigns": [proposal(row) for row in rows]}
    with args.out.open("x", encoding="utf-8") as file:
        json.dump(result, file, allow_nan=False, indent=2)
        file.write("\n")
    print("Aggregate proposals exported. These are forecasts, not measured results.")


if __name__ == "__main__":
    main()
