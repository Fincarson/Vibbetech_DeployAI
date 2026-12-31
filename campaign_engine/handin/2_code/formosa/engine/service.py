"""The marketer's path: one brief file to one campaign pack, a blank form, or a recheck of an edited pack.

engine_context(paths, cfg, out_dir) -> RunContext with every table the engine reads (the stages before the
    engine run in memory, offline; about a minute).
brief_to_pack(file, out_dir=None, live=False, paths=None) -> BriefOutcome: reads the form, validates it, builds
    the audiences for the brief's first send date, builds the campaign with the saved drafts (or, with live=True,
    a fresh draft through the API saved under AI_Output first), writes the pack into
    <out_dir or Output/campaign_engine/campaign_packs>/<brief_id>/ (a numbered suffix if the folder exists).
    A refusal or questions are written as a Markdown file in the same place and returned.
write_template(path=None) -> Path: a blank brief form (default brief_template.xlsx in the current folder).
recheck(pack_file, paths=None) -> RecheckOutcome: reruns the checker on the edited final_text cells of the
    Messages sheet, rewrites the QA sheet and the decision record in <pack>_recheck.xlsx and .md next to it.
make_campaigns(in_dir=None, out_dir=None, live=False, paths=None) -> BatchOutcome: every brief in briefs_in/ without
    a pack yet (or saved since its last pack) to a pack in campaign_packs/; what make_campaigns.bat and .command run.
recheck_campaigns(out_dir=None, paths=None) -> BatchOutcome: every pack with edited final_text cells and no newer
    recheck file is rechecked; what recheck_campaigns.bat and .command run.
"""
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from formosa import config as config_module
from formosa.context import RunContext
from formosa.core.errors import InputError
from formosa.core.hashing import is_os_file
from formosa.core.io import write_text, write_xlsx
from formosa.engine import audiences as aud_mod
from formosa.engine import brief as brief_mod
from formosa.engine import cache, campaign, checker, drafts, ledger, offers, pack, templates
from formosa.engine.portfolio import Portfolio, safe_id
from formosa.paths import Paths
from formosa.runlog import configure_scrubbing, get_logger

BRIEFS_IN_DIR = "briefs_in"
HOW_TO_FILE = "HOW_TO.txt"
RECHECK_SUFFIX = "_recheck"
KEY_MESSAGE = "Set %s to use --live, or run without --live to get template copy."
NO_BRIEFS_LINE = ("No brief found in %s. Copy briefs/brief_template.xlsx into it, fill in the value column, save, close Excel and run again.")
NO_PACKS_LINE = "No campaign pack found in %s. Make one first (make_campaigns, or python run.py brief FILE.xlsx)."


@dataclass
class BatchOutcome:
    """What a batch command did, one plain line per brief or pack, with counts."""
    lines: list = field(default_factory=list)
    made: int = 0
    refused: int = 0
    questions: int = 0
    skipped: int = 0
    errors: int = 0
    passed: int = 0
    blocked: int = 0

    def to_dict(self) -> dict:
        return {"lines": list(self.lines), "made": self.made, "refused": self.refused, "questions": self.questions, "skipped": self.skipped,
                "errors": self.errors, "passed": self.passed, "blocked": self.blocked}


@dataclass
class BriefOutcome:
    status: str  # pack, refused, questions
    brief_id: str
    folder: str
    files: list = field(default_factory=list)
    message: str = ""
    questions: list = field(default_factory=list)
    refusal: dict | None = None
    verdict: str = ""
    needs_live_run: bool = False
    findings: int = 0
    copy_preview: dict | None = None

    def to_dict(self) -> dict:
        return {"status": self.status, "brief_id": self.brief_id, "folder": self.folder, "files": list(self.files), "message": self.message,
                "questions": list(self.questions), "refusal": self.refusal, "verdict": self.verdict, "needs_live_run": self.needs_live_run, "findings": self.findings}


@dataclass
class RecheckOutcome:
    verdict: str
    files: list
    findings: list
    message: str

    def to_dict(self) -> dict:
        return {"verdict": self.verdict, "files": list(self.files), "findings": list(self.findings), "message": self.message}


