"""Drafting requests and saved AI drafts (3_ai_outputs/campaign_drafts/): build, hash, read, validate, assemble.

build_request(brief, audience, offer, channel, cfg, limits, reason_counts) -> dict: exactly what the model is
    given besides the prompt file: the brief fields (minus the marketer's name and the funding), the audience rule in plain
    English with its sample and full-scale counts and the top reasons (aggregates only; never a sub_id or note
    text), the offer id and its customer wording, the channel and its slot limits, prompt_version, and
    request_sha256 (the SHA-256 of the canonical JSON of everything else, sorted keys, LF).
request_sha256(request) -> str.
write_request(request, folder) / write_manifest(requests, cfg, folder): requests/<brief_id>.json and
    requests/manifest.json (prompt_version, prompt_sha256, counts). Never touches outputs/.
validate_draft(obj, schema, channel, version) -> list of problems (plain code, no extra package): top keys,
    prompt_version, variants two to three with exactly the channel's slots, strings within maxLength,
    reason_for_segment, benefit_matched_to_reason, checklist all true.
saved_drafts(folder, brief_id) -> [(file name, obj or None, problems)] in file-name order (outputs/<brief_id>_r*.json).
assemble_variants(drafts, request_sha, channel, offer, objective, cfg, limits, schema) -> DraftOutcome:
    the variants of every valid draft whose request_sha256 matches, in file order, each assembled with the
    code lines and checked; the first passing variant is recommended; copy_source names the file or
    "template:<objective>" when no valid draft matches (needs_live_run True).
"""
import json
from dataclasses import dataclass, field
from pathlib import Path

from formosa.core.hashing import sha256_text
from formosa.core.io import write_text
from formosa.engine import checker, templates

REQUESTS, OUTPUTS = "requests", "outputs"
DRAFTS_DIR = "campaign_drafts"
TOP_KEYS = ("request_sha256", "prompt_version", "model", "drafted_on", "draft")
CUSTOMER_PATTERNS = ("SUB", "TCK")


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def request_sha256(request: dict) -> str:
    body = {k: v for k, v in request.items() if k != "request_sha256"}
    return sha256_text(canonical_json(body))


def build_request(brief: dict, audience, offer, channel: str, cfg: dict, limits: dict, reason_counts: dict | None = None) -> dict:
    from formosa.engine.brief import NOT_FOR_MODEL

    version = cfg["llm"]["campaign_prompt_version"]
    fields = {k: v for k, v in brief.items() if k not in NOT_FOR_MODEL}
    aud = None
    if audience is not None:
        ratio = int(cfg["facts"]["sample_ratio"]["value"])
        aud = {"audience_id": audience.audience_id, "rule_plain": audience.rule_plain, "customers_sample": audience.customers_sample,
               "customers_at_scale": int(round(audience.scale(ratio)[0])), "priority_rule": audience.priority_rule,
               "top_reasons": dict(sorted((reason_counts or {}).items()))}
    shape = templates.CHANNEL_SHAPES[channel]
    request = {
        "brief": fields,
        "audience": aud or {"audience_id": "", "rule_plain": "people who are not customers yet, reached through %s" % channel, "customers_sample": 0,
                            "customers_at_scale": 0, "priority_rule": "", "top_reasons": {}},
        "offer": {"offer_id": offer.offer_id, "name": offer.name, "customer_gets": offer.customer_gets},
        "channel": {"name": channel, "slots": {slot: int(limits.get(slot, 0)) for slot in shape["model_slots"]}},
        "prompt_version": version,
    }
    if cfg.get("demo_support_signal"):
        request["demo_support_signal"] = cfg["demo_support_signal"]
    request["request_sha256"] = request_sha256(request)
    return request


def customer_data_in(text: str) -> list:
    """Customer id patterns found in a text (a request must hold none)."""
    import re

    return re.findall(r"\b(?:SUB|TCK|CT)\d{6,7}\b", text)


def write_request(request: dict, folder) -> Path:
    folder = Path(folder)
    return write_text(canonical_json(request), folder / (request["brief"]["brief_id"] + ".json"))


def write_manifest(requests: list, cfg: dict, prompt_sha: str, folder) -> dict:
    manifest = {
        "prompt_version": cfg["llm"]["campaign_prompt_version"],
        "prompt_file": "2_code/prompts/%s.md" % cfg["llm"]["campaign_prompt_version"],
        "schema_file": "2_code/prompts/%s.schema.json" % cfg["llm"]["campaign_prompt_version"],
        "prompt_sha256": prompt_sha,
        "requests": len(requests),
        "request_files": [r["brief"]["brief_id"] + ".json" for r in requests],
        "request_hashes": {r["brief"]["brief_id"]: r["request_sha256"] for r in requests},
        "output_file_format": {"request_sha256": "copied from the request", "prompt_version": cfg["llm"]["campaign_prompt_version"], "model": "model id",
                               "drafted_on": "YYYY-MM-DD", "draft": "the JSON object the prompt file asks for"},
    }
    write_text(canonical_json(manifest), Path(folder) / "manifest.json")
    return manifest


def prompt_sha256(version: str, prompts_dir=None) -> str:
    path = Path(prompts_dir or templates.PROMPTS_DIR) / (version + ".md")
    return sha256_text(path.read_text(encoding="utf-8").replace("\r\n", "\n"))


# ---------------------------------------------------------------- validation

