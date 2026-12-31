"""The codebook: allowed label values read from the schema file, and the prompt file's hash.

load_schema(version) -> dict (prompts/<version>.schema.json)
Codebook(version): leave_signals, reasons, confidences (lists in schema order), evidence_labels, max_reasons,
    max_evidence, max_quote_length, prompt_path, schema_path, prompt_sha256 (LF line endings), codebook_text
    (the part of the prompt file between the codebook markers, verbatim).
Allowed values come only from the schema file; nothing is typed here.
"""
import json
from dataclasses import dataclass, field
from pathlib import Path

from formosa.core.errors import InputError
from formosa.core.hashing import sha256_text

PROMPTS_DIR = Path(__file__).resolve().parent.parent.parent / "prompts"
CODEBOOK_START = "<!-- codebook start -->"
CODEBOOK_END = "<!-- codebook end -->"


def prompt_path(version: str, prompts_dir=None) -> Path:
    return Path(prompts_dir or PROMPTS_DIR) / (version + ".md")


def schema_path(version: str, prompts_dir=None) -> Path:
    return Path(prompts_dir or PROMPTS_DIR) / (version + ".schema.json")


def load_schema(version: str, prompts_dir=None) -> dict:
    path = schema_path(version, prompts_dir)
    if not path.is_file():
        raise InputError("Cannot find the label schema %s in 2_code/prompts." % path.name)
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def prompt_sha256(version: str, prompts_dir=None) -> str:
    """SHA-256 of the prompt file's text with LF line endings, so the hash is the same on every platform."""
    path = prompt_path(version, prompts_dir)
    if not path.is_file():
        raise InputError("Cannot find the prompt file %s in 2_code/prompts." % path.name)
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return sha256_text(text)


def codebook_section(version: str, prompts_dir=None) -> str:
    """The text between the codebook markers in the prompt file, verbatim (markers excluded)."""
    text = prompt_path(version, prompts_dir).read_text(encoding="utf-8").replace("\r\n", "\n")
    start = text.find(CODEBOOK_START)
    end = text.find(CODEBOOK_END)
    if start < 0 or end < 0 or end < start:
        raise InputError("The prompt file %s has no codebook markers." % prompt_path(version, prompts_dir).name)
    return text[start + len(CODEBOOK_START):end].strip("\n") + "\n"


@dataclass
class Codebook:
    version: str
    prompts_dir: Path | None = None
    schema: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.schema:
            self.schema = load_schema(self.version, self.prompts_dir)
        props = self.schema["properties"]
        self.leave_signals = list(props["leave_signal"]["enum"])
        self.reasons = list(props["reasons"]["items"]["enum"])
        self.confidences = list(props["confidence"]["enum"])
        self.evidence_labels = list(props["evidence"]["items"]["properties"]["label"]["enum"])
        self.max_reasons = int(props["reasons"].get("maxItems", len(self.reasons)))
        self.max_evidence = int(props["evidence"].get("maxItems", self.max_reasons + 1))
        self.max_quote_length = int(props["evidence"]["items"]["properties"]["quote"].get("maxLength", 300))
        self.required = list(self.schema.get("required", []))
        self.prompt_path = prompt_path(self.version, self.prompts_dir)
        self.schema_path = schema_path(self.version, self.prompts_dir)

    @property
    def prompt_sha256(self) -> str:
        return prompt_sha256(self.version, self.prompts_dir)

    @property
    def codebook_text(self) -> str:
        return codebook_section(self.version, self.prompts_dir)
