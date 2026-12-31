"""The written audience rules (A1, A1M, A2, A3): who qualifies today, in a fixed order of exclusions, with counts.

build(cfg, tables, cat, first_send, suppressed=None) -> dict {audience_id: Audience}.
    tables: ctx.tables (clean.customers, notes.read, clean.contacts, analysis.cutoff_tests, analysis.campaign_lift,
    sizing.register for the monthly flow of newly flagged customers).
A1M (the message stratum, [pilot] message_stratum = true): A1 minus the customers the call stratum takes (the
    newest notes up to the call capacity pro rata to the pilot's send window, divided by the contacted share of
    the [pilot.arms] weights), reached by message with consent applied before randomization. Its count at scale
    is the stock at scale plus the newly flagged customers over the send window (the Part 4 monthly flow) minus
    the call stratum, because the flow enters the pilot daily; the sample members (the A1 customers the call
    stratum does not take) show the mechanics only.
    first_send: the planned first send date (ISO); the contact cap counts treated owned messages in the
    [engine] contact_window_days before it. suppressed: {sub_id} already in a live campaign (selected or held back).
Audience fields: audience_id, goal, objective, rule_plain, rule_code, as_of, first_send, members (DataFrame,
    see below), exclusions (ordered list of (name, count)), customers_sample, customers_at_scale, scale_low,
    scale_high, reach (channel -> customers at scale), evidence, priority_rule, basis, notes_unknown, offer_id,
    care_only_counts (A1: bill complaint, unknown or unlimited allowance), audience_kind.
members columns: sub_id, audience_id, priority_rank, reason_group, care_only, care_only_reason, offer_eligible,
    plan_type, monthly_arpu_twd, newest_note_date, leave_signal, churn_date (A3), more_data (A2).
Exclusions run in this fixed order and each is counted: family_business, prepaid, allowance_unknown (data
    offers), leave_flagged (A2), bill_complaint (A2, A3; in A1 it means care only), upsell_reasons (A2),
    life_event (A3), contact_cap, suppression, one_offer (Goal 1 beats Goal 2; Goal 3 holds former customers only).
    In A3 the life-event rule (any date) runs before the bill-complaint rule (window), so a former customer with
    both notes counts under life event.
Unknown, unclear and unlabelled notes never flag anyone; notes_unknown counts the window notes of the audience's
    customers that have no saved label, so a new notes file visibly waits in the review queue.
audiences_table(audiences) -> DataFrame for 05_audiences.csv; members_table(audiences) -> 05_audience_members.csv
    rows (before the campaign assigns groups); conflicts_table(...) -> 05_conflicts.csv.
"""
import datetime as dt
from dataclasses import dataclass, field

import pandas as pd

from formosa.analysis.common import mask
from formosa.analysis.stats import poisson_scale_range
from formosa.cleaning import rules
from formosa.core.hashing import stable_bucket

BUCKETS = 2 ** 31
LEAVE_ANY = ("decided", "considering")
UNRESOLVED = ("unknown", "invalid_output", "quote_not_found", "conflicting_outputs")
EXCLUSION_ORDER = ["family_business", "prepaid", "allowance_unknown", "leave_flagged", "bill_complaint", "upsell_reasons", "life_event",
                   "contact_cap", "suppression", "call_stratum", "one_offer"]
REASON_GROUPS = [("bill problem", ("bill_problem",)), ("competitor or price", ("competitor", "price_value")),
                 ("contract renewal", ("contract_renewal",)), ("network", ("network",))]
OTHER_GROUP = "other or none"
OWNED = list(rules.OWNED_CHANNELS)
TABLE_COLUMNS = (["audience_id", "goal", "objective", "offer_id", "rule_plain", "rule_code", "as_of", "first_send", "customers_sample",
                  "customers_at_scale", "scale_low", "scale_high", "customers_before_exclusions"]
                 + ["excl_" + e for e in EXCLUSION_ORDER]
                 + ["care_only_bill_complaint", "care_only_allowance", "offer_eligible", "plan_basic", "plan_premium", "mean_bill_twd"]
                 + ["reach_" + c.replace(" ", "_") for c in OWNED]
                 + ["reach_basis", "evidence", "priority_rule", "notes_unknown", "basis", "note"])
