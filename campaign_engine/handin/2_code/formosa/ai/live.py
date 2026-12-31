"""Live mode, off by default: live campaign drafts (run.py brief --live) and live note labels (label-live).

draft_live(request, cfg, schema, limits, cat, outputs_folder, logger, call=None) -> dict:
    sends the versioned prompt and current brand guide, then checks each variant for copy compliance and variety.
    If fewer than two distinct variants pass, the model can repair the draft. Passing variants are saved under
    outputs/<brief_id>_r<N>.json (the next free N) plus <brief_id>_r<N>.record.json (model requested and returned,
    date, prompt version, request hash, tokens, parse and schema result, verdict). Returns the review record.
label_live(paths, cfg, notes_file=None, limit=None, logger=None, call=None) -> dict:
    sends the notes that have no saved label (the requests `prepare` would write), one at a time, with
    prompts/note_labels_v1.md, writes valid lines in the saved-output format to
    note_labels/outputs/live_<YYYY-MM-DD>_<NNNN>.jsonl, validates each line with the existing validator and
    leaves failures "unknown". Returns the counts.
Neither function is imported by the run path.
"""
import datetime as dt
import json
from difflib import SequenceMatcher
from pathlib import Path

from formosa.ai import llm
from formosa.ai.codebook import Codebook
from formosa.ai.outputs import STATUS_VALID, validate_line
from formosa.core.io import write_text
from formosa.engine import checker, drafts, templates

REPAIR_NOTE = ("Your previous answer could not be used: %s. Answer again with one JSON object only, in the exact shape of the schema, with exactly the "
               "slots listed for the channel and every checklist item true.")

LIVE_COPY_DIRECTION = (
    "The engine inserts the approved offer and exact footer. Use the brief's specific idea and audience need to create different "
    "angles across the variants. Change the customer benefit or the question you ask. Avoid generic greetings, vague promises, "
    "or simply rephrasing the same message. For calls, identify Formosa Telecom naturally and ask one useful question. "
    "If a demo support signal is provided, use its reason codes as context only. Do not quote a support note, imply that every "
    "recipient mentioned leaving, or suggest that an offer fixes an unrelated complaint."
)


def _checked_variants(variants, channel, offer, cfg, limits):
    accepted, seen, problems = [], [], []
    for slots in variants:
        fields = templates.assemble(channel, slots, offer, cfg)
        result = checker.check_message(channel, fields, offer, cfg, limits)
        if result.blocked:
            problems.extend(finding.fix for finding in result.findings)
            continue
        wording = " ".join(" ".join(slots[key].casefold().split()) for key in sorted(slots) if key not in ("cta", "close_no_offer"))
        if any(SequenceMatcher(None, wording, earlier).ratio() >= 0.85 for earlier in seen):
            problems.append("The variants repeat the same idea. Use a distinct benefit or discovery question in each.")
            continue
        accepted.append(slots)
        seen.append(wording)
    return accepted, list(dict.fromkeys(problems))


def _extract_json(text: str):
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("no JSON object in the answer")
    return json.loads(text[start:end + 1])


def _next_output_name(folder: Path, brief_id: str) -> str:
    n = 1
    while (folder / ("%s_r%d.json" % (brief_id, n))).exists():
        n += 1
    return "%s_r%d" % (brief_id, n)


