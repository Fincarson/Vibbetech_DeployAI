"""Locked per-channel message shapes and the template copy the engine uses when no AI draft exists.

CHANNEL_SHAPES[channel]: model_slots (the free wording slots a draft fills), fields (the fields a sent message
    has, in order), body_order (the parts joined into the body, in order; "offer_line" and "footer" are inserted
    by code), footer ("short" where the short terms line is the default, else "full"), and where the footer goes.
slot_limits(schema) -> {slot: maxLength} read from prompts/campaign_copy_v1.schema.json.
template_copy(objective, channel) -> {slot: text}: plain, specific, checker-clean wording per objective.
offer_line(offer, channel) -> the code-written offer line: the offer name and the fact sheet's wording, verbatim.
assemble(channel, slots, offer, cfg, with_offer=True, care_only=False) -> list of (field, text, source) rows,
    source one of model, template, code:offer_line, code:footer; the body is built from body_order.
Footer rule (decided): SMS and LINE carry the short terms line by default; Email, App Push, LINE Ads, Meta Ads,
    Retail Promotion and Google Search carry the full footer; a call script carries the full footer as its
    closing paragraph (the agent reads it); a Google Search ad carries it in its description field.
"""
import json
from pathlib import Path

from formosa.cleaning import rules
from formosa.core.errors import InputError

PROMPTS_DIR = Path(__file__).resolve().parent.parent.parent / "prompts"
BRAND_GUIDE = PROMPTS_DIR.parent / "Data" / "brand_guidelines.md"
SHORT, FULL = "short", "full"
OFFER_LINE, FOOTER = "offer_line", "footer"
BODY = "body"
CALL_CHANNEL = rules.CALL_CHANNEL

CHANNEL_SHAPES = {
    "SMS": {"model_slots": ["headline", "benefit", "cta"], "body_order": ["headline", "benefit", OFFER_LINE, "cta", FOOTER], "footer": SHORT,
            "separate": []},
    "LINE": {"model_slots": ["headline", "benefit", "cta"], "body_order": ["headline", "benefit", OFFER_LINE, "cta", FOOTER], "footer": SHORT,
             "separate": []},
    "Email": {"model_slots": ["subject", "headline", "benefit", "cta"], "body_order": ["headline", "benefit", OFFER_LINE, "cta", FOOTER], "footer": FULL,
              "separate": ["subject"]},
    "App Push": {"model_slots": ["title", "benefit"], "body_order": ["benefit", OFFER_LINE, FOOTER], "footer": FULL, "separate": ["title"]},
    CALL_CHANNEL: {"model_slots": ["opening", "question", "value_line", "close_no_offer"],
                   "body_order": ["opening", "question", "value_line", OFFER_LINE, "close_no_offer", FOOTER], "footer": FULL, "separate": []},
    "Google Search": {"model_slots": ["headline", "description"], "body_order": ["description", OFFER_LINE, FOOTER], "footer": FULL,
                      "separate": ["headline"], "body_field": "description"},
    "Meta Ads": {"model_slots": ["headline", "body", "cta"], "body_order": ["body", OFFER_LINE, FOOTER], "footer": FULL, "separate": ["headline", "cta"]},
    "LINE Ads": {"model_slots": ["headline", "body", "cta"], "body_order": ["body", OFFER_LINE, FOOTER], "footer": FULL, "separate": ["headline", "cta"]},
    "Retail Promotion": {"model_slots": ["headline", "body", "cta"], "body_order": ["body", OFFER_LINE, FOOTER], "footer": FULL, "separate": ["headline", "cta"]},
}

