"""Stable entry points for the command line now and a web page or app later.

rebuild(out_dir=None, data_dir=None, ai_dir=None, new_notes=None, publish=False) -> RunResult
verify(run_dir, against=None) -> VerifyResult
check_environment(data_dir=None) -> EnvReport
brief_pack(file, out_dir=None, live=False) -> BriefOutcome; brief_template(path=None) -> Path; brief_recheck(pack) -> RecheckOutcome
make_campaigns(in_dir=None, out_dir=None, live=False) -> BatchOutcome; recheck_campaigns(out_dir=None) -> BatchOutcome
pilot_readout(outcomes_file, as_of=None, out_dir=None, plan=None) -> dict
Every result has to_dict() (JSON-ready: no DataFrames, no Path objects). Problems raise FormosaError
subclasses, each with an exit_code and a plain-English message.
"""
import datetime as dt
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

from formosa import config as config_module
from formosa.core.errors import InputError, LockedFileError
from formosa.envcheck import EnvReport
from formosa.envcheck import check as _check_environment
from formosa.paths import Paths
from formosa.pipeline import new_run_dir, prepare_out_dir, run_pipeline
from formosa.runlog import configure_scrubbing, get_logger
from formosa.verify import VerifyResult, verify_run


@dataclass
class RunResult:
    exit_code: int
    status: str
    out_dir: str
    stages: list = field(default_factory=list)
    headline: dict = field(default_factory=dict)
    verify: VerifyResult | None = None
    published: bool = False
    message: str = ""
    warnings: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "exit_code": self.exit_code, "status": self.status, "out_dir": self.out_dir,
            "stages": [dict(s) for s in self.stages], "headline": self.headline,
            "verify": self.verify.to_dict() if self.verify else None, "published": self.published,
            "message": self.message, "warnings": list(self.warnings),
        }


def rebuild(out_dir=None, data_dir=None, ai_dir=None, new_notes=None, publish=False) -> RunResult:
    """Full rebuild into a new folder, then verify against 4_outputs (or publish into it)."""
    if publish and (out_dir or data_dir or ai_dir or new_notes):
        raise InputError("--publish rebuilds the shipped data into 4_outputs, so it cannot be combined with "
                         "--new-notes, --data, --ai or --out. Run --publish on its own.")
    paths = Paths.resolve(data_dir=data_dir, ai_dir=ai_dir)
    configure_scrubbing(paths.handin_dir)
    notes_path = None
    if new_notes:
        notes_path = Path(new_notes).resolve()
        if not notes_path.is_file():
            raise InputError("Cannot find the notes file %s. Give the path to a CSV with the columns of "
                             "support_tickets.csv (ticket_id, sub_id, date, category, free_text_note)." % Path(new_notes).name)
    if out_dir:
        target = prepare_out_dir(out_dir)
    else:
        target = new_run_dir(paths.reruns, dt.datetime.now())
        target.mkdir(parents=True, exist_ok=False)
    arguments = {
        "command": "run", "out": paths.rel(target), "data": paths.data_arg and paths.rel(paths.data_dir),
        "ai": paths.ai_arg and paths.rel(paths.ai_dir), "new_notes": notes_path.name if notes_path else None,
        "publish": bool(publish),
    }
    outcome = run_pipeline(paths, target, new_notes=notes_path, arguments=arguments)
    result = RunResult(exit_code=0, status="ok", out_dir=paths.rel(target), stages=[s.to_dict() for s in outcome.stages],
                       headline=outcome.headline, warnings=list(outcome.env.warnings))
    if publish:
        result.message = _publish(paths, target)
        result.published = True
        result.status = "published"
        return result
    vr = verify_run(target, paths.shipped_dir, paths)
    result.verify = vr
    result.exit_code = vr.exit_code
    result.status = vr.status
    result.message = vr.summary
    return result


def verify(run_dir, against=None) -> VerifyResult:
    """Compare a finished run folder with 4_outputs, or with `against`."""
    paths = Paths.resolve()
    configure_scrubbing(paths.handin_dir)
    run_path = Path(run_dir)
    if not run_path.is_dir():
        raise InputError("Cannot find the run folder %s. Give the folder a rebuild printed as 'Outputs written to'."
                         % paths.rel(run_path))
    return verify_run(run_path, Path(against) if against else paths.shipped_dir, paths)


