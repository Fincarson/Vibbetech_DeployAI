"""Campaign execution shared by the local app and its authenticated hosting proxy."""
import importlib.util
import json
import shutil
import re
import secrets
import subprocess
import sys
import threading
import uuid
from pathlib import Path

from case_paths import AI_OUTPUT_DIR, OUTPUT_DIR, REPO_ROOT

BASE = REPO_ROOT
CODE = BASE / "campaign_engine/handin/2_code"
FIELDS = {"brief_id", "brief_date", "objective", "channel", "budget_cap_twd", "single_minded_idea", "media_spend_twd"}


def validate_brief(values):
    if not isinstance(values, dict) or set(values) != FIELDS or any(not isinstance(v, str) or len(v) > 200 for v in values.values()):
        raise ValueError("Fill in the campaign brief fields.")
    if not re.fullmatch(r"[A-Za-z0-9_]{1,100}", values["brief_id"]):
        raise ValueError("Use letters, digits or underscores for the campaign ID.")


class Bridge:
    def __init__(self, data=None, ai=None, state=None):
        self.data = Path(data).resolve() if data else BASE / "campaign_engine/Data"
        ai_default = AI_OUTPUT_DIR / "campaign_engine"
        legacy_ai = CODE.parent / "3_ai_outputs"
        if not ai_default.is_dir() and legacy_ai.is_dir():
            ai_default = legacy_ai
        legacy_state = BASE / ".campaign_state"
        self.ai = Path(ai).resolve() if ai else ai_default
        self.state = Path(state).resolve() if state else (
            legacy_state if legacy_state.is_dir() else OUTPUT_DIR / "campaign_app"
        )
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.files = {}

    def status(self):
        missing = [p for p in ("pandas", "numpy", "scipy", "sklearn", "statsmodels", "matplotlib", "openpyxl") if importlib.util.find_spec(p) is None]
        inputs = all((self.data / name).is_file() for name in ("subscribers.csv", "support_tickets.csv", "campaigns.csv", "campaign_copy.csv", "campaign_contacts.csv")) and (self.data / "sample_messages").is_dir()
        ready = sys.version_info >= (3, 12) and not missing and inputs and (CODE / "run.py").is_file()
        return {"ready": ready, "token": self.token,
                "message": "Ready to create a campaign pack." if ready else "Install the engine requirements with Python 3.12 or newer and supply the private Data folder. See the combined-app README.",
                "savedAI": self.ai.is_dir()}

    def run(self, values):
        validate_brief(values)
        if not self.status()["ready"]:
            raise ValueError("The engine setup is incomplete. See the combined-app README.")
        if not self.lock.acquire(blocking=False):
            raise ValueError("A campaign is already being checked. Wait for it to finish.")
        job = None
        try:
            self.state.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.state.chmod(0o700)
            job = self.state / "jobs" / uuid.uuid4().hex
            job.mkdir(parents=True, mode=0o700)
            (job / "brief.json").write_text(json.dumps(values), encoding="utf-8")
            packs = self.state / "campaign_packs"
            subprocess.run([sys.executable, str(BASE / "scripts/run_campaign_brief.py"), str(job), str(self.data), str(self.ai), str(packs)],
                           cwd=BASE, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=180, check=True)
            result = json.loads((job / "result.json").read_text(encoding="utf-8"))
            files = []
            for value in result.pop("files", []):
                path = Path(value).resolve()
                if not path.is_relative_to(packs.resolve()) or path.suffix not in (".md", ".xlsx") or not path.is_file():
                    raise ValueError("The engine returned an invalid campaign file.")
                key = uuid.uuid4().hex
                self.files[key] = path
                files.append({"id": key, "name": path.name})
            return {**result, "files": files}
        finally:
            try:
                if job is not None:
                    for scratch in job.glob("scratch_*"):
                        if scratch.is_dir() and not scratch.is_symlink():
                            shutil.rmtree(scratch)
            finally:
                self.lock.release()