def engine_context(paths: Paths, cfg: dict, out_dir, use_cache: bool = True) -> RunContext:
    """The tables the engine needs: read back from 4_outputs when the published run matches this folder exactly
    (formosa.engine.cache), else inventory, clean, notes, analysis and sizing run in memory (their files go to a
    scratch folder, about a minute). ctx.tables_source says which."""
    from formosa.core.offline import block_network
    from formosa.stages import analysis, clean, inventory, notes, sizing

    logger = get_logger()
    ctx = RunContext(paths=paths, config=cfg, logger=logger, out_dir=Path(out_dir))
    if use_cache:
        ok, why = cache.published_run_matches(paths, cfg)
        if ok:
            ctx.tables.update(cache.load_tables(paths))
            ctx.tables_source = cache.SOURCE_PUBLISHED
            logger.info(cache.CACHED_LINE)
            return ctx
        logger.info(cache.REBUILD_LINE, why[:1].upper() + why[1:])
    with block_network():
        for name, part, module in (("inventory", 0, inventory), ("clean", 2, clean), ("notes", 3, notes), ("analysis", 3, analysis), ("sizing", 4, sizing)):
            ctx.current_stage, ctx.current_part = name, part
            module.run(ctx)
    ctx.tables_source = cache.SOURCE_REBUILT
    return ctx


def context_from_tables(paths: Paths, cfg: dict, tables: dict, out_dir) -> RunContext:
    """A RunContext holding given tables (tests use it to run the engine on cached and rebuilt tables alike)."""
    ctx = RunContext(paths=paths, config=cfg, logger=get_logger(), out_dir=Path(out_dir))
    ctx.tables.update(tables)
    return ctx


def _new_folder(base: Path, name: str) -> Path:
    if not safe_id(name):
        raise InputError("Use a brief id of 1 to 100 letters, digits or underscores.")
    n = 1
    while True:
        candidate = base / (name if n == 1 else "%s_%d" % (name, n))
        try:
            candidate.mkdir(parents=True)
            return candidate
        except FileExistsError:
            n += 1


def write_template(path=None, paths=None) -> Path:
    cfg = config_module.load_settings()
    cat = offers.catalogue(cfg)
    target = Path(path) if path else Path.cwd() / "brief_template.xlsx"
    return brief_mod.write_form(target, cfg, cat)


