"""The assumptions register: one row per input, and the only place a sizing formula reads a number from.

Register.add(id, name, base, low, high, unit, kind, source, where_used, who_could_confirm, what_would_change_it)
    records one input; low and high are the input's own range (low <= base <= high where the input is a
    number), never the scenario they belong to: the goal modules say which end a scenario uses.
Register.base(id) / low(id) / high(id) / value(id, end) read an input and record that it was used.
Register.with_base(id, value) -> a copy with one base value changed (for sensitivity tests).
Register.frame() -> DataFrame (04_assumptions.csv): id, name, low, base, high, unit, type, source, where_used,
    who_could_confirm, what_would_change_it, used (True once a sizing formula read it).
kind is one of KINDS: case fact, measured, estimate, team assumption, benchmark.
source must be one of the allowed labels: FACT_SHEET.md: "<quote>", DATA_SHEET.md: "<quote>",
    case document: "<quote>", client answer, round N, team assumption, check we ran (SOURCE_PATTERN).
Case facts come in through add_facts(cfg): every value from settings.toml carries its verbatim quote.
"""
import copy
import re
from dataclasses import dataclass

import pandas as pd

from formosa.cleaning import rules

CASE_FACT, MEASURED, ESTIMATE, TEAM, BENCHMARK = "case fact", "measured", "estimate", "team assumption", "benchmark"
KINDS = (CASE_FACT, MEASURED, ESTIMATE, TEAM, BENCHMARK)
SOURCE_PATTERN = re.compile(r'^(FACT_SHEET\.md: ".+"|DATA_SHEET\.md: ".+"|case document: ".+"|client answer, round \d+|'
                            r'team assumption|check we ran)$')
COLUMNS = ["id", "name", "low", "base", "high", "unit", "type", "source", "where_used", "who_could_confirm",
           "what_would_change_it", "used"]
FINANCE, CALL_CENTRE, CRM, MEDIA, VIVIAN = "finance", "call-centre lead", "CRM marketer", "acquisition and media lead", "Vivian"


@dataclass
class Input:
    id: str
    name: str
    low: object
    base: object
    high: object
    unit: str
    kind: str
    source: str
    where_used: str
    who_could_confirm: str
    what_would_change_it: str


class Register:
    def __init__(self):
        self.rows = {}
        self.used = set()

    def add(self, id: str, name: str, base, low=None, high=None, unit: str = "", kind: str = TEAM, source: str = rules.TEAM_ASSUMPTION,
            where_used: str = "", who_could_confirm: str = VIVIAN, what_would_change_it: str = "") -> None:
        if id in self.rows:
            raise KeyError("register input %s was added twice" % id)
        if kind not in KINDS:
            raise ValueError("register input %s has kind %r, not one of %s" % (id, kind, KINDS))
        if not SOURCE_PATTERN.match(source):
            raise ValueError("register input %s has a source label outside the allowed forms: %r" % (id, source))
        low = base if low is None else low
        high = base if high is None else high
        if _is_number(low) and _is_number(base) and _is_number(high) and not (low <= base <= high):
            raise ValueError("register input %s: low %r, base %r, high %r are not in order" % (id, low, base, high))
        self.rows[id] = Input(id, name, low, base, high, unit, kind, source, where_used, who_could_confirm, what_would_change_it)

    def has(self, id: str) -> bool:
        return id in self.rows

    def value(self, id: str, end: str = "base"):
        if id not in self.rows:
            raise KeyError("sizing formula asked the register for %s, which it does not hold" % id)
        if end not in ("low", "base", "high"):
            raise ValueError("end must be low, base or high, not %r" % end)
        self.used.add(id)
        return getattr(self.rows[id], end)

    def base(self, id: str):
        return self.value(id, "base")

    def low(self, id: str):
        return self.value(id, "low")

    def high(self, id: str):
        return self.value(id, "high")

    def with_base(self, id: str, value) -> "Register":
        other = copy.deepcopy(self)
        if id not in other.rows:
            raise KeyError("register input %s does not exist" % id)
        other.rows[id].base = value
        return other

    def frame(self) -> pd.DataFrame:
        out = []
        for id in sorted(self.rows):
            r = self.rows[id]
            out.append({"id": r.id, "name": r.name, "low": _tidy(r.low), "base": _tidy(r.base), "high": _tidy(r.high), "unit": r.unit, "type": r.kind,
                        "source": r.source, "where_used": r.where_used, "who_could_confirm": r.who_could_confirm,
                        "what_would_change_it": r.what_would_change_it, "used": id in self.used})
        return pd.DataFrame(out, columns=COLUMNS)


