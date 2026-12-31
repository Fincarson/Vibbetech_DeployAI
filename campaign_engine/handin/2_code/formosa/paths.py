"""Every folder the code uses, resolved from this file's location, never from the working directory.

code_dir    the folder holding run.py (2_code)
handin_dir  its parent (the hand-in folder: 1_report, 2_code, 3_ai_outputs, 4_outputs, 5_finals)
data_dir    Data beside handin/ (legacy code_dir/data/raw also supported; override: --data)
ai_dir      AI_Output/campaign_engine (override: --ai; legacy 3_ai_outputs for replay)
shipped_dir handin_dir/4_outputs (our published results)
reruns      Output/campaign_engine/rerun_outputs (every rebuild writes a new folder here)
"""
from dataclasses import dataclass
from pathlib import Path

from formosa.core.errors import InputError

DEFAULT_CODE_DIR = Path(__file__).resolve().parent.parent

RAW_CSV_FILES = ["campaign_contacts.csv", "campaign_copy.csv", "campaigns.csv", "subscribers.csv",
                 "support_tickets.csv"]
RAW_DOC_FILES = ["DATA_SHEET.md", "FACT_SHEET.md", "brand_guidelines.md"]
SAMPLE_MESSAGES_DIR = "sample_messages"
CHECKSUMS_FILE = "raw_checksums.csv"


def workspace_dir(handin: Path) -> Path:
    if handin.name == "handin" and handin.parent.name == "campaign_engine":
        return handin.parent.parent
    return handin


@dataclass(frozen=True)
class Paths:
    code_dir: Path
    handin_dir: Path
    data_dir: Path
    ai_dir: Path
    shipped_dir: Path
    reruns: Path
    data_arg: str | None = None
    ai_arg: str | None = None

    @classmethod
    def resolve(cls, data_dir=None, ai_dir=None, code_dir=None, *, writing_ai=False) -> "Paths":
        code = Path(code_dir).resolve() if code_dir else DEFAULT_CODE_DIR
        handin = code.parent
        workspace = workspace_dir(handin)
        ai_default = workspace / "AI_Output" / "campaign_engine"
        legacy_ai = handin / "3_ai_outputs"
        if ai_dir is None and not ai_default.is_dir() and legacy_ai.is_dir():
            if writing_ai:
                raise InputError(f"Copy the saved AI files from {legacy_ai} to {ai_default} before writing new results there.")
            ai_default = legacy_ai
        external = handin.parent / "Data"
        default_data = external if external.is_dir() or not (code / "data" / "raw").is_dir() else code / "data" / "raw"
        return cls(
            code_dir=code,
            handin_dir=handin,
            data_dir=Path(data_dir).resolve() if data_dir else default_data,
            ai_dir=Path(ai_dir).resolve() if ai_dir else ai_default,
            shipped_dir=handin / "4_outputs",
            reruns=workspace / "Output" / "campaign_engine" / "rerun_outputs",
            data_arg=str(data_dir) if data_dir else None,
            ai_arg=str(ai_dir) if ai_dir else None,
        )

    def ai_outputs_dir(self) -> Path:
        """The resolved saved AI outputs folder. Missing means no saved labels."""
        return self.ai_dir

    @property
    def output_dir(self) -> Path:
        return workspace_dir(self.handin_dir) / "Output" / "campaign_engine"

    @property
    def campaign_packs_dir(self) -> Path:
        # An existing portfolio must continue sharing its reservations and exclusions.
        legacy = self.code_dir / "campaign_packs"
        return legacy if legacy.is_dir() else self.output_dir / "campaign_packs"

    @property
    def checksums_file(self) -> Path:
        return self.code_dir / "data" / CHECKSUMS_FILE

    @property
    def requirements_file(self) -> Path:
        return self.code_dir / "requirements.txt"

    def rel(self, p) -> str:
        """Describe workspace outputs from the root and other hand-in files as before."""
        p = Path(p)
        for root in (self.output_dir, workspace_dir(self.handin_dir) / "AI_Output"):
            if p.resolve().is_relative_to(root):
                return p.resolve().relative_to(workspace_dir(self.handin_dir)).as_posix()
        try:
            return p.resolve().relative_to(self.handin_dir).as_posix()
        except ValueError:
            return p.name

    def describe(self, p, arg=None) -> str:
        """How to name a folder in a message: as the user typed it, or relative to the hand-in folder."""
        return arg if arg else self.rel(p)

    def require_data(self) -> None:
        """Raise InputError naming every path tried and the flag that overrides it, when raw data is missing."""
        tried = []
        where = self.describe(self.data_dir, self.data_arg)
        if not self.data_dir.is_dir():
            tried.append(where + " (folder not found)")
        else:
            for name in RAW_CSV_FILES:
                if not (self.data_dir / name).is_file():
                    tried.append(where + "/" + name + " (not found)")
            if not (self.data_dir / SAMPLE_MESSAGES_DIR).is_dir():
                tried.append(where + "/" + SAMPLE_MESSAGES_DIR + " (folder not found)")
        if tried:
            raise InputError(
                "The raw data is missing. Looked in: " + "; ".join(tried) + ". "
                "Expected the five CSV files and the sample_messages folder from the case data in "
                "Data beside handin/. If your copy is elsewhere, point to it with --data <folder>.")