MEMBER_COLUMNS = ["sub_id", "audience_id", "priority_rank", "reason_group", "care_only", "care_only_reason", "offer_eligible", "plan_type",
                  "monthly_arpu_twd", "newest_note_date", "leave_signal", "churn_date", "more_data"]
CONFLICT_COLUMNS = ["rule_no", "rule", "wins", "removed_from_A1", "removed_from_A2", "removed_from_A3", "basis", "note"]
TODAY_BASIS = "today's audience (1 Jul 2026)"


@dataclass
class Audience:
    audience_id: str
    goal: str
    objective: str
    offer_id: str
    rule_plain: str
    rule_code: str
    as_of: str
    first_send: str
    members: pd.DataFrame
    exclusions: list
    customers_before: int
    reach: dict
    reach_basis: str
    evidence: str
    priority_rule: str
    basis: str
    notes_unknown: int
    audience_kind: str
    care_only_counts: dict = field(default_factory=dict)
    note: str = ""
    at_scale: object = None  # (customers at scale, low, high) when the count at scale is not sample x ratio (A1M: stock plus flow minus the call stratum)
    eligible_share_at_scale: object = None  # the boost-eligible share to size with when the sample members do not represent the stratum (A1M: A1's share)

    @property
    def customers_sample(self) -> int:
        return int(len(self.members))

    def scale(self, ratio: int) -> tuple:
        """(customers at scale, low, high)."""
        if self.at_scale is not None:
            return self.at_scale
        return _scale(self.customers_sample, ratio)


# ---------------------------------------------------------------- note facts per customer

def _window(cfg) -> tuple:
    today = cfg["facts"]["today"]["value"]
    start = (today - dt.timedelta(days=int(cfg["assumptions"]["audience_note_window_days"]))).isoformat()
    end = cfg["facts"]["data_through"]["value"].isoformat()
    return start, end


def note_facts(read_notes: pd.DataFrame, cfg: dict) -> dict:
    """Per-customer sets and frames from the labelled notes: in the window and at any date."""
    start, end = _window(cfg)
    labelled = read_notes[read_notes["status"] == "labelled"].copy()
    labelled["date"] = labelled["date"].fillna("").astype(str)
    in_window = labelled[mask(labelled["date_known"]) & (labelled["date"] >= start) & (labelled["date"] <= end)]

    def with_reason(frame, reasons) -> set:
        codes = frame["reasons"].fillna("").astype(str).str.split(";")
        hit = codes.apply(lambda lst: any(r in reasons for r in lst))
        return set(frame.loc[hit, "sub_id"])

    leave_window = in_window[in_window["leave_signal"].isin(LEAVE_ANY)]
    newest = leave_window.groupby("sub_id")["date"].max()
    strongest = leave_window.groupby("sub_id")["leave_signal"].agg(lambda s: "decided" if (s == "decided").any() else "considering")
    reasons_window = in_window.groupby("sub_id")["reasons"].agg(lambda s: ";".join(x for x in s if x)) if len(in_window) else pd.Series(dtype=object)
    engine = cfg["engine"]
    unresolved = read_notes[read_notes["status"].isin(UNRESOLVED) & mask(read_notes["date_known"])]
    unresolved = unresolved[(unresolved["date"].fillna("").astype(str) >= start) & (unresolved["date"].fillna("").astype(str) <= end)]
    return {
        "window": (start, end),
        "leave_window": set(leave_window["sub_id"]),
        "leave_any_date": set(labelled.loc[labelled["leave_signal"].isin(LEAVE_ANY), "sub_id"]),
        "newest_leave_date": newest,
        "strongest_signal": strongest,
        "bill_window": with_reason(in_window, tuple(engine["bill_complaint_reasons"])),
        "upsell_excl_window": with_reason(in_window, tuple(engine["upsell_exclusion_reasons"])),
        "life_event_any": with_reason(labelled, tuple(engine["winback_exclusion_reasons"])),
        "more_data_window": with_reason(in_window, ("more_data",)),
        "reasons_window": reasons_window,
        "unresolved_by_sub": unresolved.groupby("sub_id").size() if len(unresolved) else pd.Series(dtype=int),
    }