# ---------------------------------------------------------------- the campaign engine (Part 5)

def brief_pack(file, out_dir=None, live: bool = False):
    """One brief form to one campaign pack (or a refusal or questions). Returns formosa.engine.service.BriefOutcome."""
    from formosa.engine import service

    return service.brief_to_pack(file, out_dir=out_dir, live=live)


def brief_template(path=None) -> Path:
    """Write a blank brief form; refuses to overwrite."""
    from formosa.engine import service

    return service.write_template(path)


def brief_recheck(pack_file):
    """Rerun the checker on an edited pack. Returns formosa.engine.service.RecheckOutcome."""
    from formosa.engine import service

    return service.recheck(pack_file)


def make_campaigns(in_dir=None, out_dir=None, live: bool = False):
    """Every brief in briefs_in/ without a pack yet to a pack in campaign_packs/ (the double-click path). Returns formosa.engine.service.BatchOutcome."""
    from formosa.engine import service

    return service.make_campaigns(in_dir=in_dir, out_dir=out_dir, live=live)


def recheck_campaigns(out_dir=None):
    """Recheck every edited pack in campaign_packs/ (the double-click path). Returns formosa.engine.service.BatchOutcome."""
    from formosa.engine import service

    return service.recheck_campaigns(out_dir=out_dir)


def pilot_readout(outcomes_file, as_of=None, out_dir=None, plan=None) -> dict:
    """A live pilot's daily records to the weekly scorecard and the day-90 readout (Part 6). Returns the files written."""
    from formosa.pilot import readout

    paths = Paths.resolve()
    configure_scrubbing(paths.handin_dir)
    return readout.run_readout(outcomes_file, as_of=as_of, out_dir=out_dir, plan_path=plan, paths=paths)


def check_environment(data_dir=None) -> EnvReport:
    """Environment and input checks only; writes nothing."""
    paths = Paths.resolve(data_dir=data_dir)
    configure_scrubbing(paths.handin_dir)
    return _check_environment(paths, config_module.load_settings(), get_logger())


# ---------------------------------------------------------------- publishing (team only)

def can_move(path: Path) -> bool:
    """On Windows, False when another program holds the file open without allowing delete or rename."""
    if sys.platform != "win32":
        return True
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                     wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    delete_access = 0x00010000
    share_all = 0x1 | 0x2 | 0x4
    open_existing = 3
    handle = kernel32.CreateFileW(str(path), delete_access, share_all, None, open_existing, 0, None)
    invalid = wintypes.HANDLE(-1).value
    if handle in (None, invalid):
        return False
    kernel32.CloseHandle(handle)
    return True


def _publish(paths: Paths, run_dir: Path) -> str:
    """Replace 4_outputs with the new run, never leaving it half replaced and never deleting anything."""
    shipped = paths.shipped_dir
    old_files = sorted(p for p in shipped.iterdir()) if shipped.is_dir() else []
    locked = [p.name for p in old_files if p.is_file() and not can_move(p)]
    if locked:
        raise LockedFileError("Cannot replace %s/%s. Close it (it may be open in Excel) and run again. "
                              "Nothing was changed." % (paths.rel(shipped), locked[0]))
    replaced = None
    if old_files:
        replaced = paths.reruns / dt.datetime.now().strftime("replaced_%Y-%m-%d_%H%M%S")
        n = 1
        while replaced.exists():
            n += 1
            replaced = replaced.with_name(replaced.name.rsplit("_", 1)[0] + "_%d" % n) if n > 2 else replaced.with_name(replaced.name + "_2")
        replaced.mkdir(parents=True)
        for p in old_files:
            shutil.move(str(p), str(replaced / p.name))
    shipped.mkdir(parents=True, exist_ok=True)
    copied = 0
    for p in sorted(run_dir.iterdir()):
        if p.is_file():
            shutil.copy2(p, shipped / p.name)
            copied += 1
    note = " (old files moved to %s)" % paths.rel(replaced) if replaced else ""
    return "Published %d files to %s%s" % (copied, paths.rel(shipped), note)