def brief_to_pack(file, out_dir=None, live: bool = False, paths=None, ctx=None, call=None) -> BriefOutcome:
    paths = paths or Paths.resolve(writing_ai=live)
    configure_scrubbing(paths.handin_dir)
    cfg = ctx.config if ctx is not None else config_module.load_settings()
    values = brief_mod.read_form(file)
    brief_id = values.get("brief_id") or Path(file).stem
    if not safe_id(brief_id):
        raise InputError("Use a brief id of 1 to 100 letters, digits or underscores.")
    base = Path(out_dir).resolve() if out_dir else paths.campaign_packs_dir
    if live:
        from formosa.ai import llm

        if call is None and not llm.key_available(cfg):
            raise InputError(KEY_MESSAGE % cfg["llm"]["key_env_var"])
    cat = offers.catalogue(cfg)
    schema = templates.load_schema(cfg["llm"]["campaign_prompt_version"])
    limits = templates.slot_limits(schema)
    result = brief_mod.validate(values, cfg, cat, limits)
    off = brief_mod.switched_off(values, cfg)
    if off is not None and result.refusal is None:
        result.refusal = off
    if result.refusal is not None or result.questions:
        folder = _new_folder(base, brief_id)
        if result.refusal is not None:
            text = pack.refusal_markdown(values, result.refusal)
            path = write_text(text, folder / (brief_id + "_refused.md"))
            return BriefOutcome("refused", brief_id, paths.rel(folder), [path.name], text, refusal=result.refusal.to_dict())
        text = pack.questions_markdown(values, result.questions)
        path = write_text(text, folder / (brief_id + "_questions.md"))
        return BriefOutcome("questions", brief_id, paths.rel(folder), [path.name], text, questions=list(result.questions))
    if ctx is None:
        import tempfile

        scratch = Path(tempfile.mkdtemp(prefix="formosa_brief_"))
        ctx = engine_context(paths, cfg, scratch)
    tables = ctx.tables
    cat = offers.catalogue(cfg, tables["clean.campaigns"])
    offers.add_stop_evidence(cat, tables["analysis.campaign_lift"], tables["analysis.campaign_money"])
    result = brief_mod.validate(values, cfg, cat, limits)  # again, now with the stop evidence filled
    if result.refusal is not None:
        folder = _new_folder(base, brief_id)
        text = pack.refusal_markdown(values, result.refusal)
        path = write_text(text, folder / (brief_id + "_refused.md"))
        return BriefOutcome("refused", brief_id, paths.rel(folder), [path.name], text, refusal=result.refusal.to_dict())
    creative = offers.creative_cost_by_channel(tables["clean.campaigns"])
    first_send = campaign._dates(result.brief, cfg)[0]
    drafts_folder = paths.ai_outputs_dir() / drafts.DRAFTS_DIR / drafts.OUTPUTS
    with Portfolio(base, cfg, brief_id) as portfolio:
        audiences = aud_mod.build(cfg, tables, cat, first_send, portfolio.suppressed)
        if live:
            from formosa.ai import live as live_mod

            camp0 = campaign.build(result, audiences, cat, tables, cfg, limits, schema, drafts_folder, ledger.Ledger(cfg), creative)
            live_mod.draft_live(camp0.sizing["request"], cfg, schema, limits, cat, drafts_folder, ctx.logger, call=call)
        camp = campaign.build(result, audiences, cat, tables, cfg, limits, schema, drafts_folder,
                              portfolio.ledger, creative, portfolio.suppressed)
        portfolio.reserve(camp)
    folder = _new_folder(base, brief_id)
    xlsx, md = pack.write_pack(camp, cfg, folder)
    message = "Campaign pack written to %s: verdict %s%s." % (paths.rel(folder), camp.verdict,
                                                              " (needs a live run: template copy, no saved AI draft for this brief)" if camp.copy.needs_live_run else "")
    n_findings = sum(len(v.result.findings) for v in camp.copy.variants)
    return BriefOutcome("pack", brief_id, paths.rel(folder), [xlsx.name, md.name], message, verdict=camp.verdict,
                        needs_live_run=camp.copy.needs_live_run, findings=n_findings, copy_preview=pack.copy_preview(camp, cfg))