def contact_cap_hits(contacts: pd.DataFrame, cfg: dict, first_send: str) -> set:
    """Customers with max_marketing_messages or more treated owned messages in the contact window before the first send."""
    days = int(cfg["engine"]["contact_window_days"])
    limit = int(cfg["assumptions"]["max_marketing_messages_per_30_days"])
    end = (dt.date.fromisoformat(first_send) - dt.timedelta(days=1)).isoformat()
    start = (dt.date.fromisoformat(first_send) - dt.timedelta(days=days)).isoformat()
    dates = contacts["contact_date"].fillna("").astype(str)
    sel = (contacts["group"] == "treatment") & (contacts["channel_type"] == "owned") & (dates >= start) & (dates <= end)
    counts = contacts.loc[sel].groupby("sub_id").size()
    return set(counts[counts >= limit].index)


def reason_group(reasons: str) -> str:
    codes = set(str(reasons).split(";")) if reasons else set()
    for name, members in REASON_GROUPS:
        if codes & set(members):
            return name
    return OTHER_GROUP


# ---------------------------------------------------------------- the three rules

def _apply(frame: pd.DataFrame, exclusions: list, name: str, drop: pd.Series) -> pd.DataFrame:
    drop = drop.reindex(frame.index).fillna(False).astype(bool)
    exclusions.append((name, int(drop.sum())))
    return frame[~drop]


def _scale(n: int, ratio: int) -> tuple:
    low, high = poisson_scale_range(n, ratio)
    return n * ratio, round(low, 1), round(high, 1)


