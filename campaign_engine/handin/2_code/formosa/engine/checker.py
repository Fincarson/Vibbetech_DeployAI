"""The gate: a deterministic check of every text field of a message (new, edited or past). Never calls a model.

check_message(channel, fields, offer, cfg, limits=None, with_offer=True, slots=None) -> CheckResult
    fields: list of (field, text, source) rows as templates.assemble builds them (model slots, offer_line,
    footer, and the assembled body). offer: the Offer the message carries (None for a care-only script).
    slots: the wording fields to check instead of the channel's model slots (the audit passes the stored
    headline, body and cta of a past campaign).
    Returns findings (rule_id, severity compliance or house_style, field, matched text, suggested fix),
    verdict ("pass" only with zero findings, else "blocked"), footer_state and the counts the audit reports.
footer_state(body, channel, cfg) -> one of full, short_ok, short_not_allowed, full_not_last,
    shortened_or_paraphrased, missing.
Rules (each a finding with a fix):
  footer (compliance): the full footer verbatim as the closing paragraph of the body; or on SMS and owned LINE
      only the exact short line; footer text inside a model slot is a finding.
  banned_claim (compliance): the seven banned claims exact, plus close paraphrases and the coverage, speed and
      reliability absolutes as regular expressions.
  offer (compliance): the code-written offer line equals the fact sheet's wording; no other offer is named;
      "free" and "complimentary" only inside the approved wording; "free month", "cash", "bill waiver" never.
  numbers (compliance): every digit string, and every number word that carries a unit (GB, months, days,
      weeks, years, percent, passes), belongs to the offer's allowed numbers; the only phone number is the
      footer's 0800-XXX-XXX and the only URL formosa-telecom.example/terms.
  absolute (compliance): coverage, speed and reliability absolutes (always, never, everywhere, most reliable
      and so on) are blocked outright, reported apart from the banned-claim paraphrases.
  brand (compliance): English only; money as NT$; "rate plan" not "tariff"; at most one "!" in a message;
      the body states the offer line.
  house_style (blocks too): no em or en dashes; no stock AI phrases; slot length limits from the schema.
  cannot_verify: an unknown channel or an empty slot is blocked, never passed.
QA_ITEMS: the 14 items of the QA checklist (number, name, how it is checked).
"""
import re
from dataclasses import dataclass, field

from formosa.cleaning import rules
from formosa.engine.templates import CHANNEL_SHAPES, OFFER_LINE, offer_line

COMPLIANCE, HOUSE_STYLE = "compliance", "house_style"
PASS, BLOCKED = "pass", "blocked"
FOOTER_STATES = ("full", "short_ok", "short_not_allowed", "full_not_last", "shortened_or_paraphrased", "missing")
FOOTER_PHRASES = re.compile(r"(?i)formal contract|subject to the official|0800-XXX-XXX|without prior notification|latest published notice|terms and conditions:")
BANNED_PARAPHRASES = [
    (r"\bnever drop(?:s|ped)?\b", "remove 'never drops'; describe what the service does under stated conditions"),
    (r"\bno dropped calls?\b", "remove 'no dropped calls'; describe what the service does under stated conditions"),
    (r"\balways connected\b", "remove 'always connected'; no coverage absolute without a dated, sourced comparison"),
    (r"\bcheapest\b", "remove 'cheapest'; no price superlative without a dated, sourced comparison"),
    (r"\blowest price\b", "remove 'lowest price'; no price superlative without a dated, sourced comparison"),
    (r"\bstrongest\b", "remove 'strongest'; no signal superlative without a dated, sourced comparison"),
    (r"\bfastest\b", "remove 'fastest'; no speed superlative without a dated, sourced comparison"),
    (r"\bbest (?:network|coverage|signal)\b", "remove the 'best' claim; no comparison without a dated, sourced test"),
    (r"\bnumber one\b|\bno\.? ?1\b|#1", "remove the 'number one' claim; no ranking without a dated, sourced comparison"),
    (r"\bthe only (?:one|operator|carrier|network)\b", "remove 'the only'; no exclusivity claim"),
    (r"\bunbeatable\b", "remove 'unbeatable'"),
    (r"\bguarantee(?:d|s)?\b", "remove 'guarantee'; the brand guide bans guaranteed claims"),
    (r"\bnever (?:to )?raises? prices\b|\bprice lock forever\b", "remove the price promise; the brand guide bans 'never raise prices'"),
    (r"\b100 ?%", "remove '100%'; no absolute"),
]
ABSOLUTES = [
    (r"\bmost reliable\b|\bwidest coverage\b|\banywhere in taiwan\b|\beverywhere\b", "remove the coverage or reliability absolute; describe the service under stated conditions"),
    (r"\balways\b|\bnever\b", "remove the absolute ('always', 'never'); describe what the service does under stated conditions"),
]
AI_PHRASES = re.compile(r"(?i)\bunlock\b|\bgame[- ]changing\b|\bseamless(?:ly)?\b|\belevate\b|\bleverage\b|in today's fast-paced world")
DASHES = re.compile("[" + chr(0x2014) + chr(0x2013) + "]")
CJK = re.compile("[぀-ヿ㐀-䶿一-鿿가-힯]")
MONEY_FORMAT = re.compile(r"\bNTD\b|(?<!NT)\$|\bdollars?\b")
URL_LIKE = re.compile(r"(?i)(?:https?://|www\.)\S+|\b[\w-]+\.(?:example|com|tw|net|org|io)\b\S*")
NUMBER_TOKENS = re.compile(r"\d[\d,]*(?:\.\d+)?")
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
NUMBER_UNITS = r"(?:GB|gigabytes?|months?|days?|weeks?|years?|percent|passes|lines|hours?|minutes?)"
UNAPPROVED_WORDS = [(r"\bfree months?\b", "no free months: not an approved offer"), (r"\bcash\b", "no cash: not an approved offer"),
                    (r"\bbill waivers?\b", "no bill waivers: not an approved offer")]
