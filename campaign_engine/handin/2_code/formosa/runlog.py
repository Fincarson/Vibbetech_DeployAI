"""Logging: console at INFO (plain ASCII) and run_log.txt at DEBUG (UTF-8), with path scrubbing.

Paths in messages are written relative to the hand-in folder by the callers; the formatter also replaces
the hand-in folder, the Python install folder and the home folder with <handin>, <python> and ~ in every
record and traceback, so no absolute path or user name reaches the log.
"""
import logging
import sys
from pathlib import Path

LOGGER_NAME = "formosa"
_roots: list[tuple[str, str]] = []


def configure_scrubbing(handin_dir) -> None:
    """Remember the folders that must never appear in logs."""
    global _roots
    roots = [(Path(handin_dir), "<handin>"), (Path(sys.prefix), "<python>"), (Path(sys.base_prefix), "<python>"),
             (Path.home(), "~")]
    seen = []
    for folder, token in roots:
        for form in (str(folder), folder.as_posix()):
            if form and form not in ("/", ".") and (form, token) not in seen:
                seen.append((form, token))
    # longest first, so a folder inside another is replaced before its parent
    _roots = sorted(seen, key=lambda item: -len(item[0]))


def scrub(text: str) -> str:
    """Replace every known absolute folder with its placeholder (case-insensitive on Windows)."""
    for form, token in _roots:
        if sys.platform == "win32":
            low = text.lower()
            needle = form.lower()
            start = 0
            while True:
                i = low.find(needle, start)
                if i < 0:
                    break
                text = text[:i] + token + text[i + len(form):]
                low = text.lower()
                start = i + len(token)
        else:
            text = text.replace(form, token)
    return text


class _ScrubFormatter(logging.Formatter):
    def __init__(self, fmt, ascii_only=False):
        super().__init__(fmt)
        self.ascii_only = ascii_only

    def format(self, record):
        text = scrub(super().format(record))
        if self.ascii_only:
            text = text.encode("ascii", "replace").decode("ascii")
        return text


class _ConsoleHandler(logging.StreamHandler):
    """Writes to whatever sys.stdout is at the time of the message (pytest swaps it per test)."""

    def __init__(self):
        super().__init__(stream=sys.stdout)

    @property
    def stream(self):
        return sys.stdout

    @stream.setter
    def stream(self, value):
        pass


def get_logger() -> logging.Logger:
    """The pipeline logger with its console handler attached once."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    if not any(isinstance(h, _ConsoleHandler) for h in logger.handlers):
        console = _ConsoleHandler()
        console.setLevel(logging.INFO)
        console.setFormatter(_ScrubFormatter("%(message)s", ascii_only=True))
        logger.addHandler(console)
    return logger


class _LfFileHandler(logging.FileHandler):
    """A FileHandler that writes LF line endings on every platform."""

    def _open(self):
        return open(self.baseFilename, self.mode, encoding=self.encoding, errors=self.errors, newline="\n")


def start_run_log(run_dir, handin_dir) -> logging.Handler:
    """Open run_log.txt in `run_dir` at DEBUG, UTF-8, LF. Return the handler for stop_run_log."""
    configure_scrubbing(handin_dir)
    logger = get_logger()
    handler = _LfFileHandler(Path(run_dir) / "run_log.txt", mode="w", encoding="utf-8")
    handler.setLevel(logging.DEBUG)
    handler.setFormatter(_ScrubFormatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    return handler


def stop_run_log(handler) -> None:
    """Flush, close and remove the file handler so the log file is free at once."""
    logger = get_logger()
    try:
        handler.flush()
    finally:
        logger.removeHandler(handler)
        handler.close()


def status_line(label: str, status: str, width: int = 28) -> str:
    """'Stage inventory ............ ok (0.4 s)' style line for the console."""
    dots = max(1, width - len(label) - 1)
    return "%s %s %s" % (label, "." * dots, status)