TEMPLATES = {
    "retention": {
        "opening": "Hello, this is Formosa Telecom. Thank you for contacting our support team recently. I am calling to check that everything is sorted and to see how we can help.",
        "question": "Is there anything about your rate plan or your service that is not working for you right now?",
        "value_line": "We want to keep you with us, and I can look at what fits the way you use your phone today.",
        "close_no_offer": "If your current rate plan fits, there is nothing you need to do. Thank you for your time, and please call us if anything changes.",
        "subject": "More data on your rate plan",
        "title": "More data on your rate plan",
        "headline": "A thank you from Formosa Telecom",
        "benefit": "More data on your current rate plan, so you can keep using your phone the way you do.",
        "cta": "Reply YES to add it, or visit a Formosa Telecom store.",
        "description": "More data on your current rate plan for the months ahead.",
        "body": "More data on your current rate plan, so you can keep using your phone the way you do.",
    },
    "upsell": {
        "subject": "An upgrade for your rate plan",
        "title": "An upgrade for your rate plan",
        "headline": "Move up to the premium rate plan",
        "benefit": "More data and added services on the premium rate plan, from the first month.",
        "cta": "Reply YES to upgrade, or visit a Formosa Telecom store.",
        "description": "Premium postpaid with more data and added services.",
        "body": "More data and added services on the premium rate plan, from the first month.",
        "opening": "Hello, this is Formosa Telecom. I am calling about your rate plan.",
        "question": "Do you run out of data before the end of the month?",
        "value_line": "The premium rate plan gives you more data and added services.",
        "close_no_offer": "If your current rate plan fits, there is nothing you need to do. Thank you for your time.",
    },
    "winback": {
        "subject": "An offer to come back to Formosa Telecom",
        "title": "Come back to Formosa Telecom",
        "headline": "Come back to Formosa Telecom",
        "benefit": "Your number can come with you, and our rate plans have changed since you left.",
        "cta": "Reply YES or visit a Formosa Telecom store to come back.",
        "description": "Bring your number back to Formosa Telecom on a new contract.",
        "body": "Your number can come with you, and our rate plans have changed since you left.",
        "opening": "Hello, this is Formosa Telecom. We noticed you left us recently and wanted to ask how things are going.",
        "question": "Is there anything we could have done differently?",
        "value_line": "Our rate plans have changed since you left, and your number can come with you.",
        "close_no_offer": "Thank you for your time. If anything changes, we would be glad to have you back.",
    },
    "acquire": {
        "subject": "A new line with Formosa Telecom",
        "title": "A new line with Formosa Telecom",
        "headline": "A new line with Formosa Telecom",
        "benefit": "Open a new line and bring your number with you.",
        "cta": "Join today",
        "description": "Open a new line and bring your number with you.",
        "body": "Open a new line and bring your number with you.",
        "opening": "", "question": "", "value_line": "", "close_no_offer": "",
    },
}


def brand_guide(cfg: dict) -> str:
    try:
        guide = BRAND_GUIDE.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        raise InputError("The Formosa brand guidelines are unavailable. Restore Data/brand_guidelines.md before creating a campaign.") from None
    quotes = {line[2:].strip() for line in guide.splitlines() if line.startswith("> ")}
    if not {cfg["copy"]["footer_full"], cfg["copy"]["footer_short"]} <= quotes:
        raise InputError("The configured legal footers do not match the Formosa brand guidelines. Review them before creating a campaign.")
    return guide


def load_schema(version: str, prompts_dir=None) -> dict:
    path = Path(prompts_dir or PROMPTS_DIR) / (version + ".schema.json")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def slot_limits(schema: dict) -> dict:
    props = schema["properties"]["variants"]["items"]["properties"]
    return {slot: int(spec.get("maxLength", 0)) for slot, spec in props.items()}


def template_copy(objective: str, channel: str) -> dict:
    shape = CHANNEL_SHAPES[channel]
    source = TEMPLATES.get(objective, TEMPLATES["upsell"])
    return {slot: source.get(slot, "") for slot in shape["model_slots"]}


def offer_line(offer, channel: str) -> str:
    """The code-written offer line: the offer name and the fact sheet's wording, verbatim."""
    if channel == CALL_CHANNEL:
        return "If the customer says they may leave, offer the %s: %s." % (offer.name, offer.customer_gets)
    return "%s: %s." % (offer.name, offer.customer_gets)


def footer_text(channel: str, cfg: dict) -> str:
    copy = cfg["copy"]
    shape = CHANNEL_SHAPES[channel]
    return copy["footer_short"] if shape["footer"] == SHORT and channel in copy["footer_short_channels"] else copy["footer_full"]


def assemble(channel: str, slots: dict, offer, cfg: dict, source: str = "model", with_offer: bool = True) -> list:
    """Rows (field, text, source) for one variant: the model slots, the code lines and the assembled body."""
    shape = CHANNEL_SHAPES[channel]
    rows = []
    for slot in shape["model_slots"]:
        rows.append((slot, str(slots.get(slot, "")).strip(), source))
    if with_offer and offer is not None:
        rows.append((OFFER_LINE, offer_line(offer, channel), "code:offer_line"))
    rows.append((FOOTER, footer_text(channel, cfg), "code:footer"))
    texts = dict((f, t) for f, t, _ in rows)
    parts = [texts[p] for p in shape["body_order"] if p in texts and texts[p]]
    body_field = shape.get("body_field", BODY)
    body = "\n\n".join(parts)
    rows = [(f, t, s) for f, t, s in rows if f != body_field]  # the description of a search ad is replaced by the assembled field
    rows.append((body_field, body, "assembled"))
    return rows
