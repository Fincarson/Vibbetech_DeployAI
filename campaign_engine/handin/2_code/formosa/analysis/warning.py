"""Early warning signs (step F): the required cutoff test, note reasons, category against intent, lead times.

cutoff_test(customers, read_notes, flags, cutoffs, window_days, seed) -> one row per cutoff and flag:
    cutoff, flag, status, inputs, cohort_n, flagged_n, flagged_leavers, unflagged_leavers, flagged_churn_pct,
    flagged_low_pct, flagged_high_pct, unflagged_churn_pct, unflagged_low_pct, unflagged_high_pct, base_churn_pct,
    lift, precision_pct, recall_pct, notes_before_cutoff, notes_undated_excluded, notes_unknown_in_cohort,
    window_days, window_end, basis, note.
    Cohort at cutoff C: tenure_at(C) of 1 or more (joined in an earlier month) and no churn_date before C.
    Outcome: churn_date from C to C plus window_days minus 1. Only notes with date_known True and date before
    C reach a flag (asserted); undated notes never count.
FLAGS: the flag functions with their declared inputs (checked against the leaky columns).
shuffled_lift(customers, read_notes, flag_name, cutoff, window_days, seed, repeats) -> mean lift when the flag
    is shuffled inside the cohort (must sit near 1.0).
note_reasons(customers, read_notes) -> churn by reason and by leave signal among customers with labelled notes
    (in-sample association, "among customers who contacted support").
category_vs_intent(read_notes) -> agent category against leave_signal, counts of labelled notes.
lead_times(customers, read_notes) -> days from the first labelled leave note to leaving, leavers only.
lead_days(customers, read_notes) -> the same days, one per leaver, for the chart.
"""
import numpy as np
import pandas as pd

from formosa.analysis.common import IN_SAMPLE, KNOWN, PENDING, READY, mask, r2, rate_fields, to_dt
from formosa.analysis.stats import lift as lift_of
from formosa.cleaning import rules
from formosa.cleaning.asof import tenure_at

CUTOFF_COLUMNS = ["cutoff", "flag", "status", "inputs", "cohort_n", "flagged_n", "flagged_leavers", "unflagged_leavers",
                  "flagged_churn_pct", "flagged_low_pct", "flagged_high_pct", "unflagged_churn_pct", "unflagged_low_pct",
                  "unflagged_high_pct", "base_churn_pct", "lift", "precision_pct", "recall_pct", "notes_before_cutoff",
                  "notes_undated_excluded", "notes_unknown_in_cohort", "window_days", "window_end", "basis", "note"]
REASON_COLUMNS = ["kind", "value", "status", "customers", "leavers", "rate_pct", "low_pct", "high_pct", "basis", "note"]
INTENT_COLUMNS = ["category", "leave_signal", "notes", "status", "note"]
LEAD_COLUMNS = ["group", "status", "leavers", "median_days", "q1_days", "q3_days", "min_days", "max_days",
                "share_within_30_days_pct", "basis", "note"]
LEAVE_ANY = ("decided", "considering")
UNRESOLVED = ("unknown", "invalid_output", "quote_not_found", "conflicting_outputs")
LABELLED = "labelled"
SHORT_TENURE_MAX = 12


def _subs(notes: pd.DataFrame, cond) -> set:
    return set(notes.loc[cond, "sub_id"])


def _reason_has(notes: pd.DataFrame, codes) -> pd.Series:
    reasons = notes["reasons"].fillna("").astype(str)
    return pd.Series([any(c in s.split(";") for c in codes) for s in reasons], index=notes.index, dtype=bool)


# Each flag: (function(cohort, notes_before, tenure) -> bool Series over cohort, declared inputs, needs labels).
def _any_ticket(cohort, notes, tenure):
    return cohort["sub_id"].isin(_subs(notes, pd.Series(True, index=notes.index)))


def _cancel_category(cohort, notes, tenure):
    return cohort["sub_id"].isin(_subs(notes, notes["category"] == "cancel_inquiry"))


def _short_tenure(cohort, notes, tenure):
    return (tenure >= 1) & (tenure <= SHORT_TENURE_MAX)


def _any_ticket_or_short_tenure(cohort, notes, tenure):
    return _any_ticket(cohort, notes, tenure) | _short_tenure(cohort, notes, tenure)


def _labelled(notes):
    return notes[notes["status"] == LABELLED]


def _ai_leave_any(cohort, notes, tenure):
    lab = _labelled(notes)
    return cohort["sub_id"].isin(_subs(lab, lab["leave_signal"].isin(LEAVE_ANY)))


