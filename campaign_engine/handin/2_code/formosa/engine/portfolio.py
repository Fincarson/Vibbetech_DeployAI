"""Local planning reservations, serialized across brief commands."""
import json
import re
import sqlite3
from pathlib import Path

from formosa.core.errors import InputError
from formosa.engine.ledger import Ledger


class Portfolio:
    def __init__(self, folder, cfg, campaign_id):
        self.folder = Path(folder)
        self.cfg, self.campaign_id = cfg, campaign_id

    def __enter__(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / ".portfolio.sqlite3"
        if path.is_symlink():
            raise InputError("The portfolio database must not be a symbolic link.")
        self.db = sqlite3.connect(path, timeout=30)
        try:
            path.chmod(0o600)
            self.db.execute("CREATE TABLE IF NOT EXISTS reservations (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            self.db.execute("BEGIN IMMEDIATE")
            self.ledger, self.suppressed = Ledger(self.cfg), set()
            for cid, payload in self.db.execute("SELECT id, payload FROM reservations WHERE id != ?", (self.campaign_id,)):
                entry = json.loads(payload)
                ok, _ = self.ledger.reserve(cid, entry["lines"], entry["calls"], entry["months"], entry["funding"], entry["cap"])
                if not ok:
                    raise InputError("Existing portfolio reservations exceed the limits. Review the portfolio before adding campaigns.")
                self.suppressed.update(entry["customers"])
            return self
        except BaseException:
            self.db.close()
            raise

    def reserve(self, camp):
        if camp.verdict != "pass":
            return
        entry = {"lines": camp.sizing["lines"], "calls": camp.sizing.get("calls_per_month", 0),
                 "months": camp.months, "funding": camp.sizing["funding"], "cap": float(camp.brief["budget_cap_twd"]),
                 "customers": list(camp.send_list["sub_id"]) if camp.send_list is not None else []}
        from formosa.engine.campaign import campaign_row
        from export_proposals import FIELDS
        row = campaign_row(camp, self.cfg)
        entry["summary"] = {key: row[key] for key in FIELDS.values()}
        self.db.execute("INSERT OR REPLACE INTO reservations VALUES (?, ?)",
                        (camp.campaign_id, json.dumps(entry, allow_nan=False)))
        # Keep the reservation even if writing the pack subsequently fails.
        self.db.commit()

    def __exit__(self, *_):
        self.db.close()


def safe_id(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_]{1,100}", value) is not None
