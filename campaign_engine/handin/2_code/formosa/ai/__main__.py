"""Team tools for the AI steps. Offline unless the command says live; never called by run.py.

python -m formosa.ai prepare [--ai DIR]   write the labelling requests, the consistency sample and the two
                                          hand-label sheets into AI_Output/campaign_engine (or DIR). Deterministic; refuses
                                          to overwrite a filled hand-label sheet; never touches note_labels/outputs.
python -m formosa.ai validate FILE        check one saved output file line by line against the schema and the
                                          notes; prints every problem in plain English; exit 0 when every line
                                          is valid, 1 otherwise.
python -m formosa.ai drafts prepare       write campaign_drafts/requests/<brief_id>.json for the example briefs
                                          and the requests manifest (deterministic; never touches outputs/).
python -m formosa.ai drafts validate FILE check one saved campaign draft: schema, prompt version, request hash
                                          and the checker verdict per variant; writes nothing.
python -m formosa.ai drafts manifest      write campaign_drafts/outputs/manifest.json from every saved draft.
python -m formosa.ai label-live [--notes FILE] [--limit N]   real use only: label the notes without a saved
                                          label through the model's API (needs the key in the environment).
"""
import argparse
import sys
from pathlib import Path

from formosa.ai.codebook import Codebook
from formosa.ai.handlabel import SheetFilledError, draw_sample, write_sheets
from formosa.ai.outputs import STATUS_VALID, validate_line
from formosa.ai.requests import build_requests, consistency_sample, write_jsonl, write_requests
from formosa.config import load_settings
from formosa.context import RunContext
from formosa.core.errors import FormosaError
from formosa.paths import Paths
from formosa.runlog import get_logger
from formosa.stages import clean, inventory

NOTE_LABELS = "note_labels"
REQUESTS = "requests"
OUTPUTS = "outputs"
CONSISTENCY = "consistency"
HAND_LABELS = "hand_labels"
SAMPLE_REQUESTS = "sample_requests.jsonl"
RERUN_OUTPUTS = "rerun_outputs.jsonl"


def clean_notes_table(paths, cfg, out_dir, new_notes=None) -> object:
    """Run inventory and clean in memory (into a scratch folder) and return the clean notes table."""
    ctx = RunContext(paths=paths, config=cfg, logger=get_logger(), out_dir=Path(out_dir), new_notes=Path(new_notes).resolve() if new_notes else None)
    ctx.current_stage, ctx.current_part = "inventory", 0
    inventory.run(ctx)
    ctx.current_stage, ctx.current_part = "clean", 2
    clean.run(ctx)
    return ctx.tables["clean.notes"]


def prepare(ai_dir=None, out_dir=None) -> dict:
    import tempfile

    paths = Paths.resolve(ai_dir=ai_dir, writing_ai=True)
    cfg = load_settings()
    codebook = Codebook(cfg["ai"]["note_prompt_version"])
    scratch = tempfile.mkdtemp(prefix="formosa_prepare_") if out_dir is None else out_dir
    notes = clean_notes_table(paths, cfg, scratch)
    requests, excluded = build_requests(notes, cfg)
    base = paths.ai_outputs_dir() / NOTE_LABELS
    manifest = write_requests(requests, excluded, codebook, cfg, base / REQUESTS)
    sample = consistency_sample(requests, cfg["assumptions"]["consistency_sample_size"], cfg["ai"]["consistency_salt"])
    write_jsonl(sample, base / CONSISTENCY / SAMPLE_REQUESTS)
    (base / OUTPUTS).mkdir(parents=True, exist_ok=True)
    hand = draw_sample(notes, cfg["assumptions"]["hand_label_sample_size"], cfg["ai"]["hand_label_salt"])
    write_sheets(hand, codebook, paths.ai_outputs_dir() / HAND_LABELS)
    if out_dir is None:
        import shutil

        shutil.rmtree(scratch, ignore_errors=True)
    return {"requests": manifest, "consistency_sample": len(sample), "hand_label_sample": len(hand),
            "hand_label_strata": sorted(hand["stratum"].unique().tolist())}