def validate_draft(obj, schema: dict, channel: str, version: str) -> list:
    problems = []
    if not isinstance(obj, dict):
        return ["the file is not a JSON object"]
    missing = [k for k in TOP_KEYS if k not in obj]
    if missing:
        problems.append("missing %s" % ", ".join(missing))
    if obj.get("prompt_version") != version:
        problems.append("prompt_version %r is not %s" % (obj.get("prompt_version"), version))
    if not isinstance(obj.get("model"), str) or not obj.get("model"):
        problems.append("model is missing")
    import re

    if not isinstance(obj.get("drafted_on"), str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", obj.get("drafted_on", "")):
        problems.append("drafted_on is not a YYYY-MM-DD date")
    draft = obj.get("draft")
    if not isinstance(draft, dict):
        return problems + ["draft is not a JSON object"]
    props = schema["properties"]
    required = schema.get("required", [])
    for key in required:
        if key not in draft:
            problems.append("draft is missing %s" % key)
    extra = [k for k in draft if k not in props]
    if extra:
        problems.append("draft has unexpected keys %s" % ", ".join(sorted(extra)))
    variants = draft.get("variants")
    vspec = props["variants"]
    slots = schema["x-channel-slots"].get(channel)
    if slots is None:
        problems.append("channel %r has no slot list in the schema" % channel)
        slots = []
    if not isinstance(variants, list):
        problems.append("variants is not a list")
    else:
        if not (int(vspec["minItems"]) <= len(variants) <= int(vspec["maxItems"])):
            problems.append("variants has %d items; %d to %d allowed" % (len(variants), int(vspec["minItems"]), int(vspec["maxItems"])))
        limits = templates.slot_limits(schema)
        for i, v in enumerate(variants, start=1):
            if not isinstance(v, dict):
                problems.append("variant %d is not an object" % i)
                continue
            if sorted(v) != sorted(slots):
                problems.append("variant %d has slots %s; the %s shape needs exactly %s" % (i, ", ".join(sorted(v)), channel, ", ".join(slots)))
            for slot, text in v.items():
                if not isinstance(text, str) or not text.strip():
                    problems.append("variant %d: %s is empty or not text" % (i, slot))
                elif slot in limits and len(text) > limits[slot]:
                    problems.append("variant %d: %s has %d characters; at most %d" % (i, slot, len(text), limits[slot]))
    for key in ("reason_for_segment", "benefit_matched_to_reason"):
        spec = props[key]
        text = draft.get(key)
        if not isinstance(text, str) or not text.strip():
            problems.append("%s is empty or not text" % key)
        elif len(text) > int(spec["maxLength"]):
            problems.append("%s has %d characters; at most %d" % (key, len(text), int(spec["maxLength"])))
    check = draft.get("checklist")
    cspec = props["checklist"]
    if not isinstance(check, dict):
        problems.append("checklist is not an object")
    else:
        for item in cspec["required"]:
            if check.get(item) is not True:
                problems.append("checklist item %s is not true" % item)
        for item in check:
            if item not in cspec["properties"]:
                problems.append("checklist has an unexpected item %s" % item)
    return problems


def saved_drafts(folder, brief_id: str) -> list:
    """[(file name, obj or None, read problems)] for outputs/<brief_id>_r*.json in name order."""
    folder = Path(folder)
    out = []
    if not folder.is_dir():
        return out
    for path in sorted(folder.glob(brief_id + "_r*.json")):
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
            out.append((path.name, obj, []))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            out.append((path.name, None, ["not valid JSON (%s)" % exc]))
    return out


@dataclass
class Variant:
    variant: int
    source: str
    fields: list
    result: object
    recommended: bool = False


@dataclass
class DraftOutcome:
    variants: list = field(default_factory=list)
    copy_source: str = "template"
    needs_live_run: bool = False
    drafts: list = field(default_factory=list)  # (file, status, problems, verdicts)
    recommended: int | None = None


def assemble_variants(drafts: list, request_sha: str, channel: str, offer, objective: str, cfg: dict, limits: dict, schema: dict,
                      with_offer: bool = True) -> DraftOutcome:
    version = cfg["llm"]["campaign_prompt_version"]
    outcome = DraftOutcome()
    number = 0
    for name, obj, problems in drafts:
        if obj is None:
            outcome.drafts.append((name, "unreadable", problems, []))
            continue
        problems = validate_draft(obj, schema, channel, version)
        if problems:
            outcome.drafts.append((name, "schema_failed", problems, []))
            continue
        if obj["request_sha256"] != request_sha:
            outcome.drafts.append((name, "request_hash_mismatch", ["request_sha256 does not match the request rebuilt from today's data"], []))
            continue
        verdicts = []
        for slots in obj["draft"]["variants"]:
            number += 1
            fields = templates.assemble(channel, slots, offer, cfg, source="ai_draft:" + name, with_offer=with_offer)
            res = checker.check_message(channel, fields, offer, cfg, limits, with_offer=with_offer)
            verdicts.append(res.verdict)
            outcome.variants.append(Variant(number, "ai_draft:" + name, fields, res))
        outcome.drafts.append((name, "valid", [], verdicts))
    passing = [v for v in outcome.variants if not v.result.blocked]
    if passing:
        passing[0].recommended = True
        outcome.recommended = passing[0].variant
        outcome.copy_source = "ai_draft"
        return outcome
    # no valid, passing draft: template copy, and a needs-live-run line
    outcome.variants = []  # blocked AI variants are reported in the findings table, not sent
    fields = templates.assemble(channel, templates.template_copy(objective, channel), offer, cfg, source="template:" + objective, with_offer=with_offer)
    res = checker.check_message(channel, fields, offer, cfg, limits, with_offer=with_offer)
    outcome.variants.append(Variant(1, "template:" + objective, fields, res, recommended=not res.blocked))
    outcome.recommended = 1 if not res.blocked else None
    outcome.copy_source = "template:" + objective
    outcome.needs_live_run = True
    return outcome
