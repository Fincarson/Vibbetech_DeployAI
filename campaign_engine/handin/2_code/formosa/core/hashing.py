"""Hashing helpers. Always SHA-256 through hashlib; never Python's hash(), which changes per process."""
import hashlib
from pathlib import Path


def sha256_file(path) -> str:
    """SHA-256 hex digest of a file's bytes."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    """SHA-256 hex digest of the UTF-8 bytes of `text`, with no other change to the text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def stable_bucket(key: str, salt: str, buckets: int) -> int:
    """Return a bucket in [0, buckets) for `key`, the same on every machine and run."""
    if buckets < 1:
        raise ValueError("buckets must be at least 1")
    digest = hashlib.sha256((salt + ":" + str(key)).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % buckets


def iter_data_files(root):
    """Yield every file under `root` (sorted, relative POSIX path), skipping OS and lock files."""
    root = Path(root)
    for p in sorted(root.rglob("*")):
        if p.is_file() and not is_os_file(p.name):
            yield p.relative_to(root).as_posix(), p


def is_os_file(name: str) -> bool:
    """True for files the operating system or Office drops into folders (never data)."""
    return name in {".DS_Store", "desktop.ini", "Thumbs.db"} or name.startswith("~$") or name.startswith("._")