def build(cfg: dict, tables: dict, cat: dict, first_send: str, suppressed=None) -> dict:
    customers = tables["clean.customers"]
    read_notes = tables["notes.read"]
    contacts = tables["clean.contacts"]
    suppressed = set(suppressed or ())
    facts = note_facts(read_notes, cfg)
    cap_hits = contact_cap_hits(contacts, cfg, first_send)
    today = cfg["facts"]["today"]["value"].isoformat()
    start, end = facts["window"]
    seed = str(cfg["run"]["seed"])
    ratio = int(cfg["facts"]["sample_ratio"]["value"])
    consent = cfg["facts"]["consent_share"]["value"]
    engine = cfg["engine"]
    active = mask(customers["active_on_2026_07_01"])
    postpaid = mask(customers["is_postpaid"])
    fam_bus = mask(customers["is_family_or_business"])
    prepaid = mask(customers["is_prepaid"])
    unlimited = mask(customers["unlimited_data"])
    allowance_unknown = customers["unlimited_data"].isna()
    sub = customers["sub_id"]
    out = {}

    # ---- A1: Goal 1, a care call first, then the Data boost where it fits
    base = customers[active & postpaid & sub.isin(facts["leave_window"])].copy()
    ex = []
    base = _apply(base, ex, "family_business", fam_bus)
    base = _apply(base, ex, "prepaid", prepaid)
    ex.append(("allowance_unknown", 0))  # A1 is not a data-offer audience: an unknown allowance means care only, not exclusion
    ex.append(("leave_flagged", 0))
    ex.append(("bill_complaint", 0))  # in Goal 1 a bill complaint means care only (section 5.8)
    ex.append(("upsell_reasons", 0))
    ex.append(("life_event", 0))
    base = _apply(base, ex, "contact_cap", sub.isin(cap_hits))
    base = _apply(base, ex, "suppression", sub.isin(suppressed))
    ex.append(("call_stratum", 0))
    ex.append(("one_offer", 0))
    m = base[["sub_id", "plan_type", "monthly_arpu_twd"]].copy()
    m["newest_note_date"] = m["sub_id"].map(facts["newest_leave_date"]).fillna("")
    m["leave_signal"] = m["sub_id"].map(facts["strongest_signal"]).fillna("")
    m["reason_group"] = m["sub_id"].map(facts["reasons_window"]).fillna("").map(reason_group)
    bill = m["sub_id"].isin(facts["bill_window"])
    unk_or_unl = m["sub_id"].isin(set(sub[unlimited | allowance_unknown]))
    m["care_only"] = bill | unk_or_unl
    m["care_only_reason"] = ""
    m.loc[unk_or_unl, "care_only_reason"] = "unlimited or unknown data allowance: the Data boost is no use"
    m.loc[bill, "care_only_reason"] = "bill complaint in the note window: unresolved billing comes first, no promotion"
    m["offer_eligible"] = ~m["care_only"]
    m["churn_date"] = ""
    m["more_data"] = m["sub_id"].isin(facts["more_data_window"])
    care_counts = {"bill_complaint": int(bill.sum()), "allowance": int((unk_or_unl & ~bill).sum()),
                   "allowance_unknown_in_bill": int((bill & m["sub_id"].isin(set(sub[allowance_unknown]))).sum())}
    m = m.sort_values(["newest_note_date", "monthly_arpu_twd", "sub_id"], ascending=[False, False, True], kind="mergesort").reset_index(drop=True)
    m["priority_rank"] = range(1, len(m) + 1)
    m["audience_id"] = "A1"
    out["A1"] = Audience(
        "A1", "Goal 1: keep postpaid customers whose notes say they may leave", "retention", "data_boost",
        "active postpaid customers with a labelled leave note (decided or considering) dated %s to %s; a care call first, then the Data boost where it fits "
        "(a bill complaint in the window or an unlimited or unknown allowance means care only)" % (start, end),
        "active & is_postpaid & sub_id in labelled[leave_signal in (decided, considering) & %s <= date <= %s]; care_only = bill_problem note in window | unlimited_data != False" % (start, end),
        today, first_send, m[MEMBER_COLUMNS], ex, int((active & postpaid & sub.isin(facts["leave_window"])).sum()),
        _reach(len(m), ratio, consent), "fact-sheet consent shares of active postpaid customers",
        _cutoff_evidence(tables.get("analysis.cutoff_tests"), cfg), engine["priority_A1"], TODAY_BASIS,
        _unknown(facts, m["sub_id"]), "active_postpaid", care_counts,
        "the strongest signal per customer (decided beats considering); the reason group chooses the call-script variant, not the offer")

    # ---- A1M: the message stratum, A1 minus the customers the call stratum takes
    if bool(cfg["pilot"].get("message_stratum", True)):
        out["A1M"] = _message_stratum(out["A1"], tables, cfg, ratio, consent, first_send, today, start, end)

    # ---- A2: Goal 2, the Plan upgrade to eligible basic customers
    base = customers[active & (customers["plan_type"] == "postpaid_basic")].copy()
    ex = []
    base = _apply(base, ex, "family_business", fam_bus)
    base = _apply(base, ex, "prepaid", prepaid)
    ex.append(("allowance_unknown", 0))  # the Plan upgrade is not a data offer
    base = _apply(base, ex, "leave_flagged", sub.isin(facts["leave_any_date"]))
    base = _apply(base, ex, "bill_complaint", sub.isin(facts["bill_window"]))
    base = _apply(base, ex, "upsell_reasons", sub.isin(facts["upsell_excl_window"]))
    ex.append(("life_event", 0))  # covered by upsell_reasons (cheaper_plan, life_event) for A2
    base = _apply(base, ex, "contact_cap", sub.isin(cap_hits))
    base = _apply(base, ex, "suppression", sub.isin(suppressed))
    ex.append(("one_offer", 0))  # Goal 1 beats Goal 2: every leave-flagged customer already left this audience
    m = base[["sub_id", "plan_type", "monthly_arpu_twd"]].copy()
    m["newest_note_date"] = ""
    m["leave_signal"] = ""
    m["reason_group"] = ""
    m["care_only"] = False
    m["care_only_reason"] = ""
    m["offer_eligible"] = True
    m["churn_date"] = ""
    m["more_data"] = m["sub_id"].isin(facts["more_data_window"])
    m["bucket"] = [stable_bucket(s, "A2_" + seed, BUCKETS) for s in m["sub_id"]]
    m = m.sort_values(["more_data", "bucket", "sub_id"], ascending=[False, True, True], kind="mergesort").reset_index(drop=True)
    m["priority_rank"] = range(1, len(m) + 1)
    m["audience_id"] = "A2"
    out["A2"] = Audience(
        "A2", "Goal 2: earn more from current customers", "upsell", "plan_upgrade",
        "active postpaid_basic customers without a labelled leave note at any date, without a bill-complaint, cheaper-plan or life-event note dated %s to %s, "
        "and under the contact cap" % (start, end),
        "active & plan_type == 'postpaid_basic' & sub_id not in labelled[leave_signal in (decided, considering)] & sub_id not in labelled[bill_problem | cheaper_plan | life_event in window] "
        "& treated owned messages in the %d days before the first send < %d" % (int(engine["contact_window_days"]), int(cfg["assumptions"]["max_marketing_messages_per_30_days"])),
        today, first_send, m[MEMBER_COLUMNS], ex, int((active & (customers["plan_type"] == "postpaid_basic")).sum()),
        _reach(len(m), ratio, consent), "fact-sheet consent shares of active postpaid customers",
        _lift_evidence(tables.get("analysis.campaign_lift"), "eligible", "Plan upgrade among eligible customers"), engine["priority_A2"], TODAY_BASIS,
        _unknown(facts, m["sub_id"]), "postpaid_basic", {"more_data_first": int(m["more_data"].sum())},
        "%d customers with a labelled more_data note in the window rank first" % int(m["more_data"].sum()))

    # ---- A3: Goal 3, win-back with the Comeback offer
    churn = customers["churn_date"].fillna("").astype(str)
    left = (customers["churn_flag"].fillna(0).astype(int) == 1) & (churn >= cfg["facts"]["churn_window_start"]["value"].isoformat()) & (churn <= end)
    base = customers[left].copy()
    ex = []
    fb_count = {"family": int((left & (customers["plan_type"] == "family")).sum()), "business": int((left & (customers["plan_type"] == "business")).sum())}
    base = _apply(base, ex, "family_business", fam_bus)
    ex.append(("prepaid", 0))  # the Comeback offer has no plan restriction
    ex.append(("allowance_unknown", 0))
    ex.append(("leave_flagged", 0))
    ex.append(("upsell_reasons", 0))
    # A3 runs the life-event rule (any date) before the bill-complaint rule (window): a customer with both counts under life event
    base = _apply(base, ex, "life_event", sub.isin(facts["life_event_any"]))
    base = _apply(base, ex, "bill_complaint", sub.isin(facts["bill_window"]))
    base = _apply(base, ex, "contact_cap", sub.isin(cap_hits))
    base = _apply(base, ex, "suppression", sub.isin(suppressed))
    ex.append(("one_offer", 0))  # former customers only: never in A1 or A2
    ex = _reorder(ex)
    m = base[["sub_id", "plan_type", "monthly_arpu_twd"]].copy()
    m["churn_date"] = churn.reindex(base.index).values
    m["newest_note_date"] = ""
    m["leave_signal"] = ""
    m["reason_group"] = ""
    m["care_only"] = False
    m["care_only_reason"] = ""
    m["offer_eligible"] = True
    m["more_data"] = False
    m["bucket"] = [stable_bucket(s, "A3_" + seed, BUCKETS) for s in m["sub_id"]]
    m = m.sort_values(["churn_date", "bucket", "sub_id"], ascending=[False, True, True], kind="mergesort").reset_index(drop=True)
    m["priority_rank"] = range(1, len(m) + 1)
    m["audience_id"] = "A3"
    out["A3"] = Audience(
        "A3", "Goal 3: win new customers (win-back)", "winback", "comeback_offer",
        "customers who left between %s and %s, not on a family or business plan, without a labelled life-event note at any date and without a bill-complaint note dated %s to %s"
        % (cfg["facts"]["churn_window_start"]["value"].isoformat(), end, start, end),
        "churn_flag == 1 & churn_date in [%s, %s] & ~is_family_or_business & sub_id not in labelled[life_event] & sub_id not in labelled[bill_problem in window]"
        % (cfg["facts"]["churn_window_start"]["value"].isoformat(), end),
        today, first_send, m[MEMBER_COLUMNS], ex, int(left.sum()),
        _reach(len(m), ratio, consent), "stated team assumption: the fact sheet gives consent shares for active postpaid customers only; former customers are given the same SMS and Email shares",
        _lift_evidence(tables.get("analysis.campaign_lift"), "offer", "comeback_offer"), engine["priority_A3"], TODAY_BASIS,
        _unknown(facts, m["sub_id"]), "former", {"family": fb_count["family"], "business": fb_count["business"]},
        "family %d and business %d left (other teams' customers); the most-recent-leaver-first order is a hypothesis the pilot tests" % (fb_count["family"], fb_count["business"]))
    return out