def draft_live(request: dict, cfg: dict, schema: dict, limits: dict, cat: dict, outputs_folder, logger=None, call=None) -> dict:
    call = call or llm.call_messages
    version = cfg["llm"]["campaign_prompt_version"]
    prompt = (templates.PROMPTS_DIR / (version + ".md")).read_text(encoding="utf-8")
    system_text = "\n\n".join((prompt, templates.brand_guide(cfg), LIVE_COPY_DIRECTION))
    user_text = drafts.canonical_json(request)
    brief_id = request["brief"]["brief_id"]
    channel = request["channel"]["name"]
    offer = cat[request["offer"]["offer_id"]]
    today = dt.date.today().isoformat()
    record = {"brief_id": brief_id, "request_sha256": request["request_sha256"], "prompt_version": version, "model_requested": cfg["llm"]["model"], "model_returned": "",
              "drafted_on": today, "input_tokens": 0, "output_tokens": 0, "calls": 0, "parse_ok": False, "schema_ok": False, "problems": [], "verdict": "needs review",
              "variants_passed": 0, "variants_total": 0, "file": ""}
    attempts = 1 + int(cfg["llm"]["retries"])
    draft = None
    text = user_text
    for attempt in range(attempts):
        reply = call(system_text, text, cfg)
        record["calls"] += 1
        record["model_returned"] = reply.model
        record["input_tokens"] += reply.input_tokens
        record["output_tokens"] += reply.output_tokens
        try:
            candidate = _extract_json(reply.text)
            record["parse_ok"] = True
        except (ValueError, json.JSONDecodeError) as exc:
            record["parse_ok"] = False
            record["problems"] = ["answer is not JSON (%s)" % exc]
            text = user_text + "\n\n" + REPAIR_NOTE % record["problems"][0]
            continue
        obj = {"request_sha256": request["request_sha256"], "prompt_version": version, "model": reply.model or cfg["llm"]["model"], "drafted_on": today, "draft": candidate}
        problems = drafts.validate_draft(obj, schema, channel, version)
        if problems:
            record["schema_ok"] = False
            record["problems"] = problems
            text = user_text + "\n\n" + REPAIR_NOTE % "; ".join(problems[:3])
            continue
        record["schema_ok"] = True
        accepted, problems = _checked_variants(candidate["variants"], channel, offer, cfg, limits)
        record.update(variants_total=len(candidate["variants"]), variants_passed=len(accepted), problems=problems)
        if len(accepted) < schema["properties"]["variants"]["minItems"]:
            text = user_text + "\n\n" + REPAIR_NOTE % "; ".join(problems[:3])
            continue
        candidate["variants"] = accepted
        draft = obj
        break
    folder = Path(outputs_folder)
    name = _next_output_name(folder, brief_id)
    if draft is None:
        record["verdict"] = "needs review (no usable answer after %d calls)" % record["calls"]
        record["file"] = name + ".record.json"
        write_text(drafts.canonical_json(record), folder / (name + ".record.json"))
        if logger:
            logger.warning("Live draft for %s needs review: %s", brief_id, "; ".join(record["problems"][:3]))
        return record
    passed, total = record["variants_passed"], record["variants_total"]
    record.update({"variants_total": total, "variants_passed": passed, "verdict": "pass" if passed == total else ("blocked" if passed == 0 else "partly blocked"), "file": name + ".json"})
    write_text(drafts.canonical_json(draft), folder / (name + ".json"))
    write_text(drafts.canonical_json(record), folder / (name + ".record.json"))
    if logger:
        logger.info("Live draft for %s saved as %s: %d of %d variants pass (%s)", brief_id, name + ".json", passed, total, record["verdict"])
    return record


def label_one(note, sha, cfg, codebook, call=None):
    """Validate one live label against its source note before accepting it."""
    reply = (call or llm.call_messages)(codebook.prompt_path.read_text(encoding="utf-8"), note, cfg)
    try:
        label = _extract_json(reply.text)
    except (ValueError, json.JSONDecodeError):
        return None
    line = json.dumps({"note_sha256": sha, "prompt_version": codebook.version,
                       "model": reply.model or cfg["llm"]["model"], "labelled_on": dt.date.today().isoformat(),
                       "label": label}, ensure_ascii=False)
    return validate_line(line, codebook, {sha: note}, cfg)


def label_live(paths, cfg: dict, notes_file=None, limit=None, logger=None, call=None, notes_table=None) -> dict:
    """Label the notes without a saved label through the API, one at a time; valid lines are appended to a live_ file."""
    from formosa.ai.__main__ import NOTE_LABELS, OUTPUTS, clean_notes_table
    from formosa.ai.outputs import match_outputs, output_files
    from formosa.ai.requests import build_requests

    call = call or llm.call_messages
    codebook = Codebook(cfg["ai"]["note_prompt_version"])
    base = paths.ai_outputs_dir() / NOTE_LABELS
    if notes_table is None:
        import tempfile

        notes_table = clean_notes_table(paths, cfg, tempfile.mkdtemp(prefix="formosa_label_live_"), new_notes=notes_file)
    requests, _ = build_requests(notes_table, cfg)
    _, labels, _ = match_outputs(output_files(base / OUTPUTS), notes_table, codebook, cfg)
    done = set(labels["note_sha256"])
    todo = [r for r in requests if r["note_sha256"] not in done]
    if limit:
        todo = todo[:int(limit)]
    today = dt.date.today().isoformat()
    n = 1
    while (base / OUTPUTS / ("live_%s_%04d.jsonl" % (today, n))).exists():
        n += 1
    out_path = base / OUTPUTS / ("live_%s_%04d.jsonl" % (today, n))
    lines, counts = [], {"sent": 0, "valid": 0, "invalid": 0, "unknown_left": 0}
    for r in todo:
        result = label_one(r["note"], r["note_sha256"], cfg, codebook, call)
        counts["sent"] += 1
        if result is not None and result.status == STATUS_VALID:
            counts["valid"] += 1
            lines.append(json.dumps(result.record, ensure_ascii=False))
        else:
            counts["invalid"] += 1
            if logger and result is not None:
                logger.warning("Live label rejected (%s): %s", result.status, "; ".join(result.problems[:2]))
    counts["unknown_left"] = len(todo) - counts["valid"]
    if lines:
        write_text("".join(x + "\n" for x in lines), out_path)
        counts["file"] = out_path.name
    if logger:
        logger.info("Live labels: %d sent, %d valid, %d invalid (left unknown)", counts["sent"], counts["valid"], counts["invalid"])
    return counts
