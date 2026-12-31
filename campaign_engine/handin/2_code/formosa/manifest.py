"""run_manifest.json: what ran, on what, with which inputs, and what came out. Keys sorted.

Fields: started, finished, duration_s, formosa_version, code_sha256 (run.py and formosa/**/*.py, LF-normalised),
settings_sha256 (settings.toml), python_version, platform {system, machine},
packages {name: version}, seed, arguments (paths relative to the hand-in folder), inputs {relative
path: sha256}, ai_outputs ("not found" or a file list with hashes), outputs {file: {bytes, sha256, rows,
kind, stage}}, stages [{name, part, status, seconds, rows_in, rows_out, files}].
"""
import datetime as dt
import hashlib
import platform
from importlib import metadata

import formosa
from formosa.config import SETTINGS_PATH
from formosa.core.hashing import iter_data_files, sha256_file


def package_versions(requirements_file) -> dict:
    """Installed version of every package pinned in requirements.txt ('missing' when not installed)."""
    versions = {}
    for name in pinned_names(requirements_file):
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = "missing"
    return versions


def pinned_names(requirements_file) -> dict:
    """{package name: pinned version} from a requirements file with `name==version` lines."""
    pins = {}
    if not requirements_file.is_file():
        return pins
    for line in requirements_file.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith("-") or "==" not in line:
            continue
        name, rest = line.split("==", 1)
        version = rest.split(";", 1)[0].strip()
        pins[name.strip()] = version
    return pins


def hash_folder(folder) -> dict:
    """{relative path: sha256} of every file under `folder`, OS files skipped."""
    return {rel: sha256_file(p) for rel, p in iter_data_files(folder)}


def _text_sha256(paths_in_order) -> str:
    """SHA-256 over the LF-normalised text of several files, so Windows and Mac checkouts agree."""
    h = hashlib.sha256()
    for path in paths_in_order:
        h.update(path.read_bytes().replace(b"\r\n", b"\n"))
        h.update(b"\0")
    return h.hexdigest()


def code_sha256(paths) -> str:
    """One hash of run.py and every .py file under formosa/, in path order."""
    files = [paths.code_dir / "run.py"] + sorted(p for p in (paths.code_dir / "formosa").rglob("*.py") if "__pycache__" not in p.parts)
    return _text_sha256([p for p in files if p.is_file()])


def settings_sha256() -> str:
    """The hash of settings.toml (LF-normalised)."""
    return _text_sha256([SETTINGS_PATH])


def build_manifest(ctx, started: dt.datetime, finished: dt.datetime, arguments: dict, stages: list,
                   ai_outputs) -> dict:
    return {
        "started": started.isoformat(timespec="seconds"),
        "finished": finished.isoformat(timespec="seconds"),
        "duration_s": round((finished - started).total_seconds(), 3),
        "formosa_version": formosa.__version__,
        "code_sha256": code_sha256(ctx.paths),
        "settings_sha256": settings_sha256(),
        "python_version": platform.python_version(),
        "platform": {"system": platform.system(), "machine": platform.machine()},
        "packages": package_versions(ctx.paths.requirements_file),
        "seed": int(ctx.config["run"]["seed"]),
        "arguments": arguments,
        "inputs": dict(sorted(ctx.input_hashes.items())),
        "ai_outputs": ai_outputs,
        "outputs": {o.name: {"bytes": o.bytes, "sha256": o.sha256, "rows": o.rows, "kind": o.kind, "stage": o.stage}
                    for o in sorted(ctx.outputs, key=lambda o: o.name)},
        "stages": [s.to_dict() for s in stages],
    }