def _ai_leave_decided(cohort, notes, tenure):
    lab = _labelled(notes)
    return cohort["sub_id"].isin(_subs(lab, lab["leave_signal"] == "decided"))


def _ai_leave_considering(cohort, notes, tenure):
    lab = _labelled(notes)
    return cohort["sub_id"].isin(_subs(lab, lab["leave_signal"] == "considering"))


def _ai_price_or_competitor(cohort, notes, tenure):
    lab = _labelled(notes)
    return cohort["sub_id"].isin(_subs(lab, _reason_has(lab, ("price_value", "competitor"))))


def _ai_leave_any_or_short_tenure(cohort, notes, tenure):
    return _ai_leave_any(cohort, notes, tenure) | _short_tenure(cohort, notes, tenure)


NOTE_DATE, NOTE_CATEGORY, NOTE_LABEL, TENURE_AT = "notes.date", "notes.category", "notes.ai_label", "customers.tenure_at(cutoff)"
FLAGS = {
    "any_ticket": (_any_ticket, (NOTE_DATE,), False),
    "cancel_category": (_cancel_category, (NOTE_DATE, NOTE_CATEGORY), False),
    "short_tenure": (_short_tenure, (TENURE_AT,), False),
    "any_ticket_or_short_tenure": (_any_ticket_or_short_tenure, (NOTE_DATE, TENURE_AT), False),
    "ai_leave_any": (_ai_leave_any, (NOTE_DATE, NOTE_LABEL), True),
    "ai_leave_decided": (_ai_leave_decided, (NOTE_DATE, NOTE_LABEL), True),
    "ai_leave_considering": (_ai_leave_considering, (NOTE_DATE, NOTE_LABEL), True),
    "ai_price_or_competitor": (_ai_price_or_competitor, (NOTE_DATE, NOTE_LABEL), True),
    "ai_leave_any_or_short_tenure": (_ai_leave_any_or_short_tenure, (NOTE_DATE, NOTE_LABEL, TENURE_AT), True),
}
LEAKY = {row["column"] for row in rules.LEAKY_COLUMNS}


def cohort_at(customers: pd.DataFrame, cutoff: str) -> tuple:
    """(cohort frame, tenure at the cutoff over the cohort)."""
    tenure = tenure_at(customers, cutoff)
    churn = customers["churn_date"].fillna("").astype(str)
    sel = tenure.notna() & (tenure >= 1) & ((churn == "") | (churn >= cutoff))
    cohort = customers[sel]
    return cohort, tenure[sel].astype(int)


def notes_before(read_notes: pd.DataFrame, cutoff: str) -> tuple:
    """(notes known before the cutoff, undated notes count). Asserts the date rule on every row returned."""
    known = mask(read_notes["date_known"])
    before = read_notes[known & (read_notes["date"].astype(str) < cutoff)]
    assert (before["date"].astype(str) < cutoff).all() and mask(before["date_known"]).all(), "a note dated on or after the cutoff reached a flag"
    return before, int((~known).sum())


def outcome_in_window(cohort: pd.DataFrame, cutoff: str, window_days: int) -> tuple:
    start = pd.Timestamp(cutoff)
    end = start + pd.Timedelta(days=int(window_days) - 1)
    churn = to_dt(cohort["churn_date"])
    left = (churn >= start) & (churn <= end)
    return left.fillna(False).astype(bool), end.strftime("%Y-%m-%d")


