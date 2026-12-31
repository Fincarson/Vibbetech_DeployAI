"""Settings: client facts, approved offers and our stated assumptions, read from settings.toml with tomllib.

Every client fact in settings.toml names its source file and a verbatim quote; tests check the quotes.
Helpers: fact(name) -> the value; offer(name) -> the offer table; assumption(name) -> the value.
"""
import tomllib
from pathlib import Path

SETTINGS_PATH = Path(__file__).resolve().parent / "settings.toml"


def load_settings(path=None) -> dict:
    """Parse settings.toml (or `path`) and return it as a dict."""
    with open(path or SETTINGS_PATH, "rb") as fh:
        return tomllib.load(fh)


_SETTINGS = None


def settings() -> dict:
    """The parsed settings, loaded once per process."""
    global _SETTINGS
    if _SETTINGS is None:
        _SETTINGS = load_settings()
    return _SETTINGS


def fact(name: str):
    """The value of a client fact, for example fact('margin') -> 0.6."""
    return settings()["facts"][name]["value"]


def offer(name: str) -> dict:
    """The table of an approved offer, for example offer('data_boost')['cost_twd'] -> 300."""
    return settings()["offers"][name]


def assumption(name: str):
    """One of our stated assumptions, for example assumption('pilot_holdout_share') -> 0.2."""
    return settings()["assumptions"][name]