def _reorder(ex: list) -> list:
    order = {name: i for i, name in enumerate(EXCLUSION_ORDER)}
    return sorted(ex, key=lambda item: order[item[0]])


def call_stratum_size(cfg: dict, eligible_share: float, ratio: int, a1_sample: int, call_cap=None) -> dict:
    """How many A1 customers the call stratum takes: capacity pro rata to the pilot's send window, selected = capacity /
    contacted share, sample = round(selected / ratio) capped at the audience."""
    from formosa.engine import arms

    window_days = arms.pilot_send_window_days(cfg)
    capacity = arms.call_capacity(cfg, window_days) if call_cap is None else float(call_cap) * window_days / arms.DAYS_PER_MONTH
    weights = arms.weights_by_cell(cfg, "retention")
    c_share = arms.contacted_share(weights, eligible_share)
    selected = capacity / c_share if c_share else 0.0
    sample = min(int(a1_sample), int(selected / ratio + 0.5))
    return {"window_days": window_days, "capacity": capacity, "contacted_share": c_share, "selected": selected, "sample": sample}


def flow_in_window(tables: dict, ratio: int, window_days: int) -> float:
    """Newly flagged postpaid customers at scale over the send window: the Part 4 mean monthly flow (sample) x ratio x days / 30."""
    reg = tables.get("sizing.register")
    if reg is None or not len(reg):
        return float("nan")
    row = reg[reg["id"] == "g1_flow_per_month_sample"]
    if not len(row):
        return float("nan")
    from formosa.engine import arms

    return float(row.iloc[0]["base"]) * ratio * float(window_days) / arms.DAYS_PER_MONTH