def validate_file(path, ai_dir=None, out_dir=None, notes=None) -> tuple:
    """(problems as text lines, lines read, lines valid). `notes` lets a test pass the clean notes table."""
    import tempfile

    paths = Paths.resolve(ai_dir=ai_dir)
    cfg = load_settings()
    codebook = Codebook(cfg["ai"]["note_prompt_version"])
    if notes is None:
        scratch = tempfile.mkdtemp(prefix="formosa_validate_") if out_dir is None else out_dir
        notes = clean_notes_table(paths, cfg, scratch)
        if out_dir is None:
            import shutil

            shutil.rmtree(scratch, ignore_errors=True)
    notes_by_sha = {}
    for sha, text in zip(notes["note_sha256"], notes["free_text_note"]):
        notes_by_sha.setdefault(sha, text)
    path = Path(path)
    if not path.is_file():
        raise FormosaError("Cannot find %s." % path.name)
    problems = []
    read = valid = 0
    seen = {}
    for number, text in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not text.strip():
            continue
        read += 1
        result = validate_line(text, codebook, notes_by_sha, cfg)
        if result.status == STATUS_VALID:
            valid += 1
            seen.setdefault(result.note_sha256, []).append(number)
        else:
            for p in result.problems:
                problems.append("line %d: %s" % (number, p))
    for sha, numbers in seen.items():
        if len(numbers) > 1:
            problems.append("lines %s: the same note_sha256 %s appears more than once" % (", ".join(map(str, numbers)), sha[:12]))
    return problems, read, valid


# ---------------------------------------------------------------- campaign drafts (Part 5)

def _engine_ctx(paths, cfg):
    import tempfile

    from formosa.engine.service import engine_context

    return engine_context(paths, cfg, tempfile.mkdtemp(prefix="formosa_drafts_"))


def drafts_prepare(ai_dir=None) -> dict:
    from formosa.engine import audiences as aud_mod
    from formosa.engine import brief as brief_mod
    from formosa.engine import campaign, drafts, ledger
    from formosa.stages.engine import briefs_dir, engine_inputs

    paths = Paths.resolve(ai_dir=ai_dir, writing_ai=True)
    cfg = load_settings()
    ctx = _engine_ctx(paths, cfg)
    inputs = engine_inputs(ctx)
    cat, schema, limits, creative = inputs["cat"], inputs["schema"], inputs["limits"], inputs["creative"]
    first_send = campaign._dates({"brief_date": cfg["facts"]["today"]["value"].isoformat(), "run_days": str(int(cfg["facts"]["pilot_days"]["value"]))}, cfg)[0]
    audiences = aud_mod.build(cfg, ctx.tables, cat, first_send)
    folder = paths.ai_outputs_dir() / drafts.DRAFTS_DIR / drafts.REQUESTS
    requests = []
    for path in sorted((briefs_dir(ctx) / "examples").glob("*.xlsx")):
        result = brief_mod.validate(brief_mod.read_form(path), cfg, cat, limits)
        if not result.ok:
            continue
        camp = campaign.build(result, audiences, cat, ctx.tables, cfg, limits, schema, paths.ai_outputs_dir() / drafts.DRAFTS_DIR / drafts.OUTPUTS, ledger.Ledger(cfg), creative)
        drafts.write_request(camp.sizing["request"], folder)
        requests.append(camp.sizing["request"])
    manifest = drafts.write_manifest(requests, cfg, drafts.prompt_sha256(cfg["llm"]["campaign_prompt_version"]), folder)
    (paths.ai_outputs_dir() / drafts.DRAFTS_DIR / drafts.OUTPUTS).mkdir(parents=True, exist_ok=True)
    return manifest


