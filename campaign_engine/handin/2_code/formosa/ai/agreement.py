"""Agreement between label sources: hand labels A and B, the AI first pass, the AI second pass.

read_hand_sheet(path, codebook) -> (DataFrame sample_no, ticket_id, note_sha256, leave_signal, reasons;
    only rows with a leave_signal filled in, invalid rows removed; list of invalid sample_no with the reason).
agreement_table(ai_labels, sheets, rerun_labels, codebook) -> DataFrame with columns comparison, field, n,
    agree_n, percent_agreement, cohen_kappa, status, note.
    Comparisons: A vs B; AI vs A; AI vs B; AI vs consensus (A and B agree on leave_signal); AI first pass vs
    AI second pass. Fields: leave_signal (4 classes), leave_any (decided or considering against the rest), and
    each reason code as present or absent. A comparison with nothing to compare is a pending row with the reason.
confusion_table(ai_labels, sheets, codebook) -> DataFrame ai_leave_signal, consensus_leave_signal, notes
    (empty when there is no consensus yet).
kappa(a, b) -> Cohen's kappa (nan when undefined), scikit-learn.
"""
import numpy as np
import pandas as pd

from formosa.core.io import read_csv_text

AGREEMENT_COLUMNS = ["comparison", "field", "n", "agree_n", "percent_agreement", "cohen_kappa", "status", "note"]
CONFUSION_COLUMNS = ["ai_leave_signal", "consensus_leave_signal", "notes"]
COMPUTED, PENDING = "computed", "pending"
LEAVE_ANY = ("decided", "considering")


def kappa(a, b) -> float:
    from sklearn.metrics import cohen_kappa_score  # imported here: scikit-learn takes seconds to load

    a = list(a)
    b = list(b)
    if not a:
        return float("nan")
    try:
        return float(cohen_kappa_score(a, b, replace_undefined_by=np.nan))
    except TypeError:  # an older scikit-learn without replace_undefined_by
        if len(set(a) | set(b)) < 2:
            return float("nan")
        return float(cohen_kappa_score(a, b))


def read_hand_sheet(path, codebook) -> tuple:
    """A hand-label sheet: filled rows with values inside the codebook; invalid rows listed, never a crash."""
    df = read_csv_text(path)
    needed = ["sample_no", "ticket_id", "note_sha256", "leave_signal", "reasons"]
    missing = [c for c in needed if c not in df.columns]
    if missing:
        return pd.DataFrame(columns=needed), ["sheet is missing columns %s" % ", ".join(missing)]
    invalid = []
    rows = []
    for _, row in df.iterrows():
        signal = str(row["leave_signal"]).strip()
        if signal == "":
            continue
        reasons = [r.strip() for r in str(row["reasons"]).split(";") if r.strip()]
        bad = []
        if signal not in codebook.leave_signals:
            bad.append("leave_signal %r" % signal)
        bad.extend("reason %r" % r for r in reasons if r not in codebook.reasons)
        if bad:
            invalid.append("%s: %s" % (row["sample_no"], ", ".join(bad)))
            continue
        rows.append({"sample_no": row["sample_no"], "ticket_id": row["ticket_id"], "note_sha256": row["note_sha256"],
                     "leave_signal": signal, "reasons": ";".join(r for r in codebook.reasons if r in reasons)})
    return pd.DataFrame(rows, columns=needed), invalid


def _fields(codebook) -> list:
    return ["leave_signal", "leave_any"] + ["reason_" + r for r in codebook.reasons]


def _values(frame: pd.DataFrame, field: str) -> pd.Series:
    if field == "leave_signal":
        return frame["leave_signal"].astype(str)
    if field == "leave_any":
        return frame["leave_signal"].isin(LEAVE_ANY).map({True: "leave", False: "no_leave"})
    code = field[len("reason_"):]
    return frame["reasons"].fillna("").astype(str).map(lambda s: "present" if code in s.split(";") else "absent")


def _compare(name: str, left: pd.DataFrame, right: pd.DataFrame, codebook, note: str = "") -> list:
    merged = left.merge(right, on="note_sha256", suffixes=("_l", "_r"), validate="one_to_one")
    rows = []
    for field in _fields(codebook):
        if not len(merged):
            rows.append({"comparison": name, "field": field, "n": 0, "agree_n": 0, "percent_agreement": float("nan"),
                         "cohen_kappa": float("nan"), "status": PENDING, "note": note or "no notes to compare yet"})
            continue
        l = _values(merged[["leave_signal_l", "reasons_l"]].rename(columns={"leave_signal_l": "leave_signal", "reasons_l": "reasons"}), field)
        r = _values(merged[["leave_signal_r", "reasons_r"]].rename(columns={"leave_signal_r": "leave_signal", "reasons_r": "reasons"}), field)
        agree = int((l.to_numpy() == r.to_numpy()).sum())
        rows.append({"comparison": name, "field": field, "n": int(len(merged)), "agree_n": agree,
                     "percent_agreement": round(100.0 * agree / len(merged), 2), "cohen_kappa": round(kappa(l, r), 4),
                     "status": COMPUTED, "note": note})
    return rows