def _message_stratum(a1: Audience, tables: dict, cfg: dict, ratio: int, consent: dict, first_send: str, today: str, start: str, end: str) -> Audience:
    eligible_share = float(a1.members["offer_eligible"].mean()) if a1.customers_sample else 0.0
    size = call_stratum_size(cfg, eligible_share, ratio, a1.customers_sample)
    members = a1.members.sort_values("priority_rank", kind="mergesort")
    taken = members.head(size["sample"])
    m = members.iloc[size["sample"]:].copy().reset_index(drop=True)
    m["priority_rank"] = range(1, len(m) + 1)
    m["audience_id"] = "A1M"
    ex = [(name, 0) for name in EXCLUSION_ORDER]
    ex[EXCLUSION_ORDER.index("call_stratum")] = ("call_stratum", int(len(taken)))
    stock = a1.customers_sample * ratio
    flow = flow_in_window(tables, ratio, size["window_days"])
    at_scale = max(0.0, stock + (flow if flow == flow else 0.0) - size["selected"])  # a tiny audience (few labels) can be taken whole by the call stratum
    reach = {ch: round(at_scale * float(consent[ch]), 1) for ch in OWNED}
    rule_plain = ("the A1 customers the call stratum cannot reach in time: active postpaid customers with a labelled leave note (decided or considering) dated %s to %s, "
                  "after the newest %s (at scale %s selected over the %d-day send window) go to the call stratum; reached by message, with the channel's consent applied "
                  "before randomization; a care message first, then the Data boost where it fits" % (start, end, "{:,}".format(size["sample"]), "{:,.1f}".format(size["selected"]), size["window_days"]))
    rule_code = ("A1 members in priority order, minus the first round(call capacity %.1f / contacted share %.5f / %d) = %d sample customers; at scale = stock %s + flow over %d days %s - call stratum %s"
                 % (size["capacity"], size["contacted_share"], ratio, size["sample"], "{:,}".format(int(stock)), size["window_days"], "{:,.1f}".format(flow) if flow == flow else "n/a",
                    "{:,.1f}".format(size["selected"])))
    care_counts = {"bill_complaint": int(m["sub_id"].isin(a1.members.loc[a1.members["care_only_reason"].str.startswith("bill"), "sub_id"]).sum()),
                   "allowance": int(m["sub_id"].isin(a1.members.loc[a1.members["care_only_reason"].str.startswith("unlimited"), "sub_id"]).sum())}
    return Audience(
        "A1M", a1.goal, "retention", "data_boost", rule_plain, rule_code, today, first_send, m[MEMBER_COLUMNS], ex, a1.customers_sample, reach,
        "fact-sheet consent shares of active postpaid customers; the count at scale is the stock at scale plus the newly flagged customers over the send window (04_assumptions.csv, "
        "g1_flow_per_month_sample x %d x %d / 30) minus the call stratum, because flagged customers enter the pilot daily" % (ratio, size["window_days"]),
        a1.evidence, a1.priority_rule, TODAY_BASIS, a1.notes_unknown, "active_postpaid", care_counts,
        "the sample members are the A1 customers the call stratum does not take (the mechanics); the boost-eligible share at scale is A1's (%.4f)" % eligible_share,
        at_scale=(round(at_scale, 1), float("nan"), float("nan")), eligible_share_at_scale=eligible_share)