def cutoff_test(customers: pd.DataFrame, read_notes: pd.DataFrame, flags: dict, cutoffs, window_days: int) -> pd.DataFrame:
    labels_exist = bool((read_notes["status"] == LABELLED).any())
    rows = []
    for cutoff in cutoffs:
        cutoff = pd.Timestamp(cutoff).strftime("%Y-%m-%d")
        cohort, tenure = cohort_at(customers, cutoff)
        before, undated = notes_before(read_notes, cutoff)
        in_cohort = before[before["sub_id"].isin(set(cohort["sub_id"]))]
        unknown_in_cohort = int(in_cohort["status"].isin(UNRESOLVED).sum())
        left, window_end = outcome_in_window(cohort, cutoff, window_days)
        total_leavers = int(left.sum())
        for name, (fn, inputs, needs_labels) in flags.items():
            base = {"cutoff": cutoff, "flag": name, "inputs": "; ".join(inputs), "cohort_n": int(len(cohort)),
                    "notes_before_cutoff": int(len(in_cohort)), "notes_undated_excluded": undated,
                    "notes_unknown_in_cohort": unknown_in_cohort, "window_days": int(window_days),
                    "window_end": window_end, "basis": KNOWN}
            if needs_labels and not labels_exist:
                rows.append({**base, "status": PENDING, "note": "no saved AI labels yet"})
                continue
            flag = fn(cohort, in_cohort, tenure).fillna(False).astype(bool)
            assert len(flag) == len(cohort)
            fn_n, fl = int(flag.sum()), int((flag & left).sum())
            un_n, ul = int((~flag).sum()), int((~flag & left).sum())
            f_rate = 100.0 * fl / fn_n if fn_n else float("nan")
            u_rate = 100.0 * ul / un_n if un_n else float("nan")
            rf, ru = rate_fields(fl, fn_n), rate_fields(ul, un_n)
            rows.append({**base, "status": READY, "flagged_n": fn_n, "flagged_leavers": fl, "unflagged_leavers": ul,
                         "flagged_churn_pct": r2(f_rate), "flagged_low_pct": rf["low_pct"], "flagged_high_pct": rf["high_pct"],
                         "unflagged_churn_pct": r2(u_rate), "unflagged_low_pct": ru["low_pct"], "unflagged_high_pct": ru["high_pct"],
                         "base_churn_pct": r2(100.0 * total_leavers / len(cohort)) if len(cohort) else float("nan"),
                         "lift": r2(lift_of(f_rate, 100.0 * total_leavers / len(cohort) if len(cohort) else float("nan"))),
                         "precision_pct": r2(f_rate),
                         "recall_pct": r2(100.0 * fl / total_leavers) if total_leavers else float("nan"),
                         "note": "flag from data dated before the cutoff; churn in the %d days from the cutoff; lift = flagged churn / base churn" % int(window_days)
                                 + ("; undated notes never count" if NOTE_DATE in inputs else "")})
    table = pd.DataFrame(rows, columns=CUTOFF_COLUMNS)
    for col in ("flagged_n", "flagged_leavers", "unflagged_leavers"):
        table[col] = table[col].astype("Int64")  # whole numbers even when pending rows leave blanks
    return table


def shuffled_lift(customers: pd.DataFrame, read_notes: pd.DataFrame, flag_name: str, cutoff, window_days: int,
                  seed: int, repeats: int = 200) -> dict:
    """Lift (flagged churn / base churn) when the flag is shuffled inside the cohort; the mean must sit near 1."""
    cutoff = pd.Timestamp(cutoff).strftime("%Y-%m-%d")
    cohort, tenure = cohort_at(customers, cutoff)
    before, _ = notes_before(read_notes, cutoff)
    in_cohort = before[before["sub_id"].isin(set(cohort["sub_id"]))]
    fn, _, _ = FLAGS[flag_name]
    flag = fn(cohort, in_cohort, tenure).fillna(False).astype(bool).to_numpy()
    left, _ = outcome_in_window(cohort, cutoff, window_days)
    left = left.to_numpy()
    base = float(left.mean()) if len(left) else float("nan")
    rng = np.random.RandomState(int(seed))
    lifts = []
    for _ in range(int(repeats)):
        shuffled = rng.permutation(flag)
        f = left[shuffled].mean() if shuffled.sum() else float("nan")
        lifts.append(f / base if base else float("nan"))
    lifts = np.array(lifts, dtype=float)
    return {"flag": flag_name, "cutoff": cutoff, "repeats": int(repeats), "mean_lift": float(np.nanmean(lifts)),
            "min_lift": float(np.nanmin(lifts)), "max_lift": float(np.nanmax(lifts)),
            "real_lift": float(left[flag].mean() / base) if flag.sum() and base else float("nan")}


def note_reasons(customers: pd.DataFrame, read_notes: pd.DataFrame, codebook) -> pd.DataFrame:
    lab = _labelled(read_notes)
    note = "among customers who contacted support (any labelled note Oct 2025 to Jun 2026); churn Jan to Jun 2026"
    if not len(lab):
        return pd.DataFrame([{"kind": "all", "value": "any labelled note", "status": PENDING, "customers": 0, "leavers": 0,
                              "rate_pct": float("nan"), "low_pct": float("nan"), "high_pct": float("nan"), "basis": IN_SAMPLE,
                              "note": "no saved AI labels yet"}], columns=REASON_COLUMNS)
    left_by_sub = customers.set_index("sub_id")["churn_flag"].fillna(0).astype(int) == 1
    rows = []

    def add(kind, value, subs):
        subs = sorted(subs)
        n = len(subs)
        k = int(left_by_sub.reindex(subs).fillna(False).sum())
        rows.append({"kind": kind, "value": value, "status": READY, "customers": n, "leavers": k, **rate_fields(k, n),
                     "basis": IN_SAMPLE, "note": note})

    add("all", "any labelled note", set(lab["sub_id"]))
    for signal in codebook.leave_signals:
        add("leave_signal", signal, _subs(lab, lab["leave_signal"] == signal))
    add("leave_signal", "decided or considering", _subs(lab, lab["leave_signal"].isin(LEAVE_ANY)))
    for code in codebook.reasons:
        add("reason", code, _subs(lab, _reason_has(lab, (code,))))
    add("reason", "no reason given", _subs(lab, lab["reasons"].fillna("").astype(str) == ""))
    return pd.DataFrame(rows, columns=REASON_COLUMNS)