def _pending(name: str, reason: str, codebook) -> list:
    return [{"comparison": name, "field": field, "n": 0, "agree_n": 0, "percent_agreement": float("nan"),
             "cohen_kappa": float("nan"), "status": PENDING, "note": reason} for field in _fields(codebook)]


def consensus(sheet_a: pd.DataFrame, sheet_b: pd.DataFrame) -> pd.DataFrame:
    """Notes where A and B agree on leave_signal; reasons are the codes both gave."""
    merged = sheet_a.merge(sheet_b, on="note_sha256", suffixes=("_a", "_b"), validate="one_to_one")
    agree = merged[merged["leave_signal_a"] == merged["leave_signal_b"]]
    reasons = [";".join(sorted(set(a.split(";")) & set(b.split(";")) - {""}))
               for a, b in zip(agree["reasons_a"].fillna(""), agree["reasons_b"].fillna(""))]
    return pd.DataFrame({"note_sha256": agree["note_sha256"].to_numpy(), "leave_signal": agree["leave_signal_a"].to_numpy(),
                         "reasons": reasons})


def agreement_table(ai_labels: pd.DataFrame, sheets: dict, rerun_labels, codebook, invalid: dict | None = None) -> pd.DataFrame:
    """sheets: {"A": DataFrame or None, "B": DataFrame or None} (None when the file is absent)."""
    ai = ai_labels[["note_sha256", "leave_signal", "reasons"]] if len(ai_labels) else pd.DataFrame(columns=["note_sha256", "leave_signal", "reasons"])
    rows = []
    a, b = sheets.get("A"), sheets.get("B")
    have_a = a is not None and len(a) > 0
    have_b = b is not None and len(b) > 0
    no_ai = "no saved AI labels yet"
    if have_a and have_b:
        rows.extend(_compare("hand A vs hand B", a[["note_sha256", "leave_signal", "reasons"]], b[["note_sha256", "leave_signal", "reasons"]], codebook))
    else:
        rows.extend(_pending("hand A vs hand B", "hand-label sheets not filled in yet", codebook))
    for name, sheet, have in (("AI vs hand A", a, have_a), ("AI vs hand B", b, have_b)):
        if not have:
            rows.extend(_pending(name, "hand-label sheet not filled in yet", codebook))
        elif not len(ai):
            rows.extend(_pending(name, no_ai, codebook))
        else:
            rows.extend(_compare(name, ai, sheet[["note_sha256", "leave_signal", "reasons"]], codebook))
    if have_a and have_b:
        cons = consensus(a, b)
        if not len(ai):
            rows.extend(_pending("AI vs consensus", no_ai, codebook))
        elif not len(cons):
            rows.extend(_pending("AI vs consensus", "A and B agree on no note yet", codebook))
        else:
            rows.extend(_compare("AI vs consensus", ai, cons, codebook, note="notes where A and B agree on leave_signal"))
    else:
        rows.extend(_pending("AI vs consensus", "hand-label sheets not filled in yet", codebook))
    if rerun_labels is None or not len(rerun_labels):
        rows.extend(_pending("AI first pass vs AI second pass", "no repeat-labelling outputs yet", codebook))
    elif not len(ai):
        rows.extend(_pending("AI first pass vs AI second pass", no_ai, codebook))
    else:
        rows.extend(_compare("AI first pass vs AI second pass", ai, rerun_labels[["note_sha256", "leave_signal", "reasons"]], codebook,
                             note="the same notes labelled again in a fresh context"))
    for name, problems in (invalid or {}).items():
        if problems:
            rows.append({"comparison": "invalid hand labels", "field": name, "n": len(problems), "agree_n": 0,
                         "percent_agreement": float("nan"), "cohen_kappa": float("nan"), "status": PENDING,
                         "note": "sample_no with a value outside the codebook: " + "; ".join(problems)})
    return pd.DataFrame(rows, columns=AGREEMENT_COLUMNS)


def confusion_table(ai_labels: pd.DataFrame, sheets: dict, codebook) -> pd.DataFrame:
    a, b = sheets.get("A"), sheets.get("B")
    if a is None or b is None or not len(a) or not len(b) or not len(ai_labels):
        return pd.DataFrame(columns=CONFUSION_COLUMNS)
    cons = consensus(a, b)
    merged = ai_labels[["note_sha256", "leave_signal"]].merge(cons[["note_sha256", "leave_signal"]], on="note_sha256",
                                                              suffixes=("_ai", "_cons"), validate="one_to_one")
    rows = []
    for ai_value in codebook.leave_signals:
        for cons_value in codebook.leave_signals:
            n = int(((merged["leave_signal_ai"] == ai_value) & (merged["leave_signal_cons"] == cons_value)).sum())
            rows.append({"ai_leave_signal": ai_value, "consensus_leave_signal": cons_value, "notes": n})
    return pd.DataFrame(rows, columns=CONFUSION_COLUMNS)