def recheck(pack_file, paths=None) -> RecheckOutcome:
    paths = paths or Paths.resolve()
    configure_scrubbing(paths.handin_dir)
    cfg = config_module.load_settings()
    templates.brand_guide(cfg)
    values, rows = pack.read_pack(pack_file)
    from openpyxl import load_workbook

    wb = load_workbook(pack_file, read_only=True, data_only=True)
    try:
        original_qa = list(wb["QA"].iter_rows(min_row=2, values_only=True)) if "QA" in wb.sheetnames else []
    finally:
        wb.close()
    original = {int(row[0]): (str(row[2]), str(row[3])) for row in original_qa if len(row) >= 4}
    channel = values.get("resolved_channel", "")
    offer_id = values.get("resolved_offer_id", "")
    objective = values.get("objective", "")
    cat = offers.catalogue(cfg)
    if channel not in templates.CHANNEL_SHAPES or offer_id not in cat:
        raise InputError("The pack's Brief sheet names channel %r and offer %r, which the engine does not know; it cannot recheck the messages." % (channel, offer_id))
    offer = cat[offer_id]
    schema = templates.load_schema(cfg["llm"]["campaign_prompt_version"])
    limits = templates.slot_limits(schema)
    shape = templates.CHANNEL_SHAPES[channel]
    by_variant = {}
    for r in rows:
        by_variant.setdefault(int(float(r["variant"])), []).append(r)
    message_rows, findings, qa_rows, verdicts = [], [], [], []
    for number in sorted(by_variant):
        rs = by_variant[number]
        source = next((r["source"] for r in rs if str(r["source"]).startswith(("ai_draft", "template"))), "edited")
        with_offer = any(r["field"] == templates.OFFER_LINE for r in rs)
        slots = {}
        for r in rs:
            if r["field"] in shape["model_slots"] and r["field"] != shape.get("body_field", "body"):
                slots[r["field"]] = str(r["final_text"] if str(r["final_text"]).strip() else r["text"])
            elif r["field"] in shape["model_slots"]:
                slots[r["field"]] = str(r["final_text"] if str(r["final_text"]).strip() else r["text"])
        fields = templates.assemble(channel, slots, offer if with_offer else None, cfg, source="edited", with_offer=with_offer)
        edited_code = [r for r in rs if r["field"] in (templates.OFFER_LINE, templates.FOOTER) and str(r["final_text"]).strip() and r["final_text"] != r["text"]]
        for r in edited_code:
            fields = [(f, (r["final_text"] if f == r["field"] else t), s) for f, t, s in fields]
        res = checker.check_message(channel, fields, offer if with_offer else None, cfg, limits, with_offer=with_offer)
        verdicts.append(res.verdict)
        for f, t, s in fields:
            message_rows.append({"variant": number, "field": f, "text": t, "source": s if s != "edited" else source + " (edited)", "verdict": res.verdict,
                                 "recommended": False, "final_text": t if s != "assembled" else ""})
        for x in res.findings:
            findings.append({"variant": number, "rule_id": x.rule_id, "severity": x.severity, "field": x.field, "matched": x.matched, "fix": x.fix})
    passing = [n for n, v in zip(sorted(by_variant), verdicts) if v == checker.PASS]
    edited = {int(float(r["variant"])) for r in rows if str(r["final_text"]).strip() and r["final_text"] != r["text"]}
    blocked_edits = [n for n, v in zip(sorted(by_variant), verdicts) if v != checker.PASS and n in edited]
    for r in message_rows:
        r["recommended"] = bool(passing) and r["variant"] == passing[0]
    # blocked when an edited variant fails, or when no variant passes at all
    verdict = checker.PASS if (passing and not blocked_edits) else checker.BLOCKED
    today = cfg["facts"]["today"]["value"].isoformat()
    for no, name, how in checker.QA_ITEMS:
        if no in (1, 2, 7, 8):
            relevant = {1: ("footer", "footer_in_slot"), 2: ("banned_claim", "absolute"), 7: ("number", "contact"),
                        8: ("english_only", "money_format", "terminology", "exclamation_stacking", "offer_line_missing", "offer_line", "free_outside_offer", "other_offer_named",
                            "unapproved_offer", "dash", "stock_phrase", "slot_length", "cannot_verify")}[no]
            hits = [f for f in findings if f["rule_id"] in relevant and f["variant"] in passing] if passing else [f for f in findings if f["rule_id"] in relevant]
            status = "pass" if passing and not hits else "fail"
            detail = "rechecked on the edited text: %d findings on %s" % (len(hits), "the passing variants" if passing else "every variant")
        elif no == 14:
            status, detail = "manual", "approver and date blank until the marketer signs the decision record"
        else:
            status, detail = original.get(no, ("fail", "Original campaign check is missing; rebuild the pack."))
        qa_rows.append({"item_no": no, "item": name, "status": status, "detail": detail, "how": how})
    if any(q["status"] == "fail" for q in qa_rows):
        verdict = checker.BLOCKED
    record = [("record_id", "%s_recheck_%s" % (values.get("campaign_id", ""), today)), ("brief_id", values.get("brief_id", "")), ("campaign_id", values.get("campaign_id", "")),
              ("offer_id", offer_id), ("channel", channel), ("verdict", verdict), ("copy_source", "edited by the marketer, rechecked"),
              ("replaces", "%s_%s" % (values.get("campaign_id", ""), values.get("brief_date", ""))), ("approver", ""), ("approved_on", ""), ("written_on", today)]
    src = Path(pack_file)
    folder = src.parent
    name = src.stem + "_recheck"
    sheets = {"Summary": pd.DataFrame([("campaign", values.get("campaign_id", "")), ("verdict", verdict), ("recheck of", src.name),
                                       ("findings", "; ".join("variant %d %s on %s: %s" % (f["variant"], f["rule_id"], f["field"], f["matched"]) for f in findings) or "none")],
                                      columns=["item", "value"]),
              "Brief": pd.DataFrame(list(values.items()), columns=["field", "value"]),
              "Messages": pd.DataFrame(message_rows, columns=["variant", "field", "text", "source", "verdict", "recommended", "final_text"]),
              "Findings": pd.DataFrame(findings, columns=["variant", "rule_id", "severity", "field", "matched", "fix"]),
              "QA": pd.DataFrame(qa_rows, columns=["item_no", "item", "status", "detail", "how"]),
              "Decision record": pd.DataFrame(record, columns=["field", "value"])}
    xlsx = write_xlsx(sheets, folder / (name + ".xlsx"))
    lines = ["# Recheck of %s" % src.name, "", "Verdict: %s" % verdict, ""]
    if findings:
        lines.append("Findings:")
        lines.extend("- variant %d, %s on %s: %r. Fix: %s" % (f["variant"], f["rule_id"], f["field"], f["matched"], f["fix"]) for f in findings)
    else:
        lines.append("No findings: every rechecked variant passes.")
    lines += ["", "QA:", ""] + ["- %d %s: %s (%s)" % (q["item_no"], q["item"], q["status"], q["detail"]) for q in qa_rows]
    md = write_text("\n".join(lines) + "\n", folder / (name + ".md"))
    message = "Recheck of %s: %s%s" % (src.name, verdict, ("; " + "; ".join("variant %d %s on %s (%s): %s" % (f["variant"], f["rule_id"], f["field"], f["matched"], f["fix"]) for f in findings)) if findings else "")
    return RecheckOutcome(verdict, [xlsx.name, md.name], findings, message)


