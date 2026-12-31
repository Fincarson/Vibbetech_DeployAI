"""Run the shipped notebook from top to bottom with one Python command."""

import argparse
import json
import os
from pathlib import Path

from case_paths import add_case_arguments, resolve_case_data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_case_arguments(parser)
    parser.add_argument("--output", type=Path, help="Output directory (default: Output/formosa-notebook)")
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--new-notes", type=Path, help="A same-column support notes export")
    inputs.add_argument("--raw-only", action="store_true", help="Use the original support tickets only")
    parser.add_argument("--ai-notes", type=Path, help="Saved interpretations JSON")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live-ai", action="store_true", help="Require live DeepSeek mode and an API key")
    mode.add_argument("--offline", action="store_true", help="Replay saved labels even if DEEPSEEK_API_KEY is set")
    parser.add_argument("--ai-limit", type=int, default=50, help="Maximum API requests per live run")
    args = parser.parse_args()
    has_key = bool(os.environ.get("DEEPSEEK_API_KEY", "").strip())
    if args.live_ai and not has_key:
        parser.error("--live-ai requires DEEPSEEK_API_KEY")

    try:
        os.environ["FORMOSA_DATA_DIR"] = str(resolve_case_data(args.data, args.foundation))
    except FileNotFoundError as error:
        parser.error(str(error))
    if args.output is not None:
        os.environ["FORMOSA_OUTPUT_DIR"] = str(args.output.expanduser().resolve())
    os.environ["FORMOSA_AI_MODE"] = "live" if has_key and not args.offline else "offline"
    os.environ["FORMOSA_AI_LIMIT"] = str(args.ai_limit)
    os.environ["FORMOSA_RAW_ONLY"] = "1" if args.raw_only else "0"
    for name, value in (("FORMOSA_NEW_NOTES", args.new_notes), ("FORMOSA_AI_NOTES", args.ai_notes)):
        if value is not None:
            os.environ[name] = str(value.expanduser().resolve())
    os.environ.setdefault("MPLBACKEND", "Agg")

    path = Path(__file__).with_name("Formosa_Telecom_Analysis_v7.ipynb")
    notebook = json.loads(path.read_text(encoding="utf-8"))
    scope = {"__name__": "__main__"}
    for index, cell in enumerate(notebook["cells"], start=1):
        if cell["cell_type"] != "code":
            continue
        source = "".join(cell["source"])
        if source.strip():
            exec(compile(source, f"{path.name}, cell {index}", "exec"), scope)
            # The notebook saves figures and tables. The CLI reports results as text.
            scope["display"] = lambda *args, **kwargs: None
            if "plt" in scope:
                scope["plt"].close("all")


if __name__ == "__main__":
    main()
