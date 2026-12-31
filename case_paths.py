"""Resolve local case inputs for the notebook and the dashboard export."""

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
WORK_DIR = REPO_ROOT / "work"
OUTPUT_DIR = REPO_ROOT / "Output"
AI_OUTPUT_DIR = REPO_ROOT / "AI_Output"
AI_NOTES_FILE = AI_OUTPUT_DIR / "notes.json"
FOUNDATION_DATA = Path("Case_Pack") / "Data"


def existing_analysis_output(name):
    output = OUTPUT_DIR / name
    legacy = WORK_DIR / name
    return legacy if not output.is_dir() and legacy.is_dir() else output


def saved_notes_path(output):
    """Prefer the shared cache, then look for saved labels from older runs."""
    candidates = (
        AI_NOTES_FILE,
        output / "ai_outputs" / "notes.json",
        WORK_DIR / "formosa-notebook" / "ai_outputs" / "notes.json",
        WORK_DIR / "formosa" / "ai_outputs" / "notes.json",
    )
    return next((path for path in candidates if path.is_file()), AI_NOTES_FILE)


def add_case_arguments(parser):
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--data", type=Path, help="Organizer's case pack Data directory")
    source.add_argument("--foundation", type=Path, help="Foundation checkout containing Case_Pack/Data")


def resolve_case_data(data=None, foundation=None):
    """Prefer explicit arguments, then environment variables, then local links."""
    if data is not None:
        candidate = Path(data).expanduser()
    elif foundation is not None:
        candidate = Path(foundation).expanduser() / FOUNDATION_DATA
    elif env_data := os.environ.get("FORMOSA_DATA_DIR"):
        candidate = Path(env_data).expanduser()
    elif env_foundation := os.environ.get("VIBBETECH_FOUNDATION_DIR"):
        candidate = Path(env_foundation).expanduser() / FOUNDATION_DATA
    elif (WORK_DIR / "case-data").is_dir():
        candidate = WORK_DIR / "case-data"
    else:
        candidate = WORK_DIR / "foundation" / FOUNDATION_DATA

    if not candidate.is_dir():
        raise FileNotFoundError(
            f"Case Data directory not found at {candidate}. "
            "Use --data or FORMOSA_DATA_DIR to point to the organizer's original Data folder."
        )
    return candidate.resolve()