# ---------------------------------------------------------------- the double-click path (briefs_in and campaign_packs)

def _pack_folders(base: Path, brief_id: str) -> list:
    """The pack folders already written for a brief id (brief_id, brief_id_2, ...), oldest first."""
    if not base.is_dir():
        return []
    folders = [p for p in base.iterdir() if p.is_dir() and (p.name == brief_id or (p.name.startswith(brief_id + "_") and p.name[len(brief_id) + 1:].isdigit()))]
    return sorted(folders, key=lambda p: (len(p.name), p.name))


def _latest_mtime(folder: Path) -> float:
    times = [p.stat().st_mtime for p in folder.iterdir() if p.is_file()]
    return max(times) if times else folder.stat().st_mtime


def make_campaigns(in_dir=None, out_dir=None, live: bool = False, paths=None) -> BatchOutcome:
    """Every brief (.xlsx) in briefs_in/ that has no pack yet, or was saved after its last pack, becomes a pack in
    campaign_packs/. One plain line per brief: made, refused (with the rule and the fix), questions, skipped, or
    cannot read. Never overwrites a pack; never writes outside campaign_packs/."""
    paths = paths or Paths.resolve(writing_ai=live)
    configure_scrubbing(paths.handin_dir)
    in_dir = Path(in_dir).resolve() if in_dir else paths.code_dir / BRIEFS_IN_DIR
    base = Path(out_dir).resolve() if out_dir else paths.campaign_packs_dir
    out = BatchOutcome()
    if not in_dir.is_dir():
        raise InputError("The folder %s was not found. Create it next to run.py, copy briefs/brief_template.xlsx into it, fill it in and run again."
                         % paths.describe(in_dir))
    files = sorted(p for p in in_dir.iterdir() if p.is_file() and p.suffix.lower() == ".xlsx" and not is_os_file(p.name))
    if not files:
        out.lines.append(NO_BRIEFS_LINE % paths.describe(in_dir))
        return out
    todo = []
    for path in files:
        try:
            values = brief_mod.read_form(path)
        except InputError as exc:
            out.lines.append("cannot read %s: %s" % (path.name, exc))
            out.errors += 1
            continue
        brief_id = values.get("brief_id") or path.stem
        folders = _pack_folders(base, brief_id)
        if folders and _latest_mtime(folders[-1]) >= path.stat().st_mtime:
            out.lines.append("skipped %s: it already has a pack in %s (save the brief again to make a new one)" % (path.name, paths.rel(folders[-1])))
            out.skipped += 1
            continue
        todo.append(path)
    if not todo:
        return out
    cfg = config_module.load_settings()
    import tempfile

    ctx = engine_context(paths, cfg, Path(tempfile.mkdtemp(prefix="formosa_briefs_")))
    for path in todo:
        try:
            outcome = brief_to_pack(path, out_dir=base, live=live, paths=paths, ctx=ctx)
        except InputError as exc:
            out.lines.append("cannot process %s: %s" % (path.name, exc))
            out.errors += 1
            continue
        if outcome.status == "pack":
            out.made += 1
            out.lines.append("made %s: pack in %s (verdict %s%s)" % (path.name, outcome.folder, outcome.verdict,
                                                                    "; needs a live run: template copy" if outcome.needs_live_run else ""))
        elif outcome.status == "refused":
            out.refused += 1
            r = outcome.refusal
            out.lines.append("refused %s (rule %s): %s Fix: %s. Written: %s/%s" % (path.name, r["rule_id"], r["message"], r["fix"], outcome.folder, outcome.files[0]))
        else:
            out.questions += 1
            out.lines.append("questions %s: %s Written: %s/%s" % (path.name, " ".join("%d. %s" % (i, q) for i, q in enumerate(outcome.questions, start=1)),
                                                                outcome.folder, outcome.files[0]))
    return out


