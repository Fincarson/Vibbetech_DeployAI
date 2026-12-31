"""Error types. Each carries the exit code the command line returns for it.

Exit 2: a problem with the input, the environment or a locked file (plain-English message).
Exit 3: one of our own invariants broke, or the run tried to reach the network.
"""


class FormosaError(Exception):
    """Base class. `exit_code` is what run.py returns; the message tells the reader what to do."""

    exit_code = 3


class InputError(FormosaError):
    """A judge's input is missing or wrong (data folder, notes file, arguments)."""

    exit_code = 2


class LockedFileError(FormosaError):
    """A file we must write or move is held open by another program (Excel, usually)."""

    exit_code = 2


class EnvironmentProblem(FormosaError):
    """The Python or the installed packages cannot run the pipeline."""

    exit_code = 2


class InvariantError(FormosaError):
    """One of our own checks failed. The message shows the offending rows."""

    exit_code = 3


class OfflineViolation(FormosaError):
    """Something tried to reach the network during an offline run."""

    exit_code = 3
