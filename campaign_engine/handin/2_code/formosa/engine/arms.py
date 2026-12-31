"""Arms per stratum, the contacted share, call capacity pro rata to the send window, and the stable assignment.

weights_by_cell(cfg, objective) -> {cell: {arm: weight}}: for a retention campaign the cells are "eligible"
    ([pilot.arms] retention_eligible: held back, care only, care plus Data boost) and "not_eligible"
    (retention_not_eligible: held back, care only); every other campaign has one cell "all" with the default
    weights (held back one in five, the rest contacted), Formosa's own practice.
contacted_share(weights, eligible_share) -> the share of the selected customers who are contacted, over the
    cells: eligible share x (non-held weight / total) in the eligible cell plus the rest in the other cell.
held_back_share(weights, eligible_share) -> 1 minus the contacted share.
cells_at_scale(selected, eligible_share, weights) -> [{cell, arm, weight, selected}] with the customers at scale
    in every cell x arm (the eligible cell holds selected x eligible share).
send_window_days(first_send, last_send) -> last minus first plus one (60 for a 90-day run with a 30-day window).
pilot_send_window_days(cfg) -> pilot days minus the tracking window (the send window of the pilot briefs).
call_capacity(cfg, window_days) -> the call cap a month x window days / 30 (4,000 calls for a 60-day window).
calls_per_month(contacts, window_days) -> contacts x 30 / window days.
assign(members, campaign_id, cfg, selected_sample, weights) -> the selected sample customers in priority order
    with cell, group (held_back or contacted) and arm, drawn with stable_bucket(sub_id, "<campaign_id>_<seed>")
    inside each cell, in the weight order of settings.toml (held back first).
"""
import datetime as dt

import pandas as pd

from formosa.core.hashing import stable_bucket

BUCKETS = 1_000_000
ELIGIBLE, NOT_ELIGIBLE, ALL = "eligible", "not_eligible", "all"
HELD_BACK = "held_back"
DAYS_PER_MONTH = 30


def weights_by_cell(cfg: dict, objective: str) -> dict:
    arms = cfg["pilot"]["arms"]
    if objective == "retention":
        return {ELIGIBLE: {k: float(v) for k, v in arms["retention_eligible"].items()},
                NOT_ELIGIBLE: {k: float(v) for k, v in arms["retention_not_eligible"].items()}}
    return {ALL: {k: float(v) for k, v in arms["default"].items()}}


def _cell_shares(weights: dict, eligible_share: float) -> dict:
    """{cell: share of the selected customers in the cell}."""
    if ELIGIBLE in weights:
        return {ELIGIBLE: float(eligible_share), NOT_ELIGIBLE: 1.0 - float(eligible_share)}
    return {ALL: 1.0}


def contacted_share(weights: dict, eligible_share: float) -> float:
    total = 0.0
    for cell, share in _cell_shares(weights, eligible_share).items():
        w = weights[cell]
        s = sum(w.values())
        total += share * sum(v for k, v in w.items() if k != HELD_BACK) / s
    return total


def held_back_share(weights: dict, eligible_share: float) -> float:
    return 1.0 - contacted_share(weights, eligible_share)


def arm_share(weights: dict, eligible_share: float, cell: str, arm: str) -> float:
    """The share of the selected customers who land in one cell x arm."""
    shares = _cell_shares(weights, eligible_share)
    if cell not in shares:
        return 0.0
    w = weights[cell]
    return shares[cell] * w.get(arm, 0.0) / sum(w.values())


def cells_at_scale(selected: float, eligible_share: float, weights: dict) -> list:
    out = []
    for cell in weights:
        for arm, w in weights[cell].items():
            out.append({"cell": cell, "arm": arm, "weight": w, "selected": float(selected) * arm_share(weights, eligible_share, cell, arm)})
    return out


def send_window_days(first_send: str, last_send: str) -> int:
    return (dt.date.fromisoformat(last_send) - dt.date.fromisoformat(first_send)).days + 1


def pilot_send_window_days(cfg: dict) -> int:
    return int(cfg["facts"]["pilot_days"]["value"]) - int(cfg["facts"]["tracking_window_days"]["value"]) - int(cfg["engine"]["setup_lead_days"])


def call_capacity(cfg: dict, window_days: int) -> float:
    return float(cfg["facts"]["call_cap_per_month"]["value"]) * float(window_days) / DAYS_PER_MONTH


def calls_per_month(contacts: float, window_days: int) -> float:
    return float(contacts) * DAYS_PER_MONTH / float(window_days) if window_days else 0.0


def assign(members: pd.DataFrame, campaign_id: str, cfg: dict, selected_sample: int, weights: dict) -> pd.DataFrame:
    """The selected sample customers in priority order with cell, group and arm (stable_bucket inside each cell)."""
    salt = "%s_%s" % (campaign_id, cfg["run"]["seed"])
    sel = members.sort_values("priority_rank", kind="mergesort").head(int(selected_sample)).copy()
    u = [stable_bucket(s, salt, BUCKETS) / float(BUCKETS) for s in sel["sub_id"]]
    if ELIGIBLE in weights:
        eligible = sel["offer_eligible"].fillna(False).astype(bool) if "offer_eligible" in sel else pd.Series(True, index=sel.index)
        cells = [ELIGIBLE if e else NOT_ELIGIBLE for e in eligible]
    else:
        cells = [ALL] * len(sel)
    arms = []
    for x, cell in zip(u, cells):
        w = weights[cell]
        total = sum(w.values())
        acc = 0.0
        chosen = list(w)[-1]
        for arm, share in w.items():
            acc += share / total
            if x < acc:
                chosen = arm
                break
        arms.append(chosen)
    sel["cell"] = cells
    sel["arm"] = arms
    sel["group"] = [HELD_BACK if a == HELD_BACK else "contacted" for a in arms]
    return sel
