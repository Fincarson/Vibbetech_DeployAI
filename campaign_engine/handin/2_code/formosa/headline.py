"""Headline numbers: the registry a run fills, its JSON file, and how two values are compared.

headline_numbers.json: {"schema": 1, "numbers": {key: {value, unit, tolerance, stage, what}}} with sorted keys.
Tolerance types: exact (integers and strings), abs (with value), rel (with value).
Floats default to rel with [verify] default_float_rel_tol from settings.toml.
"""
import math
from dataclasses import dataclass, field

from formosa.core.io import write_json

SCHEMA = 1


def default_tolerance(value, default_rel: float) -> dict:
    if isinstance(value, bool) or isinstance(value, int) or isinstance(value, str):
        return {"type": "exact"}
    if isinstance(value, float):
        return {"type": "rel", "value": default_rel}
    raise TypeError("A headline number must be an int, float or str, not %s" % type(value).__name__)


@dataclass
class HeadlineNumbers:
    default_rel: float
    numbers: dict = field(default_factory=dict)

    def add(self, key: str, value, unit: str, stage: str, what: str, tolerance: dict | None = None) -> None:
        """Register one number. Adding the same key twice is a programming error."""
        if key in self.numbers:
            raise KeyError("Headline number %s was added twice" % key)
        if hasattr(value, "item") and not isinstance(value, (str, bytes)):
            value = value.item()  # numpy scalar to plain Python
        self.numbers[key] = {
            "value": value, "unit": unit, "stage": stage, "what": what,
            "tolerance": tolerance or default_tolerance(value, self.default_rel),
        }

    def to_dict(self) -> dict:
        return {"schema": SCHEMA, "numbers": {k: self.numbers[k] for k in sorted(self.numbers)}}

    def write(self, path):
        return write_json(self.to_dict(), path)


def values_agree(reference, run, tolerance: dict) -> bool:
    """True when `run` matches `reference` within `tolerance`."""
    kind = tolerance.get("type", "exact")
    if kind == "exact":
        return reference == run
    try:
        a, b = float(reference), float(run)
    except (TypeError, ValueError):
        return False
    if math.isnan(a) and math.isnan(b):
        return True
    if kind == "abs":
        return abs(a - b) <= float(tolerance["value"])
    if kind == "rel":
        return math.isclose(a, b, rel_tol=float(tolerance["value"]), abs_tol=0.0)
    raise ValueError("Unknown tolerance type %r" % kind)