def drafts_validate(file, ai_dir=None) -> tuple:
    """(problems, verdicts per variant) for one saved draft, against the request it names."""
    import json

    from formosa.engine import checker, drafts, offers, templates

    paths = Paths.resolve(ai_dir=ai_dir)
    cfg = load_settings()
    path = Path(file)
    if not path.is_file():
        raise FormosaError("Cannot find %s." % path.name)
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return ["not valid JSON (%s)" % exc.msg], []
    brief_id = path.stem.rsplit("_r", 1)[0]
    req_path = paths.ai_outputs_dir() / drafts.DRAFTS_DIR / drafts.REQUESTS / (brief_id + ".json")
    if not req_path.is_file():
        return ["no request file %s; run `python -m formosa.ai drafts prepare` first" % req_path.name], []
    request = json.loads(req_path.read_text(encoding="utf-8"))
    schema = templates.load_schema(cfg["llm"]["campaign_prompt_version"])
    limits = templates.slot_limits(schema)
    channel = request["channel"]["name"]
    problems = drafts.validate_draft(obj, schema, channel, cfg["llm"]["campaign_prompt_version"])
    if isinstance(obj, dict) and obj.get("request_sha256") != request["request_sha256"]:
        problems.append("request_sha256 does not match requests/%s" % req_path.name)
    if problems:
        return problems, []
    cat = offers.catalogue(cfg)
    offer = cat[request["offer"]["offer_id"]]
    verdicts = []
    for i, slots in enumerate(obj["draft"]["variants"], start=1):
        fields = templates.assemble(channel, slots, offer, cfg, source="ai_draft:" + path.name)
        res = checker.check_message(channel, fields, offer, cfg, limits)
        verdicts.append((i, res.verdict, ["%s on %s: %s" % (f.rule_id, f.field, f.matched) for f in res.findings]))
    return [], verdicts


