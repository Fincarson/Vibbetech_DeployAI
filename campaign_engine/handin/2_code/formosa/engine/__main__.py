"""Team tool: write the example and must-refuse briefs (deterministic; a test regenerates them byte for byte).

python -m formosa.engine make-briefs    rewrites 2_code/briefs/brief_template.xlsx, briefs/examples/*.xlsx and
                                        briefs/must_refuse/*.xlsx from the values in formosa.engine.brief.
"""
import argparse
import sys
from pathlib import Path

from formosa.config import load_settings
from formosa.core.errors import FormosaError
from formosa.engine import brief, offers
from formosa.paths import Paths

TEMPLATE = "brief_template.xlsx"
EXAMPLES, REFUSE = "examples", "must_refuse"


def make_briefs(folder=None) -> dict:
    cfg = load_settings()
    cat = offers.catalogue(cfg)
    base = Path(folder) if folder else Paths.resolve().code_dir / "briefs"
    written = []
    written.append(brief.write_form(base / TEMPLATE, cfg, cat, overwrite=True))
    for brief_id, values in brief.EXAMPLES.items():
        written.append(brief.write_form(base / EXAMPLES / (brief_id + ".xlsx"), cfg, cat, brief.example_values(brief_id, values), overwrite=True))
    for brief_id, (values, _) in brief.MUST_REFUSE.items():
        written.append(brief.write_form(base / REFUSE / (brief_id + ".xlsx"), cfg, cat, brief.example_values(brief_id, values), overwrite=True))
    return {"folder": str(base), "files": [p.name for p in written]}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m formosa.engine", description="Campaign engine team tools (offline).")
    sub = parser.add_subparsers(dest="command")
    mk = sub.add_parser("make-briefs", help="rewrite the example and must-refuse briefs")
    mk.add_argument("--folder", metavar="DIR", help="write here instead of 2_code/briefs")
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 2
    try:
        result = make_briefs(args.folder)
        print("Wrote %d brief files into briefs/: %s" % (len(result["files"]), ", ".join(result["files"])))
        return 0
    except FormosaError as exc:
        print(str(exc))
        return exc.exit_code


if __name__ == "__main__":
    sys.exit(main())