FREE_WORDS = re.compile(r"(?i)\bfree\b|\bcomplimentary\b")

QA_ITEMS = [
    (1, "footer", "code: the full footer verbatim as the closing paragraph of the body, or the exact short line on SMS and LINE only; no footer text in a wording slot"),
    (2, "banned claims and paraphrases", "code: the seven banned claims, close paraphrases and coverage, speed and reliability absolutes on every field"),
    (3, "approved offer for the objective", "code: the offer id is in the catalogue and fits the objective, the channel and the audience kind"),
    (4, "eligibility per customer", "code: every customer on the send list passes the offer's eligibility rule (plan, allowance, contract status, former customer)"),
    (5, "exclusions", "code: no family or business customer, no prepaid customer in a retention campaign, suppression list and contact cap applied"),
    (6, "one offer per customer", "code: no sub_id appears in two live offer campaigns; the conflict rule names which wins"),
    (7, "numbers and contacts", "code: every number in the copy is in the offer wording; the only phone number is the footer's; the only URL is the terms page"),
    (8, "brand lint", "code: English only, NT$ format, rate plan not tariff, no stacked exclamation marks, the body states the offer line"),
    (9, "audience is a written rule with counts", "code: the audience carries its rule, its count in the sample and at scale, and uses only data known on 1 Jul 2026"),
    (10, "reach and cost inside the caps", "code: contacts inside the reach, the budget cap, the NT$2.5M ledger and 2,000 calls a month"),
    (11, "held-back group assigned before the send", "code: the held-back group is drawn with the run seed and the brief id, and saved with the send list"),
    (12, "stop rule written before launch", "code: the Stop rule sheet is filled before the pack is written"),
    (13, "AI record saved", "code: prompt version, model, date, request hash and verdict saved for every AI draft, or 'template copy'"),
    (14, "marketer approval recorded", "manual: approver and date in the decision record; the brand-guide check by Vivian's team"),
]


@dataclass
class Finding:
    rule_id: str
    severity: str
    field: str
    matched: str
    fix: str

    def to_dict(self) -> dict:
        return {"rule_id": self.rule_id, "severity": self.severity, "field": self.field, "matched": self.matched, "fix": self.fix}


@dataclass
class CheckResult:
    verdict: str
    footer_state: str
    findings: list = field(default_factory=list)
    counts: dict = field(default_factory=dict)

    @property
    def blocked(self) -> bool:
        return self.verdict != PASS


def footer_state(body: str, channel: str, cfg: dict) -> str:
    copy = cfg["copy"]
    full, short = copy["footer_full"], copy["footer_short"]
    text = (body or "").strip()
    if text.endswith(full):
        return "full"
    if text.endswith(short):
        return "short_ok" if channel in copy["footer_short_channels"] else "short_not_allowed"
    if full in text:
        return "full_not_last"
    if FOOTER_PHRASES.search(text):
        return "shortened_or_paraphrased"
    return "missing"