def _tidy(value):
    """A float written with ten significant digits (so the CSV and the workbook stay readable); other values unchanged."""
    if isinstance(value, float) and value == value and value not in (float("inf"), float("-inf")):
        return float("%.10g" % value)
    return value


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value


def fact_source(cfg: dict, name: str) -> str:
    """The allowed source label for a settings.toml fact: its file and verbatim quote."""
    table = cfg["facts"][name]
    quote = table.get("quote") or table["quotes"][0]
    return '%s: "%s"' % (table["file"], quote)


def offer_source(cfg: dict, name: str) -> str:
    table = cfg["offers"][name]
    return '%s: "%s"' % (table["file"], table["quote"])


def add_facts(reg: Register, cfg: dict) -> None:
    """The client facts every goal reads: scale, money, bills, consent, offer costs."""
    facts = cfg["facts"]
    reg.add("sample_ratio", "customers in the base per customer in the sample", float(facts["sample_ratio"]["value"]),
            unit="x", kind=CASE_FACT, source=fact_source(cfg, "sample_ratio"), where_used="every count at scale",
            who_could_confirm=FINANCE, what_would_change_it="a different sampling rate; sent / treated contacts per owned campaign confirms about 130")
    reg.add("margin", "margin on service revenue", float(facts["margin"]["value"]), unit="share", kind=CASE_FACT,
            source=fact_source(cfg, "margin"), where_used="every NT$ value", who_could_confirm=FINANCE,
            what_would_change_it="finance restating the margin")
    reg.add("credit_months", "months of revenue finance credits per kept or won customer", float(facts["credit_months"]["value"]),
            unit="months", kind=CASE_FACT, source=fact_source(cfg, "credit_months"), where_used="kept-customer value; payback",
            who_could_confirm=FINANCE, what_would_change_it="a longer credit (shown as a labelled sensitivity)")
    reg.add("call_cap_per_month", "outbound calls a month the call centre can give a pilot", float(facts["call_cap_per_month"]["value"]),
            unit="calls per month", kind=CASE_FACT, source=fact_source(cfg, "call_cap_per_month"), where_used="Goal 1 contacts per year (low and base)",
            who_could_confirm=CALL_CENTRE, what_would_change_it="the full-scale call capacity, which the fact sheet does not give")
    reg.add("pilot_days", "pilot length", float(facts["pilot_days"]["value"]), unit="days", kind=CASE_FACT, source=fact_source(cfg, "pilot_days"),
            where_used="date to prove (value claims)", who_could_confirm=VIVIAN, what_would_change_it="a longer pilot")
    for channel, share in facts["consent_share"]["value"].items():
        key = "consent_" + channel.lower().replace(" ", "_")
        reg.add(key, "share of active postpaid customers Formosa may contact by %s" % channel, float(share), unit="share", kind=CASE_FACT,
                source=fact_source(cfg, "consent_share"), where_used="reach per channel", who_could_confirm=CRM,
                what_would_change_it="the live consent list at send time")
    for plan, bill in facts["avg_bill_twd"]["value"].items():
        reg.add("bill_" + plan, "average monthly bill, %s (fact sheet)" % plan, float(bill), unit="NT$ per month", kind=CASE_FACT,
                source=fact_source(cfg, "avg_bill_twd"), where_used="kept-customer value by plan; plan-upgrade earnings; new-line margin",
                who_could_confirm=FINANCE, what_would_change_it="bills of the customers actually reached")
    for key, name in (("data_boost", "Data boost"), ("renewal_discount", "Renewal discount"), ("device_credit", "Device credit"),
                      ("plan_upgrade", "Plan upgrade"), ("data_add_on", "Data add-on"), ("roaming_pass", "Roaming pass")):
        reg.add("offer_cost_" + key, "%s cost per taker" % name, float(cfg["offers"][key]["cost_twd"]), unit="NT$ per taker", kind=CASE_FACT,
                source=offer_source(cfg, key), where_used="offer cost in every formula that uses %s" % name, who_could_confirm=FINANCE,
                what_would_change_it="a changed offer")
    reg.add("our_fee", "fee we would charge", float(cfg["assumptions"]["our_fee_twd"]), unit="NT$", kind=TEAM, source=rules.TEAM_ASSUMPTION,
            where_used="every total (added as zero)", who_could_confirm=VIVIAN, what_would_change_it="a fee for running the pipeline")