def _reach(n: int, ratio: int, consent: dict) -> dict:
    return {ch: round(n * ratio * float(consent[ch]), 1) for ch in OWNED}


def _unknown(facts: dict, subs: pd.Series) -> int:
    return int(facts["unresolved_by_sub"].reindex(subs).fillna(0).sum())


def _cutoff_evidence(cutoff_tests, cfg: dict) -> str:
    if cutoff_tests is None or not len(cutoff_tests):
        return "pending (no cutoff tests)"
    first = cfg["assumptions"]["cutoffs"][0].isoformat()
    row = cutoff_tests[(cutoff_tests["flag"] == "ai_leave_any") & (cutoff_tests["cutoff"].astype(str) == first)]
    if not len(row):
        return "pending (ai_leave_any not tested at %s)" % first
    r = row.iloc[0]
    if pd.isna(r["flagged_n"]) or pd.isna(r["lift"]):
        return "pending (no saved AI labels, so ai_leave_any flagged nobody at %s)" % first
    return ("out of time: ai_leave_any at the %s cutoff flagged %d customers, %.2f%% left within %d days against a base of %.2f%% (lift %.2f); 03_cutoff_tests.csv"
            % (first, int(r["flagged_n"]), float(r["flagged_churn_pct"]), int(r["window_days"]), float(r["base_churn_pct"]), float(r["lift"])))


def _lift_evidence(lift, kind: str, pool: str) -> str:
    if lift is None or not len(lift):
        return "pending (no lift table)"
    row = lift[(lift["pool_kind"] == kind) & (lift["pool"] == pool)]
    if not len(row):
        return "pending (%s not in 03_campaign_lift.csv)" % pool
    r = row.iloc[0]
    return ("measured against held-back groups: %s converted %.4f%% treated against %.4f%% held back, lift %.4f points (range %.4f to %.4f); 03_campaign_lift.csv"
            % (pool, float(r["rate_treated_pct"]), float(r["rate_held_pct"]), float(r["lift_points"]), float(r["range_low"]), float(r["range_high"])))


# ---------------------------------------------------------------- tables

def audiences_table(audiences: dict, cfg: dict) -> pd.DataFrame:
    ratio = int(cfg["facts"]["sample_ratio"]["value"])
    rows = []
    for aid in sorted(audiences):
        a = audiences[aid]
        n = a.customers_sample
        at_scale, low, high = a.scale(ratio)
        bills = pd.to_numeric(a.members["monthly_arpu_twd"], errors="coerce")
        row = {"audience_id": aid, "goal": a.goal, "objective": a.objective, "offer_id": a.offer_id, "rule_plain": a.rule_plain, "rule_code": a.rule_code,
               "as_of": a.as_of, "first_send": a.first_send, "customers_sample": n, "customers_at_scale": at_scale, "scale_low": low, "scale_high": high,
               "customers_before_exclusions": a.customers_before}
        for name, count in a.exclusions:
            row["excl_" + name] = count
        row["care_only_bill_complaint"] = a.care_only_counts.get("bill_complaint", 0)
        row["care_only_allowance"] = a.care_only_counts.get("allowance", 0)
        row["offer_eligible"] = int(a.members["offer_eligible"].sum())
        row["plan_basic"] = int((a.members["plan_type"] == "postpaid_basic").sum())
        row["plan_premium"] = int((a.members["plan_type"] == "postpaid_premium").sum())
        row["mean_bill_twd"] = round(float(bills.mean()), 2) if n else float("nan")
        for ch in OWNED:
            row["reach_" + ch.replace(" ", "_")] = a.reach[ch]
        row.update({"reach_basis": a.reach_basis, "evidence": a.evidence, "priority_rule": a.priority_rule, "notes_unknown": a.notes_unknown,
                    "basis": a.basis, "note": a.note})
        rows.append(row)
    return pd.DataFrame(rows, columns=TABLE_COLUMNS)