def _edited(rows: list) -> bool:
    return any(str(r.get("final_text", "")).strip() and str(r.get("final_text")) != str(r.get("text")) for r in rows)


def recheck_campaigns(out_dir=None, paths=None) -> BatchOutcome:
    """Recheck every pack in campaign_packs/ whose Messages sheet holds edited final_text cells and has no recheck
    newer than the pack. One line per pack: pass, blocked, unchanged, already checked, or cannot read."""
    paths = paths or Paths.resolve()
    configure_scrubbing(paths.handin_dir)
    base = Path(out_dir).resolve() if out_dir else paths.campaign_packs_dir
    out = BatchOutcome()
    packs = sorted(p for p in base.rglob("*.xlsx") if p.is_file() and not is_os_file(p.name) and not p.stem.endswith(RECHECK_SUFFIX)) if base.is_dir() else []
    if not packs:
        out.lines.append(NO_PACKS_LINE % paths.describe(base))
        return out
    for path in packs:
        try:
            _, rows = pack.read_pack(path)
        except InputError as exc:
            out.lines.append("cannot read %s: %s" % (paths.rel(path), exc))
            out.errors += 1
            continue
        if not _edited(rows):
            out.lines.append("unchanged %s: no edited final_text cells on the Messages sheet" % paths.rel(path))
            out.skipped += 1
            continue
        recheck_file = path.with_name(path.stem + RECHECK_SUFFIX + ".xlsx")
        if recheck_file.is_file() and recheck_file.stat().st_mtime >= path.stat().st_mtime:
            out.lines.append("already checked %s: %s is newer than the pack (save the pack again to recheck)" % (paths.rel(path), recheck_file.name))
            out.skipped += 1
            continue
        try:
            outcome = recheck(path, paths=paths)
        except InputError as exc:
            out.lines.append("cannot recheck %s: %s" % (paths.rel(path), exc))
            out.errors += 1
            continue
        if outcome.verdict == checker.PASS:
            out.passed += 1
        else:
            out.blocked += 1
        out.lines.append("%s %s: %s. Written: %s" % (outcome.verdict, paths.rel(path), outcome.message, ", ".join(outcome.files)))
    return out
