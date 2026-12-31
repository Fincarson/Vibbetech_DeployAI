"""The stage registry and the run loop.

STAGES lists (name, part, function, reads, writes); reads and writes are keys in ctx.tables, so stages hand
DataFrames to each other in memory. PLANNED lists the stages later parts add, printed as "not built yet".
run_pipeline() does one whole run: logging, environment check, network block, stages, the audit logs, the output
index (00_index.csv), headline numbers, manifest. The log file handler is always closed in a finally.
"""
import datetime as dt
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path

from formosa import config as config_module
from formosa.context import RunContext
from formosa.core.errors import FormosaError, InputError, InvariantError
from formosa.core.offline import block_network
from formosa.envcheck import check as check_environment
from formosa.index import INDEX_FILE, build_index
from formosa.manifest import build_manifest, hash_folder
from formosa.runlog import get_logger, start_run_log, status_line, stop_run_log
from formosa.stages import analysis, clean, engine, inventory, notes, pilot, sizing


@dataclass(frozen=True)
class Stage:
    name: str
    part: int
    function: object
    reads: tuple
    writes: tuple


STAGES = [
    Stage("inventory", 0, inventory.run, inventory.READS, inventory.WRITES),
    Stage("clean", 2, clean.run, clean.READS, clean.WRITES),
    Stage("notes", 3, notes.run, notes.READS, notes.WRITES),
    Stage("analysis", 3, analysis.run, analysis.READS, analysis.WRITES),
    Stage("sizing", 4, sizing.run, sizing.READS, sizing.WRITES),
    Stage("engine", 5, engine.run, engine.READS, engine.WRITES),
    Stage("pilot", 6, pilot.run, pilot.READS, pilot.WRITES),
]

PLANNED = []


@dataclass
class StageResult:
    name: str
    part: int
    status: str
    seconds: float = 0.0
    rows_in: int | None = None
    rows_out: int | None = None
    files: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"name": self.name, "part": self.part, "status": self.status, "seconds": self.seconds,
                "rows_in": self.rows_in, "rows_out": self.rows_out, "files": list(self.files)}


@dataclass
class RunOutcome:
    out_dir: Path
    stages: list
    headline: dict
    manifest: dict
    env: object


def new_run_dir(reruns: Path, now: dt.datetime) -> Path:
    base = reruns / now.strftime("run_%Y-%m-%d_%H%M%S")
    candidate = base
    n = 1
    while candidate.exists():
        n += 1
        candidate = base.with_name(base.name + "_%d" % n)
    return candidate


def prepare_out_dir(out_dir) -> Path:
    out_dir = Path(out_dir).resolve()
    if out_dir.exists() and any(out_dir.iterdir()):
        raise InputError("The output folder %s is not empty. Use a new or empty folder for --out." % out_dir.name)
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def write_audit_logs(ctx) -> None:
    """One cleaning log and one merge log per part that recorded steps (02_cleaning_log.csv, 02_merge_log.csv),
    in the order the steps ran."""
    for log, name in ((ctx.cleaning_log, "cleaning_log"), (ctx.merge_log, "merge_log")):
        for part in log.parts():
            ctx.current_stage, ctx.current_part = "run", part
            ctx.write_table(name, log.to_frame(part), sort_by="step_no")


def run_pipeline(paths, out_dir: Path, new_notes=None, arguments=None) -> RunOutcome:
    """Run every stage into `out_dir` (which must exist and be empty). Raises FormosaError subclasses."""
    started = dt.datetime.now()
    logger = get_logger()
    handler = start_run_log(out_dir, paths.handin_dir)
    try:
        logger.debug("run started %s in %s", started.isoformat(timespec="seconds"), paths.rel(out_dir))
        config = config_module.load_settings()
        ctx = RunContext(paths=paths, config=config, logger=logger, out_dir=out_dir,
                         new_notes=Path(new_notes).resolve() if new_notes else None)

        env = check_environment(paths, config, logger)
        ctx.input_hashes = dict(env.input_hashes)
        logger.info(status_line("Checking inputs", env.summary()))

        results = []
        with block_network():
            for stage in STAGES:
                missing = [key for key in stage.reads if key not in ctx.tables]
                if missing:
                    raise InvariantError("Stage %s needs tables %s, which no earlier stage wrote" % (stage.name, missing))
                ctx.current_stage, ctx.current_part = stage.name, stage.part
                t0 = time.perf_counter()
                counts = stage.function(ctx) or {}
                seconds = round(time.perf_counter() - t0, 3)
                for key in stage.writes:
                    if key not in ctx.tables:
                        raise InvariantError("Stage %s promised table %s but did not write it" % (stage.name, key))
                res = StageResult(stage.name, stage.part, "ok", seconds, counts.get("rows_in"), counts.get("rows_out"),
                                  ctx.files_by_stage(stage.name))
                results.append(res)
                logger.info(status_line("Stage " + stage.name, "ok (%.1f s)" % seconds))
            for name, part in PLANNED:
                results.append(StageResult(name, part, "not built yet (Part %d)" % part))
                logger.info(status_line("Stage " + name, "not built yet (Part %d)" % part))

            write_audit_logs(ctx)
            ctx.current_stage, ctx.current_part = "index", 0
            ctx.write_table(INDEX_FILE, build_index(ctx), sort_by="file")
            ctx.current_stage, ctx.current_part = "run", 0
            ctx.write_run_json("headline_numbers.json", ctx.headline.to_dict())

            ai_outputs = hash_folder(paths.ai_dir) if paths.ai_dir.is_dir() else "not found"
            if isinstance(ai_outputs, dict):
                for rel, sha in ai_outputs.items():
                    ctx.input_hashes["3_ai_outputs/" + rel] = sha
            finished = dt.datetime.now()
            manifest = build_manifest(ctx, started, finished, arguments or {}, results, ai_outputs)
            ctx.write_run_json("run_manifest.json", manifest)
        logger.info("Outputs written to %s", paths.rel(out_dir))
        return RunOutcome(out_dir=out_dir, stages=results, headline=ctx.headline.to_dict(), manifest=manifest, env=env)
    except FormosaError as exc:
        logger.debug("Stopped: %s", exc)  # the command line prints the message once
        logger.debug("%s", traceback.format_exc())
        raise
    except Exception as exc:
        logger.error("Internal error: %s: %s", type(exc).__name__, exc)
        logger.debug("%s", traceback.format_exc())
        exc.formosa_run_dir = paths.rel(out_dir)
        raise
    finally:
        stop_run_log(handler)