def members_table(audiences: dict) -> pd.DataFrame:
    frames = [audiences[aid].members for aid in sorted(audiences)]
    return pd.concat(frames, ignore_index=True)[MEMBER_COLUMNS] if frames else pd.DataFrame(columns=MEMBER_COLUMNS)


def conflicts_table(audiences: dict, cfg: dict, suppressed_counts: dict | None = None) -> pd.DataFrame:
    """The one-offer, suppression and contact-cap rules: which wins and how many each removed per audience."""
    a1, a2, a3 = audiences["A1"], audiences["A2"], audiences["A3"]
    ex = {aid: dict(audiences[aid].exclusions) for aid in audiences}
    sup = suppressed_counts or {}
    rows = [
        {"rule_no": 1, "rule": "one offer per customer at a time: a postpaid customer with a labelled leave note belongs to Goal 1 (the care call) and leaves the Goal 2 upsell audience",
         "wins": "Goal 1", "removed_from_A1": 0, "removed_from_A2": ex["A2"].get("leave_flagged", 0), "removed_from_A3": 0, "basis": TODAY_BASIS,
         "note": "A2 excludes every customer with a leave note at any date (%d), so A1 and A2 never overlap; Goal 3 holds former customers only" % ex["A2"].get("leave_flagged", 0)},
        {"rule_no": 2, "rule": "no marketing during a bill complaint: a labelled bill_problem note in the %d-day window removes the customer from every marketing audience; in Goal 1 the care call carries no offer"
         % int(cfg["engine"]["note_window_days"]), "wins": "the care call", "removed_from_A1": 0, "removed_from_A2": ex["A2"].get("bill_complaint", 0),
         "removed_from_A3": ex["A3"].get("bill_complaint", 0), "basis": TODAY_BASIS,
         "note": "A1: %d customers get care only (counted, not removed)" % a1.care_only_counts.get("bill_complaint", 0)},
        {"rule_no": 3, "rule": "contact cap: at most %d marketing messages per customer per %d days (treated owned messages before the first send)"
         % (int(cfg["assumptions"]["max_marketing_messages_per_30_days"]), int(cfg["engine"]["contact_window_days"])), "wins": "the earlier send",
         "removed_from_A1": ex["A1"].get("contact_cap", 0), "removed_from_A2": ex["A2"].get("contact_cap", 0), "removed_from_A3": ex["A3"].get("contact_cap", 0),
         "basis": TODAY_BASIS, "note": "counted on 02_contacts.csv; a care call is not a marketing message"},
        {"rule_no": 4, "rule": "suppression: customers selected or held back in a live pilot campaign stay out of other retention and upsell campaigns for %d days"
         % int(cfg["pilot"]["suppression_days"]), "wins": "the campaign that selected first (B1, then B2, then B3)",
         "removed_from_A1": sup.get("A1", 0), "removed_from_A2": sup.get("A2", 0), "removed_from_A3": sup.get("A3", 0), "basis": TODAY_BASIS,
         "note": "the three example audiences are disjoint by rule (leave-flagged, basic without a leave note, former customers), so the list removes nobody today; its cost is the sends not made to them"},
        {"rule_no": 5, "rule": "Goal 1 gets the call capacity first: every outbound call of the pilot goes to the A1 care list; care call-backs share the same 2,000 a month",
         "wins": "Goal 1", "removed_from_A1": 0, "removed_from_A2": 0, "removed_from_A3": 0, "basis": TODAY_BASIS, "note": "client answer, round 3: postpaid churn is the first objective"},
    ]
    if "A1M" in audiences:
        taken = dict(audiences["A1M"].exclusions).get("call_stratum", 0)
        rows.append({"rule_no": 6, "rule": "one contact stratum per customer: the call centre's capacity takes the newest leave notes first (A1, the call stratum); the rest with "
                     "message consent form the message stratum (A1M); nobody is in both", "wins": "the call stratum", "removed_from_A1": 0, "removed_from_A2": 0, "removed_from_A3": 0,
                     "basis": TODAY_BASIS, "note": "A1M = A1 minus the %d sample customers the call stratum takes; switched off with [pilot] message_stratum = false" % taken})
    return pd.DataFrame(rows, columns=CONFLICT_COLUMNS)
