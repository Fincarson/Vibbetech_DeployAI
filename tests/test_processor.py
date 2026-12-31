import contextlib
import csv
import hashlib
import io
import json
import socket
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import run_processor

try:
    from backend.cleaner import clean
except ImportError:
    clean = None


def write_rows(path, columns, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def case_fixture(data):
    """Small synthetic input with a known within-campaign effect and a duplicate."""
    data.mkdir()
    derived = {
        "subscribers": {"profile_incomplete", "is_postpaid", "excluded_from_pilot_plan", "unlimited_data"},
        "support_tickets": {"note_review_status"},
        "campaign_contacts": {"subscriber_in_2026_sample", "conversion_lag_days"},
    }
    rows = {
        "subscribers": [dict(sub_id=sid, plan_type=" postpaid_basic ", churn_flag="0", monthly_arpu_twd="551",
                             tenure_months="24", data_gb="20", region="North", device_tier="mid") for sid in ("S1", "S2")],
        "support_tickets": [dict(ticket_id="N1", sub_id="S1", date="2026年6月1日", category="other", free_text_note="Synthetic original note")],
        "campaigns": [dict(campaign_id="C1", month="2026-05", objective="upsell", channel="SMS", channel_type="owned",
                           offer="Plan upgrade", spend_twd="1", messaging_twd="1", media_twd="0", offer_twd="0", creative_twd="0",
                           sent="2", holdout_pct="20", revenue_twd="100", conversions="1")],
        "campaign_copy": [dict(campaign_id="C1", headline="Formosa Telecom", body=clean.SHORT_LEGAL, cta="Learn more")],
        "campaign_contacts": [
            dict(contact_id="T1", campaign_id="C1", sub_id="S1", group="treatment", contact_date="01/05/2026",
                 conversion_date="2026-05-02", channel="SMS", converted="1", revenue_twd="100"),
            dict(contact_id="H1", campaign_id="C1", sub_id="HISTORICAL", group="holdout", contact_date="2026-05-01",
                 channel="SMS", converted="0", revenue_twd="0"),
        ],
    }
    for name, items in rows.items():
        columns = [col for col in clean.TABLE_COLUMNS[name] if col not in derived.get(name, set())]
        items = [{**dict.fromkeys(columns, ""), **item} for item in items]
        if name == "subscribers":
            items.append(items[0].copy())
        write_rows(data / f"{name}.csv", columns, items)
    for doc in run_processor.DOCUMENTS:
        (data / doc).write_text("Synthetic test case documentation\n")


@unittest.skipIf(clean is None, "Install requirements-processor.txt for processor integration tests")
class ProcessorIntegration(unittest.TestCase):
    def setUp(self):
        run_processor.WORK_DIR.mkdir(exist_ok=True)
        self.folder = tempfile.TemporaryDirectory(dir=run_processor.WORK_DIR)
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.data, self.output = self.root / "inputs", self.root / "result"
        case_fixture(self.data)

    def build(self, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()), patch.object(socket, "socket", side_effect=AssertionError("Network forbidden")):
            return run_processor.build_workspace(self.data, self.output, **kwargs)

    def edit(self, name, **values):
        path = self.data / f"{name}.csv"
        with path.open() as handle:
            reader = csv.DictReader(handle)
            columns, rows = reader.fieldnames, list(reader)
        rows[0].update(values)
        write_rows(path, columns, rows)

    def test_offline_full_flow_is_deterministic_and_private(self):
        before = {p: run_processor.fingerprint(p) for p in self.data.iterdir()}
        result = self.build()
        summary = result["analysis"]
        self.assertEqual(summary["processor"]["tables"]["subscribers"], 2)
        self.assertEqual(summary["inventory"][0]["raw_rows"], 3)
        self.assertEqual(summary["inventory"][0]["sha256"], before[self.data / "subscribers.csv"])
        self.assertEqual(summary["notesUnknown"], 1)
        self.assertEqual(result["campaigns"][0]["incrementalMargin"], 119)
        self.assertEqual(result["campaigns"][0]["lift"], 1)
        self.assertEqual(before, {p: run_processor.fingerprint(p) for p in self.data.iterdir()})
        with sqlite3.connect(self.output / "cleaner" / "formosa_telecom.db") as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(db.execute("SELECT opened FROM campaign_contacts WHERE contact_id='T1'").fetchone(), (None,))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM customer_ids").fetchone()[0], 3)
        text = (self.output / "workspace.json").read_text()
        self.assertNotIn("Synthetic original note", text)
        self.assertNotIn("HISTORICAL", text)
        self.assertNotIn(str(self.root), text)
        self.build()
        self.assertEqual(text, (self.output / "workspace.json").read_text())

    def test_new_unknown_note_refreshes_and_revised_id_preserves_last_run(self):
        self.build()
        new = self.root / "new.csv"
        columns = ["ticket_id", "sub_id", "date", "category", "free_text_note"]
        write_rows(new, columns, [dict(zip(columns, ["NEW", "S2", "2026-06-20", "billing", "Synthetic unseen note"]))])
        result = self.build(new_notes=new)
        self.assertEqual(result["analysis"]["notesUnknown"], 2)
        self.assertEqual(next(s for s in result["segments"] if s["id"] == "LOCAL-CARE")["count"], 1)
        previous = (self.output / "workspace.json").read_bytes()
        write_rows(new, columns, [dict(zip(columns, ["N1", "S1", "2026-06-01", "other", "Edited note"]))])
        with self.assertRaisesRegex(ValueError, "conflicting ticket_ids"):
            self.build(new_notes=new)
        self.assertEqual(previous, (self.output / "workspace.json").read_bytes())

    def test_invalid_data_and_foreign_keys_do_not_publish(self):
        self.build()
        previous = (self.output / "workspace.json").read_bytes()
        for name, changes in [
            ("campaigns", {"spend_twd": "NaN"}),
            ("campaigns", {"spend_twd": "-1"}),
            ("campaigns", {"spend_twd": "1.5"}),
            ("campaign_contacts", {"converted": "2"}),
            ("campaign_contacts", {"contact_date": "31/02/2026"}),
            ("campaign_contacts", {"campaign_id": "MISSING"}),
        ]:
            path = self.data / f"{name}.csv"
            original = path.read_bytes()
            with self.subTest(changes=changes):
                self.edit(name, **changes)
                with self.assertRaises((ValueError, sqlite3.IntegrityError)):
                    self.build()
                self.assertEqual(previous, (self.output / "workspace.json").read_bytes())
            path.write_bytes(original)

    def test_schema_failures_and_output_location(self):
        with self.assertRaisesRegex(ValueError, "overlap"):
            run_processor.build_workspace(self.data, self.data)
        path = self.data / "subscribers.csv"
        path.write_text("sub_id,sub_id\nS1,S1\n")
        with self.assertRaisesRegex(ValueError, "unsupported columns"):
            self.build()
        self.assertFalse(self.output.exists())

    def test_upstream_source_has_not_drifted(self):
        folder = Path(clean.__file__).parent
        expected = json.loads((folder / "UPSTREAM.json").read_text())
        self.assertEqual(hashlib.sha256(Path(clean.__file__).read_bytes()).hexdigest(), expected["sourceSha256"])


if __name__ == "__main__":
    unittest.main()
