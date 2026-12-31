"""Command line: argument parsing and console output only. All logic lives in api.py.

Commands: run (default), verify RUN_DIR [--against DIR], check, brief FILE [--out DIR] [--live] | --template [FILE] |
FILE --recheck (Part 5), make-campaigns and recheck-campaigns (the double-click launchers), pilot-readout (Part 6),
cutoff --date (Part 3).
Exit codes: 0 success or MATCH; 1 verify found differences; 2 input, environment or locked file;
3 internal error (short message here, full traceback in run_log.txt).
"""
import argparse
import os
import platform
import sys

import formosa
from formosa.core.errors import FormosaError
from formosa.runlog import status_line

COMMANDS = ("run", "verify", "check", "brief", "make-campaigns", "recheck-campaigns", "cutoff", "pilot-readout")
THREAD_DEFAULTS = {"OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MPLBACKEND": "Agg"}


def prepare_process() -> None:
    """Single-threaded maths and a headless plot backend, set only when not already set; UTF-8 console."""
    for key, value in THREAD_DEFAULTS.items():
        os.environ.setdefault(key, value)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run.py", description="Formosa pipeline: rebuild every output offline.")
    sub = parser.add_subparsers(dest="command")
    run = sub.add_parser("run", help="rebuild everything into a new folder, then verify against 4_outputs")
    run.add_argument("--new-notes", metavar="FILE", help="a new support-notes CSV with the same columns")
    run.add_argument("--out", metavar="DIR", help="write here instead (must be new or empty)")
    run.add_argument("--data", metavar="DIR", help="raw data folder (default: 2_code/data/raw)")
    run.add_argument("--ai", metavar="DIR", help="saved AI outputs folder (default: AI_Output/campaign_engine)")
    run.add_argument("--publish", action="store_true", help="team only: rebuild, then replace 4_outputs")
    ver = sub.add_parser("verify", help="compare a finished run with 4_outputs")
    ver.add_argument("run_dir", metavar="RUN_DIR")
    ver.add_argument("--against", metavar="DIR", help="compare with this folder instead of 4_outputs")
    sub.add_parser("check", help="environment and input checks only; changes nothing")
    brief = sub.add_parser("brief", help="one brief (an .xlsx form) to one campaign pack; --template writes a blank form; --recheck reruns the checker on an edited pack")
    brief.add_argument("file", metavar="FILE", nargs="?", help="the filled brief form, or the pack to recheck")
    brief.add_argument("--template", action="store_true", help="write a blank brief form (default brief_template.xlsx in the current folder)")
    brief.add_argument("--out", metavar="DIR", help="write the pack under DIR instead of Output/campaign_engine/campaign_packs")
    brief.add_argument("--live", action="store_true", help="draft the wording through the model's API (needs the key in the environment)")
    brief.add_argument("--recheck", action="store_true", help="FILE is a pack whose final_text cells were edited: rerun the checker")
    mk = sub.add_parser("make-campaigns", help="every brief in briefs_in/ without a pack yet to a pack in campaign_packs/ (what make_campaigns.bat and .command run)")
    mk.add_argument("--in", dest="in_dir", metavar="DIR", help="read the briefs from DIR instead of 2_code/briefs_in")
    mk.add_argument("--out", metavar="DIR", help="write the packs under DIR instead of Output/campaign_engine/campaign_packs")
    mk.add_argument("--live", action="store_true", help="draft the wording through the model's API (needs the key in the environment)")
    rc = sub.add_parser("recheck-campaigns", help="recheck every pack in campaign_packs/ whose Messages sheet was edited (what recheck_campaigns.bat and .command run)")
    rc.add_argument("--out", metavar="DIR", help="the packs folder (default Output/campaign_engine/campaign_packs)")
    cutoff = sub.add_parser("cutoff", help="the cutoff tests run inside `run`; see 03_cutoff_tests.csv")
    cutoff.add_argument("--date", required=False)
    ro = sub.add_parser("pilot-readout", help="a live pilot's daily records (CSV) to the weekly scorecard and, from day 90, the readout (Part 6)")
    ro.add_argument("file", metavar="OUTCOMES.csv", help="the daily records: sub_id, campaign_id, stratum, arm, assigned_on, contacted, offer_accepted_on, left_on, returned_on")
    ro.add_argument("--as-of", metavar="YYYY-MM-DD", help="the readout date (default: the latest date in the file)")
    ro.add_argument("--out", metavar="DIR", help="write under DIR instead of Output/campaign_engine/pilot_readouts")
    ro.add_argument("--plan", metavar="FILE", help="the pilot plan (default: 4_outputs/06_pilot_plan.json)")
    return parser


def banner() -> str:
    system = {"Darwin": "macOS"}.get(platform.system(), platform.system())
    return "Formosa pipeline %s  (Python %s, %s)" % (formosa.__version__, platform.python_version(), system)


def main(argv=None) -> int:
    prepare_process()
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or (argv[0] not in COMMANDS and argv[0] not in ("-h", "--help")):
        argv = ["run"] + argv
    args = build_parser().parse_args(argv)
    print(banner())
    try:
        return HANDLERS[args.command](args)
    except FormosaError as exc:
        print(str(exc))
        return exc.exit_code
    except Exception as exc:  # noqa: BLE001 (the traceback is in run_log.txt)
        run_dir = getattr(exc, "formosa_run_dir", None)
        print("Internal error: %s: %s" % (type(exc).__name__, exc))
        if run_dir:
            print("The full traceback is in run_log.txt inside %s. Please send that file to the team." % run_dir)
        else:
            print("Please send the command you ran and this message to the team.")
        return 3