def _strip_code_lines(text: str, offer, channel: str, cfg: dict) -> str:
    """The text without the footer and the offer line (the only places a number, a phone or a URL may appear)."""
    out = text or ""
    for footer in (cfg["copy"]["footer_full"], cfg["copy"]["footer_short"]):
        out = out.replace(footer, " ")
    if offer is not None:
        out = out.replace(offer_line(offer, channel), " ").replace(offer.customer_gets, " ")
    return out


def _number_values(text: str) -> list:
    found = []
    for token in NUMBER_TOKENS.findall(text):
        value = float(token.replace(",", "") or 0)
        found.append((token, int(value) if value.is_integer() else value))
    for word, value in NUMBER_WORDS.items():
        for m in re.finditer(r"\b(%s)(?:\s+(?:extra|more|full|whole))?\s+%s\b" % (word, NUMBER_UNITS), text, re.IGNORECASE):
            found.append((m.group(0), value))
    return found


def check_message(channel: str, fields: list, offer, cfg: dict, limits=None, with_offer: bool = True, slots=None) -> CheckResult:
    findings = []
    counts = {}
    texts = {f: t for f, t, _ in fields}
    sources = {f: s for f, _, s in fields}
    if channel not in CHANNEL_SHAPES:
        findings.append(Finding("cannot_verify", COMPLIANCE, "channel", str(channel), "use one of %s" % ", ".join(CHANNEL_SHAPES)))
        return CheckResult(BLOCKED, "missing", findings, counts)
    shape = CHANNEL_SHAPES[channel]
    body_field = "body" if slots else shape.get("body_field", "body")
    body = texts.get(body_field, "")
    model_slots = list(slots) if slots else shape["model_slots"]
    full, short = cfg["copy"]["footer_full"], cfg["copy"]["footer_short"]

    # footer
    state = footer_state(body, channel, cfg)
    counts["footer_state"] = state
    if state != "full" and state != "short_ok":
        fixes = {"short_not_allowed": "the short terms line is allowed on SMS and LINE only; use the full footer on %s" % channel,
                 "full_not_last": "move the footer so it is the closing paragraph of the body",
                 "shortened_or_paraphrased": "the footer must be verbatim; replace the paraphrase with the full footer (the engine adds it)",
                 "missing": "the footer is missing; the engine adds it as the closing paragraph"}
        findings.append(Finding("footer", COMPLIANCE, body_field, state, fixes[state]))
    for slot in model_slots:
        text = texts.get(slot, "")
        if slot == body_field:
            continue
        if full in text or short in text or FOOTER_PHRASES.search(text):
            findings.append(Finding("footer_in_slot", COMPLIANCE, slot, FOOTER_PHRASES.search(text).group(0) if FOOTER_PHRASES.search(text) else "footer",
                                    "the footer is added by the engine; delete it from the slot"))

    # the fields to scan for wording rules: model slots (not the assembled body) plus the code lines, each once
    scan_fields = [f for f in model_slots if f != body_field] + ([body_field] if body_field in model_slots or body_field == "body" else [])
    if body_field == "body" and "body" not in model_slots:
        scan_fields = [f for f in model_slots] + ["body"]
    scanned = {}
    for f in scan_fields:
        if f in texts:
            scanned[f] = _strip_code_lines(texts[f], offer, channel, cfg) if f == body_field else texts[f]

    # empty slots cannot be verified
    for slot in model_slots:
        if not str(texts.get(slot, "")).strip() and slot != body_field:
            findings.append(Finding("cannot_verify", COMPLIANCE, slot, "", "the slot is empty; the checker cannot pass an empty message"))

    # banned claims: exact list, then paraphrases (a later pattern is skipped inside an earlier match)
    hits = 0
    for f, text in scanned.items():
        spans = []
        for claim in cfg["copy"]["banned_claims"]:
            for m in re.finditer(re.escape(claim), text, re.IGNORECASE):
                spans.append(m.span())
                findings.append(Finding("banned_claim", COMPLIANCE, f, m.group(0), "remove the banned claim '%s'" % claim))
        for pattern, fix in BANNED_PARAPHRASES:
            for m in re.finditer(pattern, text, re.IGNORECASE):
                if any(a <= m.start() and m.end() <= b for a, b in spans):
                    continue
                spans.append(m.span())
                findings.append(Finding("banned_claim", COMPLIANCE, f, m.group(0), fix))
        hits += len(spans)
        for pattern, fix in ABSOLUTES:
            for m in re.finditer(pattern, text, re.IGNORECASE):
                if any(a <= m.start() and m.end() <= b for a, b in spans):
                    continue
                findings.append(Finding("absolute", COMPLIANCE, f, m.group(0), fix))
    counts["banned_hits"] = hits

    # offer: the code line verbatim, no other offer named, free only inside the approved wording, unapproved words never
    if with_offer and offer is not None:
        expected = offer_line(offer, channel)
        if OFFER_LINE in texts and texts[OFFER_LINE] != expected:
            findings.append(Finding("offer_line", COMPLIANCE, OFFER_LINE, texts[OFFER_LINE][:80], "the offer line must be the approved wording: '%s'" % expected))
        if expected not in body:
            findings.append(Finding("offer_line_missing", COMPLIANCE, body_field, "", "the body must state the offer line: '%s'" % expected))
    for f, text in scanned.items():
        for name, other_id in rules.OFFER_IDS.items():
            if offer is not None and other_id == offer.offer_id:
                continue
            if re.search(r"\b%s\b" % re.escape(name), text, re.IGNORECASE):
                findings.append(Finding("other_offer_named", COMPLIANCE, f, name, "name only the campaign's own offer; the engine picks offers by id"))
        for m in FREE_WORDS.finditer(text):
            findings.append(Finding("free_outside_offer", COMPLIANCE, f, m.group(0), "'free' and 'complimentary' may appear only inside the approved offer wording (no free months, cash or bill waivers)"))
        for pattern, fix in UNAPPROVED_WORDS:
            for m in re.finditer(pattern, text, re.IGNORECASE):
                findings.append(Finding("unapproved_offer", COMPLIANCE, f, m.group(0), fix))

    # numbers and contacts
    allowed = list(offer.allowed_numbers) if (offer is not None and with_offer) else []
    for f, text in scanned.items():
        for token, value in _number_values(text):
            if value not in allowed:
                findings.append(Finding("number", COMPLIANCE, f, token, "a number or contact the engine cannot verify: only the offer's numbers (%s) may appear"
                                        % (", ".join(str(a) for a in allowed) or "none for this message")))
        for m in URL_LIKE.finditer(text):
            findings.append(Finding("contact", COMPLIANCE, f, m.group(0), "a number or contact the engine cannot verify: the only URL is the terms page in the footer"))

    # brand
    exclamations = 0
    for f, text in scanned.items():
        if CJK.search(text):
            findings.append(Finding("english_only", COMPLIANCE, f, CJK.search(text).group(0), "customer-facing copy is written in English"))
        for m in MONEY_FORMAT.finditer(text):
            findings.append(Finding("money_format", COMPLIANCE, f, m.group(0), "write money as NT$ (for example NT$100)"))
        for m in re.finditer(r"(?i)\btariffs?\b", text):
            findings.append(Finding("terminology", COMPLIANCE, f, m.group(0), "replace 'tariff' with 'rate plan'"))
        exclamations += text.count("!")
    if exclamations > 1:
        findings.append(Finding("exclamation_stacking", COMPLIANCE, "message", "!" * exclamations, "at most one exclamation mark in a message; calm confidence"))

    # house style
    for f, text in scanned.items():
        for m in DASHES.finditer(text):
            findings.append(Finding("dash", HOUSE_STYLE, f, m.group(0), "no em or en dashes; use a comma, a colon or a new sentence"))
        for m in AI_PHRASES.finditer(text):
            findings.append(Finding("stock_phrase", HOUSE_STYLE, f, m.group(0), "replace the stock phrase with plain words"))
    if limits:
        for slot in model_slots:
            if slot == body_field and not slots:
                continue  # the assembled body carries the code lines; the draft's own text is checked against the schema
            limit = int(limits.get(slot, 0))
            if limit and len(str(texts.get(slot, ""))) > limit:
                findings.append(Finding("slot_length", HOUSE_STYLE, slot, "%d characters" % len(texts[slot]), "shorten to %d characters or fewer" % limit))

    counts["findings"] = len(findings)
    counts["compliance"] = sum(1 for x in findings if x.severity == COMPLIANCE)
    counts["house_style"] = sum(1 for x in findings if x.severity == HOUSE_STYLE)
    return CheckResult(PASS if not findings else BLOCKED, state, findings, counts)


def findings_frame_rows(result: CheckResult, **keys) -> list:
    """Finding rows with the given key columns first (campaign_id, variant, source and so on)."""
    return [dict(keys, **f.to_dict()) for f in result.findings]