def category_vs_intent(read_notes: pd.DataFrame, codebook) -> pd.DataFrame:
    lab = _labelled(read_notes)
    if not len(lab):
        return pd.DataFrame([{"category": "all", "leave_signal": "all", "notes": 0, "status": PENDING, "note": "no saved AI labels yet"}],
                            columns=INTENT_COLUMNS)
    rows = []
    categories = list(rules.TICKET_CATEGORIES) + [""]
    for category in categories:
        for signal in codebook.leave_signals:
            n = int(((lab["category"] == category) & (lab["leave_signal"] == signal)).sum())
            rows.append({"category": category or "(blank)", "leave_signal": signal, "notes": n, "status": READY,
                         "note": "labelled notes only; the agent's category against what the note says"})
    return pd.DataFrame(rows, columns=INTENT_COLUMNS)


def lead_days(customers: pd.DataFrame, read_notes: pd.DataFrame) -> pd.Series:
    """Days from the first labelled leave note to churn_date, one value per leaver (empty without labels)."""
    lab = _labelled(read_notes)
    leave = lab[lab["leave_signal"].isin(LEAVE_ANY) & mask(lab["date_known"])]
    if not len(leave):
        return pd.Series([], dtype=float)
    first = leave.groupby("sub_id")["date"].min()
    churn = to_dt(customers.set_index("sub_id")["churn_date"]).reindex(first.index)
    days = (churn - pd.to_datetime(first, format="%Y-%m-%d")).dt.days
    return days[days.notna() & (days >= 0)].astype(float)


def lead_times(customers: pd.DataFrame, read_notes: pd.DataFrame) -> pd.DataFrame:
    lab = _labelled(read_notes)
    leave = lab[lab["leave_signal"].isin(LEAVE_ANY) & mask(lab["date_known"])]
    if not len(leave):
        return pd.DataFrame([{"group": "all", "status": PENDING, "leavers": 0, "median_days": float("nan"), "q1_days": float("nan"),
                              "q3_days": float("nan"), "min_days": float("nan"), "max_days": float("nan"),
                              "share_within_30_days_pct": float("nan"), "basis": IN_SAMPLE, "note": "no saved AI labels yet"}],
                            columns=LEAD_COLUMNS)
    cust = customers.set_index("sub_id")
    churn = to_dt(cust["churn_date"])
    rows = []
    groups = {"all": pd.Series(True, index=leave.index), "postpaid": leave["sub_id"].map(mask(cust["is_postpaid"])).fillna(False).astype(bool),
              "decided": leave["leave_signal"] == "decided", "considering": leave["leave_signal"] == "considering"}
    for group, sel in groups.items():
        sub = leave[sel]
        first = sub.groupby("sub_id")["date"].min()
        first_dt = pd.to_datetime(first, format="%Y-%m-%d")
        churn_dt = churn.reindex(first.index)
        days = (churn_dt - first_dt).dt.days
        days = days[days.notna() & (days >= 0)]
        if not len(days):
            rows.append({"group": group, "status": READY, "leavers": 0, "median_days": float("nan"), "q1_days": float("nan"),
                         "q3_days": float("nan"), "min_days": float("nan"), "max_days": float("nan"),
                         "share_within_30_days_pct": float("nan"), "basis": IN_SAMPLE, "note": "no leaver with a leave note before leaving"})
            continue
        rows.append({"group": group, "status": READY, "leavers": int(len(days)), "median_days": r2(days.median()),
                     "q1_days": r2(days.quantile(0.25)), "q3_days": r2(days.quantile(0.75)), "min_days": int(days.min()),
                     "max_days": int(days.max()), "share_within_30_days_pct": r2(100.0 * (days <= 30).mean()),
                     "basis": IN_SAMPLE, "note": "measured on leavers only: days from the first labelled leave note to churn_date; "
                                                 "says how early a leaver's note comes, not how long a flagged customer has"})
    return pd.DataFrame(rows, columns=LEAD_COLUMNS)