def _run(args) -> int:
    from formosa import api

    result = api.rebuild(out_dir=args.out, data_dir=args.data, ai_dir=args.ai, new_notes=args.new_notes,
                         publish=args.publish)
    if result.published:
        print(result.message)
        return 0
    vr = result.verify
    print(status_line("Verify against " + vr.against, vr.short))
    for line in vr.differences:
        print("  " + line)
    for line in vr.warnings:
        print("  warning: " + line)
    if vr.status == "NOTHING_TO_COMPARE":
        print(vr.summary)
    else:
        print(vr.summary)
        from formosa.verify import REPRODUCE_NOTE

        print(REPRODUCE_NOTE)
    return result.exit_code


def _verify(args) -> int:
    from formosa import api
    from formosa.verify import REPRODUCE_NOTE

    vr = api.verify(args.run_dir, against=args.against)
    print(status_line("Verify against " + vr.against, vr.short))
    for line in vr.differences:
        print("  " + line)
    for line in vr.warnings:
        print("  warning: " + line)
    print(vr.summary)
    if vr.status != "NOTHING_TO_COMPARE":
        print(REPRODUCE_NOTE)
    return vr.exit_code


def _check(args) -> int:
    from formosa import api

    report = api.check_environment()
    print(status_line("Checking inputs", report.summary()))
    print("Python %s (%s), tested range %s to %s%s" % (
        report.python_version, report.platform, report.tested_python[0], report.tested_python[-1],
        "" if report.python_in_tested_range else " (outside the tested range)"))
    if report.package_mismatches:
        print("Package versions differ from requirements.txt: " + "; ".join(report.package_mismatches))
    else:
        print("Package versions match requirements.txt")
    print("Saved AI outputs folder: " + report.ai_dir_status)
    print("Nothing was written.")
    return 0


def _brief(args) -> int:
    from formosa import api

    if args.template:
        path = api.brief_template(args.file)
        print("Blank brief form written: %s. Fill in the value column in Excel, save, then run: python run.py brief %s" % (path.name, path.name))
        return 0
    if not args.file:
        print("Give the brief file: python run.py brief my_brief.xlsx (or --template to get a blank form).")
        return 2
    if args.recheck:
        outcome = api.brief_recheck(args.file)
        print(outcome.message)
        print("Written: " + ", ".join(outcome.files))
        return 0 if outcome.verdict == "pass" else 1
    outcome = api.brief_pack(args.file, out_dir=args.out, live=args.live)
    if outcome.status == "questions":
        print("The brief needs %d answer%s before the engine can build a campaign:" % (len(outcome.questions), "" if len(outcome.questions) == 1 else "s"))
        for i, q in enumerate(outcome.questions, start=1):
            print("  %d. %s" % (i, q))
        print("Written: %s/%s" % (outcome.folder, outcome.files[0]))
        return 1
    if outcome.status == "refused":
        r = outcome.refusal
        print("Brief refused (rule %s): %s" % (r["rule_id"], r["message"]))
        print("Suggested fix: " + r["fix"])
        if r.get("evidence"):
            print("Evidence: " + r["evidence"])
        print("Written: %s/%s" % (outcome.folder, outcome.files[0]))
        return 1
    print(outcome.message)
    print("Files: " + ", ".join(outcome.files))
    return 0 if outcome.verdict == "pass" else 1


def _make_campaigns(args) -> int:
    from formosa import api

    out = api.make_campaigns(in_dir=args.in_dir, out_dir=args.out, live=args.live)
    for line in out.lines:
        print(line)
    print("Briefs: %d made, %d refused, %d with questions, %d skipped, %d could not be read." % (out.made, out.refused, out.questions, out.skipped, out.errors))
    return 0 if not (out.refused or out.questions or out.errors) else 1


def _recheck_campaigns(args) -> int:
    from formosa import api

    out = api.recheck_campaigns(out_dir=args.out)
    for line in out.lines:
        print(line)
    print("Packs: %d pass, %d blocked, %d unchanged or already checked, %d could not be read." % (out.passed, out.blocked, out.skipped, out.errors))
    return 0 if not (out.blocked or out.errors) else 1


def _cutoff(args) -> int:
    print("The cutoff tests run inside `python run.py` at the cutoffs in settings.toml and are written to "
          "03_cutoff_tests.csv; this command is not needed.")
    return 0


def _pilot_readout(args) -> int:
    from formosa import api

    result = api.pilot_readout(args.file, as_of=args.as_of, out_dir=args.out, plan=args.plan)
    print("Pilot readout as of %s: %d rows read (%d quarantined)%s. %s" % (
        result["as_of"], result["rows"], result["quarantined"], " on SIMULATED DATA" if result["simulated"] else "",
        "A harm stop fired: see the scorecard." if result["harm_stop"] else ("The day-90 readout has %d comparisons." % result["readout_rows"] if result["readout_rows"] else "")))
    print("Written to %s: %s" % (result["folder"], ", ".join(result["files"])))
    return 0


HANDLERS = {"run": _run, "verify": _verify, "check": _check, "brief": _brief, "make-campaigns": _make_campaigns, "recheck-campaigns": _recheck_campaigns,
            "cutoff": _cutoff, "pilot-readout": _pilot_readout}