def drafts_manifest(ai_dir=None) -> dict:
    """outputs/manifest.json: per saved draft file the schema result, the checker verdict and the findings count."""
    import json

    from formosa.core.io import write_text
    from formosa.engine import drafts

    paths = Paths.resolve(ai_dir=ai_dir, writing_ai=True)
    cfg = load_settings()
    folder = paths.ai_outputs_dir() / drafts.DRAFTS_DIR / drafts.OUTPUTS
    files = {}
    for path in sorted(folder.glob("*.json")):
        if path.name == "manifest.json" or path.name.endswith(".record.json"):
            continue
        problems, verdicts = drafts_validate(path, ai_dir=ai_dir)
        files[path.name] = {"schema": "failed" if problems else "ok", "problems": problems, "variants": len(verdicts),
                            "variants_passed": sum(1 for _, v, _ in verdicts if v == "pass"), "findings": sum(len(f) for _, _, f in verdicts),
                            "verdict": "blocked" if problems or any(v != "pass" for _, v, _ in verdicts) else "pass"}
    manifest = {"prompt_version": cfg["llm"]["campaign_prompt_version"], "prompt_sha256": drafts.prompt_sha256(cfg["llm"]["campaign_prompt_version"]), "files": files,
                "drafts": len(files), "drafts_passing": sum(1 for f in files.values() if f["verdict"] == "pass"),
                "variants": sum(f["variants"] for f in files.values()), "variants_passed": sum(f["variants_passed"] for f in files.values())}
    write_text(json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n", folder / "manifest.json")
    return manifest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m formosa.ai", description="AI step tools (offline unless the command says live).")
    sub = parser.add_subparsers(dest="command")
    prep = sub.add_parser("prepare", help="write the labelling requests and the hand-label sheets")
    prep.add_argument("--ai", metavar="DIR", help="saved AI outputs folder (default: AI_Output/campaign_engine)")
    val = sub.add_parser("validate", help="check one saved output file")
    val.add_argument("file", metavar="FILE")
    val.add_argument("--ai", metavar="DIR", help="saved AI outputs folder (default: AI_Output/campaign_engine)")
    dr = sub.add_parser("drafts", help="campaign draft tools: prepare | validate FILE | manifest")
    dr.add_argument("action", choices=["prepare", "validate", "manifest"])
    dr.add_argument("file", metavar="FILE", nargs="?")
    dr.add_argument("--ai", metavar="DIR", help="saved AI outputs folder (default: AI_Output/campaign_engine)")
    lv = sub.add_parser("label-live", help="real use only: label unseen notes through the model's API (needs the key)")
    lv.add_argument("--notes", metavar="FILE", help="a new notes file to include")
    lv.add_argument("--limit", type=int, metavar="N", help="label at most N notes")
    lv.add_argument("--ai", metavar="DIR", help="saved AI outputs folder (default: AI_Output/campaign_engine)")
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 2
    try:
        if args.command == "drafts":
            if args.action == "prepare":
                m = drafts_prepare(ai_dir=args.ai)
                print("Requests: %d briefs (%s); prompt %s, sha256 %s" % (m["requests"], ", ".join(m["request_files"]), m["prompt_version"], m["prompt_sha256"][:12]))
                return 0
            if args.action == "validate":
                if not args.file:
                    print("Give the draft file to validate.")
                    return 2
                problems, verdicts = drafts_validate(args.file, ai_dir=args.ai)
                for p in problems:
                    print("problem: " + p)
                for i, v, findings in verdicts:
                    print("variant %d: %s%s" % (i, v, ("; " + "; ".join(findings)) if findings else ""))
                ok = not problems and all(v == "pass" for _, v, _ in verdicts)
                print("%s: %s" % (Path(args.file).name, "pass" if ok else "blocked"))
                return 0 if ok else 1
            m = drafts_manifest(ai_dir=args.ai)
            print("Manifest: %d drafts, %d pass; %d of %d variants pass" % (m["drafts"], m["drafts_passing"], m["variants_passed"], m["variants"]))
            return 0
        if args.command == "label-live":
            from formosa.ai import llm
            from formosa.ai.live import label_live

            cfg = load_settings()
            if not llm.key_available(cfg):
                print("Set %s to label notes live; the offline run never needs it." % cfg["llm"]["key_env_var"])
                return 2
            counts = label_live(Paths.resolve(ai_dir=args.ai, writing_ai=True), cfg, notes_file=args.notes, limit=args.limit, logger=get_logger())
            print("Live labels: %d sent, %d valid, %d invalid (left unknown)%s" % (counts["sent"], counts["valid"], counts["invalid"],
                                                                                 (", written to " + counts["file"]) if counts.get("file") else ""))
            return 0
        if args.command == "prepare":
            summary = prepare(ai_dir=args.ai)
            req = summary["requests"]
            print("Requests: %d distinct notes covering %d tickets in %d batches of up to %d (excluded: %s)"
                  % (req["distinct_notes"], req["tickets_covered"], req["batches"], req["batch_size"],
                     ", ".join("%s %d" % kv for kv in req["excluded"].items())))
            print("Consistency sample: %d notes. Hand-label sample: %d notes in %d strata."
                  % (summary["consistency_sample"], summary["hand_label_sample"], len(summary["hand_label_strata"])))
            print("Prompt %s, sha256 %s" % (req["prompt_version"], req["prompt_sha256"][:12]))
            return 0
        problems, read, valid = validate_file(args.file, ai_dir=args.ai)
        for line in problems:
            print(line)
        print("%s: %d lines read, %d valid, %d problems" % (Path(args.file).name, read, valid, len(problems)))
        return 0 if not problems else 1
    except SheetFilledError as exc:
        print(str(exc))
        return exc.exit_code
    except FormosaError as exc:
        print(str(exc))
        return exc.exit_code


if __name__ == "__main__":
    sys.exit(main())
