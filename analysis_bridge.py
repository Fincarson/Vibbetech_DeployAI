"""Persist dashboard note changes and rebuild the local analysis from the case files."""

import argparse
import csv
import json
import os
import socket
import sqlite3
import ssl
import subprocess
import sys
import threading
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from urllib.error import HTTPError, URLError

import run
from case_paths import AI_NOTES_FILE, OUTPUT_DIR, REPO_ROOT, add_case_arguments, resolve_case_data, saved_notes_path


COLUMNS = ("ticket_id", "sub_id", "date", "category", "free_text_note")
DOCUMENTS = ("FACT_SHEET.md", "DATA_SHEET.md", "brand_guidelines.md")
AI_LABEL_LOCK = threading.Lock()


class AnalysisBridge:
    def __init__(self, data, output=OUTPUT_DIR / "refresh"):
        self.data = Path(data).resolve()
        self.output = Path(output).resolve()
        self.database = self.output / "support_notes.sqlite3"
        self.lock = threading.Lock()

    def ready(self):
        required = (*DOCUMENTS, *(f"{name}.csv" for name in run.FIELDS))
        return (not self.output.is_relative_to(self.data)
                and not self.data.is_relative_to(self.output)
                and all((self.data / name).is_file() for name in required))

    def connect(self):
        return sqlite3.connect(self.database, timeout=15)

    def label_note(self, values):
        if (not isinstance(values, dict) or set(values) != {"ticket_id", "text", "key", "model", "provider"}
                or any(not isinstance(value, str) for value in values.values())):
            raise ValueError("Send a note and live AI settings.")
        ticket, text, key, model = (values[field].strip() for field in ("ticket_id", "text", "key", "model"))
        if not ticket or len(ticket) > 200 or not text or len(text) > 100_000 or len(key) > 4096 or len(model) > 200:
            raise ValueError("Provide a ticket ID, a nonempty note, and valid AI settings.")
        if values["provider"] == "openrouter":
            provider, key_env, model_env, default_model = "OpenRouter", "OPENROUTER_API_KEY", "FORMOSA_OPENROUTER_MODEL", "deepseek/deepseek-v4.1-flash-1017"
        elif values["provider"] == "deepseek":
            provider, key_env, model_env, default_model = "DeepSeek", "DEEPSEEK_API_KEY", "FORMOSA_DEEPSEEK_MODEL", "deepseek-flash"
        else:
            raise ValueError("Choose OpenRouter or DeepSeek for local AI labelling.")
        key = key or os.environ.get(key_env, "").strip()
        model = model or os.environ.get(model_env, default_model)
        if not key:
            raise ValueError(f"Set {key_env} or turn on {provider} in Support notes.")
        if provider == "DeepSeek" and key.startswith("sk-or-"):
            raise ValueError("This is an OpenRouter key. Choose OpenRouter in Support notes.")

        from formosa_notes import PROMPT, index_cache, interpret_with_deepseek, interpret_with_openrouter, note_digest, read_cache, save_cache, valid_interpretation

        interpret = interpret_with_openrouter if provider == "OpenRouter" else interpret_with_deepseek

        identity = (ticket, note_digest(text))
        with self.lock, AI_LABEL_LOCK:
            payload = read_cache(saved_notes_path(OUTPUT_DIR / "formosa"))
            records = index_cache(payload["records"])
            saved = records.get(identity)
            if valid_interpretation(saved, text) and (saved["reason"], saved["cancel_intent"]) != ("unknown", "unknown"):
                if ticket != "CHECK":
                    if not AI_NOTES_FILE.is_file():
                        save_cache(AI_NOTES_FILE, payload)
                    self._save_label(saved)
                return saved
            try:
                record = interpret(text, key, model)
            except HTTPError as error:
                raise ValueError(f"{provider} returned HTTP {error.code}. Check the key, balance, model, or rate limit.") from None
            except (URLError, TimeoutError) as error:
                cause = error.reason if isinstance(error, URLError) else error
                if isinstance(cause, socket.gaierror):
                    detail = "The hostname could not be resolved (DNS)."
                elif isinstance(cause, ssl.SSLError):
                    detail = "The HTTPS certificate or TLS connection failed."
                elif isinstance(cause, TimeoutError):
                    detail = "The connection timed out."
                else:
                    detail = "Check the network or proxy and try again."
                raise ValueError(f"Could not reach {provider}. {detail}") from None
            except (ValueError, KeyError, IndexError, TypeError):
                return {"ticket_id": ticket, "input_sha256": identity[1], "reason": "unknown",
                        "cancel_intent": "unknown", "evidence": ""}
            record.update(ticket_id=ticket, input_sha256=identity[1])
            if ticket != "CHECK":
                records[identity] = record
                payload["records"] = list(records.values())
                payload.setdefault("prompts", {})[note_digest(PROMPT)] = PROMPT
                save_cache(AI_NOTES_FILE, payload)
                self._save_label(record)
            return record

    def _save_label(self, record):
        self.output.mkdir(parents=True, exist_ok=True)
        status = "unknown" if (record["reason"], record["cancel_intent"]) == ("unknown", "unknown") else "ai_interpreted_unreviewed"
        with closing(self.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS support_note_labels (
                data_dir TEXT NOT NULL, ticket_id TEXT NOT NULL, input_sha256 TEXT NOT NULL,
                status TEXT NOT NULL, reason TEXT NOT NULL, cancel_intent TEXT NOT NULL,
                evidence TEXT NOT NULL, provider TEXT, model TEXT, updated_at TEXT NOT NULL,
                PRIMARY KEY (data_dir, ticket_id, input_sha256)
            )""")
            db.execute("""INSERT INTO support_note_labels VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (data_dir, ticket_id, input_sha256) DO UPDATE SET status=excluded.status,
                reason=excluded.reason, cancel_intent=excluded.cancel_intent, evidence=excluded.evidence,
                provider=excluded.provider, model=excluded.model, updated_at=excluded.updated_at
            """, (str(self.data), record["ticket_id"], record["input_sha256"], status, record["reason"],
                  record["cancel_intent"], record["evidence"], record.get("provider"), record.get("model"),
                  datetime.now(timezone.utc).isoformat()))

    @staticmethod
    def demo_labels():
        if not AI_NOTES_FILE.is_file():
            return []
        from formosa_notes import read_cache

        return [record for record in read_cache(AI_NOTES_FILE)["records"]
                if isinstance(record, dict) and isinstance(record.get("ticket_id"), str)
                and record["ticket_id"].startswith("DEMO-")]

    def notes(self):
        if not self.database.is_file():
            return []
        with closing(self.connect()) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='support_notes'").fetchone():
                return []
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(
                "SELECT ticket_id, sub_id, date, category, free_text_note "
                "FROM support_notes WHERE data_dir = ? ORDER BY ticket_id", (str(self.data),)
            )]

    def save_notes(self, notes):
        if not self.ready():
            raise ValueError("Start the dashboard with --data pointing to the original case Data folder.")
        if not isinstance(notes, list) or any(
            not isinstance(note, dict) or set(note) != set(COLUMNS)
            or any(not isinstance(value, str) for value in note.values())
            or not note["ticket_id"].strip() or note["ticket_id"] != note["ticket_id"].strip()
            or any("\x00" in value or len(value) > 100_000 for value in note.values())
            for note in notes
        ):
            raise ValueError("Submit valid support-note rows with a ticket ID.")
        if len({note["ticket_id"] for note in notes}) != len(notes):
            raise ValueError("Each submitted ticket ID must appear once.")

        self.output.mkdir(parents=True, exist_ok=True)
        with self.lock, closing(self.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS support_notes (
                data_dir TEXT NOT NULL, ticket_id TEXT NOT NULL, sub_id TEXT NOT NULL,
                date TEXT NOT NULL, category TEXT NOT NULL, free_text_note TEXT NOT NULL,
                PRIMARY KEY (data_dir, ticket_id)
            )""")
            db.executemany("""INSERT INTO support_notes VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (data_dir, ticket_id) DO UPDATE SET sub_id=excluded.sub_id,
                date=excluded.date, category=excluded.category, free_text_note=excluded.free_text_note
            """, ((str(self.data), *(note[column] for column in COLUMNS)) for note in notes))
        return {"saved": len(notes)}

    def reset_notes(self):
        with self.lock:
            self._delete_notes()
        return {"reset": True}

    def _delete_notes(self):
        if not self.database.is_file():
            return
        with closing(self.connect()) as db, db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='support_notes'").fetchone():
                db.execute("DELETE FROM support_notes WHERE data_dir = ?", (str(self.data),))

    def rebuild(self):
        if not self.ready():
            raise ValueError("Start the dashboard with --data pointing to the original case Data folder.")
        if not self.lock.acquire(blocking=False):
            raise ValueError("A rebuild is already running.")
        try:
            self.output.mkdir(parents=True, exist_ok=True)
            name = datetime.now(timezone.utc).strftime("run_%Y%m%d_%H%M%S_%f")
            with TemporaryDirectory(prefix=".refresh-", dir=self.output) as scratch:
                staging = Path(scratch)
                results = staging / "results"
                cache = saved_notes_path(results)
                command = [sys.executable, "-B", "-X", "utf8", str(REPO_ROOT / "run_notebook.py"), "--offline",
                           "--data", str(self.data), "--output", str(results / "notebook")]
                submitted = self.notes()
                new_notes = None
                if submitted:
                    new_notes = staging / "submitted_support_notes.csv"
                    with new_notes.open("w", encoding="utf-8", newline="") as handle:
                        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
                        writer.writeheader()
                        writer.writerows(submitted)
                    command.extend(["--new-notes", str(new_notes)])
                else:
                    command.append("--raw-only")
                if cache.is_file():
                    command.extend(["--ai-notes", str(cache)])
                env = os.environ.copy()
                env["MPLBACKEND"] = "Agg"
                for key in ("FORMOSA_NEW_NOTES", "FORMOSA_AI_NOTES", "DEEPSEEK_API_KEY"):
                    env.pop(key, None)
                try:
                    subprocess.run(command, cwd=REPO_ROOT, env=env, check=True, timeout=600)
                except subprocess.SubprocessError as error:
                    raise ValueError("The notebook audience rebuild failed. Check the Python launcher logs and install the notebook dependencies from the app guide.") from error
                run.run(SimpleNamespace(data=self.data, output=results, ai_notes=cache, new_notes=new_notes))
                workspace = json.loads((results / "workspace.json").read_text(encoding="utf-8"))
                results.rename(self.output / name)
            self._delete_notes()
            return {"workspace": workspace, "output": f"Output/refresh/{name}"}
        finally:
            self.lock.release()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_case_arguments(parser)
    args = parser.parse_args()
    try:
        result = AnalysisBridge(resolve_case_data(args.data, args.foundation)).rebuild()
    except (FileNotFoundError, ValueError) as error:
        parser.error(str(error))
    print(f"Rebuild complete: {result['output']}")
