"""Formosa pipeline: the one command. Run `python run.py` from this folder (or by full path).

The top of this file uses only old Python syntax on purpose, so that a Python older than 3.12 prints a
plain message instead of crashing on an import.
"""
import os
import sys

MIN_PYTHON = (3, 12)
MAX_TESTED_PYTHON = (3, 15)


def python_gate(version_info):
    """Return (exit code or None, message or None) for the running Python."""
    version = "%d.%d.%d" % tuple(version_info[:3])
    if tuple(version_info[:2]) < MIN_PYTHON:
        return 2, ("This needs Python %d.%d to %d.%d; you have %s. Install Python 3.14 from python.org and run again."
                   % (MIN_PYTHON[0], MIN_PYTHON[1], MAX_TESTED_PYTHON[0], MAX_TESTED_PYTHON[1], version))
    if tuple(version_info[:2]) > MAX_TESTED_PYTHON:
        return None, ("Warning: Python %s is newer than the tested range %d.%d to %d.%d. The run continues, but the "
                      "pinned packages were only checked on the tested versions."
                      % (version, MIN_PYTHON[0], MIN_PYTHON[1], MAX_TESTED_PYTHON[0], MAX_TESTED_PYTHON[1]))
    return None, None


def main():
    code, message = python_gate(sys.version_info)
    if message:
        sys.stdout.write(message + "\n")
    if code is not None:
        return code
    for key, value in (("OMP_NUM_THREADS", "1"), ("MKL_NUM_THREADS", "1"), ("OPENBLAS_NUM_THREADS", "1"),
                       ("MPLBACKEND", "Agg")):
        os.environ.setdefault(key, value)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    from formosa.cli import main as cli_main

    return cli_main(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
