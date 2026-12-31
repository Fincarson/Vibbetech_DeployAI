"""The pilot readout tool (Part 6, step H): a live pilot's daily records to the weekly scorecard and the day-90 readout.

python run.py pilot-readout OUTCOMES.csv [--as-of YYYY-MM-DD] [--out DIR] reads a CSV with the columns sub_id,
    campaign_id, stratum (call, message or win-back), arm (held_back, care_only, care_boost, contacted), assigned_on,
    contacted (y or n), offer_accepted_on, left_on, returned_on (dates YYYY-MM-DD or blank; an optional eligibility
    column, eligible or not_eligible, sharpens the boost comparison); extra columns are ignored; a missing column
    stops with a plain-English message naming it. Bad rows (an unreadable date, an unknown arm) are quarantined and
    counted, never crash the run.
The plan comes from 06_pilot_plan.json (written by the pilot stage; the shipped copy in 4_outputs by default).
scorecard(outcomes, plan, as_of) -> one row per campaign: group sizes and the sample-ratio test, committed cost
    against the reservation, calls used a month, the harm check per arm against the stop-rule boundary, cohorts
    closed and open.
readout(outcomes, plan, as_of) -> from day 90, one row per comparison: rates, difference, 95% Newcombe interval,
    save rate, the break-even in points and the decision rule's verdict; before day 90 a single row says so.
run_readout(outcomes_path, as_of, out_dir, plan_path) -> the files written (scorecard, readout, a short Markdown);
    default folder Output/campaign_engine/pilot_readouts/<as-of>/, with a numbered suffix for repeated runs.
generate_demo(plan, cfg) -> a synthetic outcomes DataFrame (seeded with [pilot] demo_seed) at sample scale x
    [pilot] demo_multiplier with the stated effects of [pilot] demo_effects_points. SIMULATED DATA, labelled.
"""
import datetime as dt
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats as sp_stats

from formosa.analysis.common import r2, r4
from formosa.analysis.stats import newcomb_diff_ci
from formosa.core.errors import InputError
from formosa.core.io import write_csv, write_text
from formosa.sizing import economics

OUTCOME_COLUMNS = ["sub_id", "campaign_id", "stratum", "arm", "assigned_on", "contacted", "offer_accepted_on", "left_on", "returned_on"]
DATE_COLUMNS = ["assigned_on", "offer_accepted_on", "left_on", "returned_on"]
ARMS = ("held_back", "care_only", "care_boost", "contacted")
SCORECARD_COLUMNS = ["campaign_id", "stratum", "as_of", "assigned", "assigned_by_arm", "planned_shares", "sample_ratio_chi_square", "sample_ratio_p", "sample_ratio_halts_readout",
                     "committed_cost_twd", "reservation_twd", "within_reservation", "calls_this_month", "calls_cap_per_month", "within_call_cap", "harm_check", "harm_stop",
                     "cohorts_closed", "cohorts_open", "rows_quarantined", "simulated", "note"]
READOUT_COLUMNS = ["campaign_id", "stratum", "comparison", "arm_a", "arm_b", "n_a", "events_a", "rate_a_pct", "n_b", "events_b", "rate_b_pct", "difference_points", "range_low",
                   "range_high", "save_rate_pct", "break_even_points", "break_even_rule", "verdict", "what_it_rules_out", "as_of", "simulated", "note"]
SIMULATED = "SIMULATED DATA: shows the format of the readout only; no pilot has run; these are not results"
READOUTS_DIR = "pilot_readouts"


@dataclass
class Plan:
    day1: str
    first_send: str
    last_send: str
    day90: str
    tracking_window_days: int
    call_cap_per_month: float
    mismatch_p: float
    boundaries: dict           # arm label (stratum_arm) -> z boundary
    campaigns: dict            # campaign_id -> {stratum, channel, objective, reservation_twd, send_cost_twd, offer_cost_twd, planned: {arm: share}, eligible_share}
    value_kept_twd: float
    offer_cost_twd: float
    s_care_break_even: float
    s_boost_break_even: float
    winback_break_even_share: float
    winback_treated_rate: float
    winback_held_rate: float
    sample_ratio: int
    demo: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}

    @classmethod
    def from_dict(cls, d: dict) -> "Plan":
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})


def plan_from_tables(cells: pd.DataFrame, campaigns: pd.DataFrame, register: pd.DataFrame, break_evens: pd.DataFrame, lift: pd.DataFrame, boundaries: dict, dates: dict, cfg: dict) -> Plan:
    reg = dict(zip(register["id"], pd.to_numeric(register["base"], errors="coerce")))
    be = {str(r["item"]): float(r["break_even"]) for _, r in break_evens[break_evens["scenario"] == "base"].iterrows()}
    cb = lift[(lift["pool_kind"] == "offer") & (lift["pool"] == "comeback_offer")].iloc[0]
    camps = {}
    for cid, sub in cells.groupby("campaign_id"):
        row = campaigns.set_index("campaign_id").loc[cid]
        total = float(sub["selected"].sum())
        planned = {arm: (float(s["selected"].sum()) / total if total else 0.0) for arm, s in sub.groupby("arm")}
        contacts = float(row["contacts"])
        camps[cid] = {"stratum": sub.iloc[0]["stratum"], "channel": row["channel"], "objective": row["objective"], "reservation_twd": float(row["reserved_total_twd"]),
                      "send_cost_twd": float(row["reserved_sends_twd"]) / contacts if contacts else 0.0,
                      "offer_cost_twd": float(row["reserved_offers_twd"]) / float(row["offer_offered"]) / (1.0 if row["objective"] == "retention" else _wilson_rate(cb)) if float(row["offer_offered"]) else 0.0,
                      "planned": planned, "eligible_share": float(row["eligible_share"]) if str(row["eligible_share"]) not in ("", "nan") else 1.0,
                      "cells": [{"cell": c["eligibility"], "arm": c["arm"], "selected_sample": int(c["selected_sample"]), "selected": float(c["selected"])} for _, c in sub.iterrows()]}
    return Plan(day1=dates["day1"], first_send=dates["first_send"], last_send=dates["last_send"], day90=dates["day90"], tracking_window_days=int(cfg["facts"]["tracking_window_days"]["value"]),
                call_cap_per_month=float(cfg["facts"]["call_cap_per_month"]["value"]), mismatch_p=float(cfg["pilot"]["sample_ratio_mismatch_p"]), boundaries=dict(boundaries), campaigns=camps,
                value_kept_twd=float(reg["g1_kept_value_twd"]), offer_cost_twd=float(reg["offer_cost_data_boost"]), s_care_break_even=be["care-only break-even save rate s_care*"],
                s_boost_break_even=be["care plus Data boost break-even save rate s_boost*"], winback_break_even_share=be["win-back break-even caused share of credited revenue"],
                winback_treated_rate=float(cb["rate_treated_pct"]) / 100, winback_held_rate=float(cb["rate_held_pct"]) / 100, sample_ratio=int(cfg["facts"]["sample_ratio"]["value"]),
                demo={"multiplier": int(cfg["pilot"]["demo_multiplier"]), "effects_points": dict(cfg["pilot"]["demo_effects_points"]), "seed": int(cfg["pilot"]["demo_seed"])})


def _wilson_rate(cb) -> float:
    from formosa.analysis.stats import wilson_ci

    return wilson_ci(int(cb["conv_treated"]), int(cb["rows_treated"]))[1] / 100.0


def load_plan(path) -> Plan:
    path = Path(path)
    if not path.is_file():
        raise InputError("Cannot find the pilot plan %s. Run `python run.py` first (it writes 06_pilot_plan.json), or give --plan FILE." % path.name)
    return Plan.from_dict(json.loads(path.read_text(encoding="utf-8")))


# ---------------------------------------------------------------- the outcomes file

def read_outcomes(path) -> tuple:
    """(clean rows, quarantined rows with a reason). A missing column is an InputError in plain English."""
    path = Path(path)
    if not path.is_file():
        raise InputError("Cannot find the outcomes file %s. Give the path to the pilot's daily records CSV with the columns %s." % (path.name, ", ".join(OUTCOME_COLUMNS)))
    try:
        df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    except (UnicodeDecodeError, pd.errors.ParserError) as exc:
        raise InputError("Cannot read %s as a CSV (%s). Save it as UTF-8 with a header row." % (path.name, type(exc).__name__)) from exc
    df.columns = [str(c).strip() for c in df.columns]
    missing = [c for c in OUTCOME_COLUMNS if c not in df.columns]
    if missing:
        raise InputError("The outcomes file %s is missing the column%s %s. It needs these columns, in any order: %s. Extra columns are ignored." % (
            path.name, "s" if len(missing) > 1 else "", ", ".join(missing), ", ".join(OUTCOME_COLUMNS)))
    return clean_outcomes(df)


def clean_outcomes(df: pd.DataFrame) -> tuple:
    keep = [c for c in OUTCOME_COLUMNS + ["eligibility"] if c in df.columns]
    out = df[keep].copy()
    for c in keep:
        out[c] = out[c].astype(str).str.strip()
    reasons = pd.Series("", index=out.index)
    for c in DATE_COLUMNS:
        parsed = pd.to_datetime(out[c].where(out[c] != "", None), format="%Y-%m-%d", errors="coerce")
        bad = (out[c] != "") & parsed.isna()
        reasons[bad & (reasons == "")] = "%s is not a date (YYYY-MM-DD)" % c
        out[c] = parsed.dt.strftime("%Y-%m-%d").fillna("")
    out["arm"] = out["arm"].str.lower()
    out["stratum"] = out["stratum"].str.lower().str.replace("winback", "win-back")
    out["contacted"] = out["contacted"].str.lower().str[:1]
    bad = ~out["arm"].isin(ARMS)
    reasons[bad & (reasons == "")] = "arm is not one of " + ", ".join(ARMS)
    reasons[(out["assigned_on"] == "") & (reasons == "")] = "assigned_on is blank"
    reasons[(out["sub_id"] == "") & (reasons == "")] = "sub_id is blank"
    quarantined = out[reasons != ""].copy()
    quarantined["reason"] = reasons[reasons != ""]
    return out[reasons == ""].reset_index(drop=True), quarantined.reset_index(drop=True)


# ---------------------------------------------------------------- the weekly scorecard

def _left_by(rows: pd.DataFrame, as_of: str) -> pd.Series:
    return (rows["left_on"] != "") & (rows["left_on"] <= as_of) & (rows["left_on"] >= rows["assigned_on"])


def _z(k1, n1, k2, n2) -> float:
    if not n1 or not n2:
        return float("nan")
    p1, p2 = k1 / n1, k2 / n2
    pooled = (k1 + k2) / (n1 + n2)
    se = (pooled * (1 - pooled) * (1 / n1 + 1 / n2)) ** 0.5
    return (p1 - p2) / se if se > 0 else 0.0


def scorecard(outcomes: pd.DataFrame, plan: Plan, as_of: str, quarantined: int = 0, simulated: bool = False) -> pd.DataFrame:
    rows = []
    month = as_of[:7]
    for cid, sub in outcomes.groupby("campaign_id", sort=True):
        sub = sub[sub["assigned_on"] <= as_of]
        camp = plan.campaigns.get(cid)
        if camp is None:
            rows.append({c: "" for c in SCORECARD_COLUMNS} | {"campaign_id": cid, "as_of": as_of, "assigned": int(len(sub)), "simulated": SIMULATED if simulated else "",
                                                                "note": "no such campaign in the pilot plan; rows ignored"})
            continue
        counts = sub["arm"].value_counts()
        planned = camp["planned"]
        observed = [int(counts.get(a, 0)) for a in planned]
        expected = [len(sub) * s for s in planned.values()]
        chi, p = sp_stats.chisquare(observed, expected) if len(sub) and len(planned) > 1 and all(e > 0 for e in expected) else (float("nan"), float("nan"))
        contacted = sub[(sub["arm"] != "held_back") & (sub["contacted"] == "y")]
        accepted = sub[sub["offer_accepted_on"] != ""]
        committed = len(contacted) * camp["send_cost_twd"] + len(accepted) * camp["offer_cost_twd"]
        calls = int((contacted["assigned_on"].str[:7] == month).sum()) if camp["channel"] == "Outbound Call" else 0
        harm, stop = [], False
        held = sub[sub["arm"] == "held_back"]
        for arm in ("care_only", "care_boost"):
            a = sub[sub["arm"] == arm]
            if not len(a):
                continue
            h = held
            if arm == "care_boost" and "eligibility" in sub.columns and (sub["eligibility"] != "").any():
                h = held[held["eligibility"] == "eligible"]
            z = _z(int(_left_by(a, as_of).sum()), len(a), int(_left_by(h, as_of).sum()), len(h))
            bound = plan.boundaries.get("%s_%s" % (camp["stratum"], arm))
            fired = bool(bound is not None and z == z and z > bound)
            stop = stop or fired
            harm.append("%s: churn %.2f%% against held back %.2f%%, z %.2f against the boundary %s%s" % (
                arm, 100 * _left_by(a, as_of).mean(), 100 * _left_by(h, as_of).mean() if len(h) else float("nan"), z if z == z else 0.0,
                "%.2f" % bound if bound is not None else "n/a", " STOP" if fired else ""))
        closed_by = (pd.to_datetime(sub["assigned_on"]) + pd.Timedelta(days=plan.tracking_window_days)).dt.strftime("%Y-%m-%d")
        weeks = pd.to_datetime(sub["assigned_on"]).dt.to_period("W").astype(str)
        closed = int(weeks[closed_by <= as_of].nunique())
        rows.append({"campaign_id": cid, "stratum": camp["stratum"], "as_of": as_of, "assigned": int(len(sub)),
                     "assigned_by_arm": "; ".join("%s %d" % (a, c) for a, c in zip(planned, observed)), "planned_shares": "; ".join("%s %.3f" % (a, s) for a, s in planned.items()),
                     "sample_ratio_chi_square": r4(chi), "sample_ratio_p": r4(p), "sample_ratio_halts_readout": bool(p == p and p < plan.mismatch_p),
                     "committed_cost_twd": r2(committed), "reservation_twd": r2(camp["reservation_twd"]), "within_reservation": bool(committed <= camp["reservation_twd"]),
                     "calls_this_month": calls, "calls_cap_per_month": plan.call_cap_per_month if camp["channel"] == "Outbound Call" else "",
                     "within_call_cap": bool(calls <= plan.call_cap_per_month) if camp["channel"] == "Outbound Call" else "", "harm_check": "; ".join(harm) or "n/a (no churn outcome for former customers)",
                     "harm_stop": stop, "cohorts_closed": closed, "cohorts_open": int(weeks.nunique()) - closed, "rows_quarantined": int(quarantined), "simulated": SIMULATED if simulated else "",
                     "note": "committed cost = contacted x send cost + offers accepted x offer cost; a cohort is a week of assignment, closed when its %d-day window has passed; "
                             "effects are read only at day 90 (%s)" % (plan.tracking_window_days, plan.day90)})
    return pd.DataFrame(rows, columns=SCORECARD_COLUMNS)


# ---------------------------------------------------------------- the day-90 readout

def _compare(a: pd.DataFrame, b: pd.DataFrame, event_a: pd.Series, event_b: pd.Series) -> dict:
    ka, na, kb, nb = int(event_a.sum()), int(len(a)), int(event_b.sum()), int(len(b))
    ra = 100.0 * ka / na if na else float("nan")
    rb = 100.0 * kb / nb if nb else float("nan")
    low, high = newcomb_diff_ci(ka, na, kb, nb)
    return {"n_a": na, "events_a": ka, "rate_a_pct": r2(ra), "n_b": nb, "events_b": kb, "rate_b_pct": r2(rb), "difference_points": r2(ra - rb), "range_low": r2(low), "range_high": r2(high)}


def readout(outcomes: pd.DataFrame, plan: Plan, as_of: str, simulated: bool = False) -> pd.DataFrame:
    rows = []
    tag = SIMULATED if simulated else ""
    if as_of < plan.day90:
        rows.append({c: "" for c in READOUT_COLUMNS} | {"comparison": "not yet day 90", "as_of": as_of, "simulated": tag, "verdict": "no result before the decision read on %s (stop rule 5)" % plan.day90,
                                                        "note": "the weekly scorecard is the only output before day 90"})
        return pd.DataFrame(rows, columns=READOUT_COLUMNS)
    day90 = plan.day90
    for cid, sub in outcomes.groupby("campaign_id", sort=True):
        camp = plan.campaigns.get(cid)
        if camp is None:
            continue
        sub = sub[sub["assigned_on"] <= day90]
        stratum = camp["stratum"]
        if camp["objective"] == "retention":
            held, care, boost = (sub[sub["arm"] == a] for a in ("held_back", "care_only", "care_boost"))
            left = lambda f: _left_by(f, day90)  # noqa: E731
            if len(care) and len(held):
                c = _compare(care, held, left(care), left(held))
                churn_held = c["rate_b_pct"] / 100
                save = (c["rate_b_pct"] - c["rate_a_pct"]) / c["rate_b_pct"] if c["rate_b_pct"] else float("nan")
                be_points = economics.break_even_drop_points(churn_held, plan.value_kept_twd, 0.0, camp["send_cost_twd"])
                shown = c["range_high"] < 0 and save > plan.s_care_break_even
                verdict = ("roll out care contacts on this channel: churn below held back (interval below zero) and the implied save rate %.1f%% is above s_care* %.2f%%" % (100 * save, 100 * plan.s_care_break_even)
                           if shown else ("harm: churn above held back (interval above zero); the arm would have stopped under rule 1" if c["range_low"] > 0 else
                                          "not shown: the interval includes zero; care only at this size cannot be told from no effect"))
                rows.append({"campaign_id": cid, "stratum": stratum, "comparison": "care only against held back (churn to day 90, intention to treat)", "arm_a": "care_only", "arm_b": "held_back",
                             **c, "save_rate_pct": r2(100 * save), "break_even_points": r2(be_points), "break_even_rule": "care pays when the drop exceeds 100 f / V = %.2f points (s_care* %.2f%%)" % (be_points, 100 * plan.s_care_break_even),
                             "verdict": verdict, "what_it_rules_out": "a drop larger than %.2f points (save rate %.1f%%) and a rise larger than %.2f points" % (
                                 -c["range_low"], 100 * (-c["range_low"] / 100) / churn_held if churn_held else float("nan"), c["range_high"]), "as_of": as_of, "simulated": tag,
                             "note": "difference = care minus held back; Newcombe 95% range; save rate = (held back minus care) / held back"})
            if len(boost) and len(care):
                care_e, held_e = care, held
                if "eligibility" in sub.columns and (sub["eligibility"] != "").any():
                    care_e = care[care["eligibility"] == "eligible"]
                c = _compare(boost, care_e, left(boost), left(care_e))
                churn_care = c["rate_b_pct"] / 100
                be_points = economics.boost_over_care_drop_points(churn_care, plan.value_kept_twd, plan.offer_cost_twd)
                helps = c["range_high"] < 0
                pays = -c["difference_points"] >= be_points
                verdict = ("add the Data boost: it helps (interval below zero) and pays (the drop of %.2f points is at least the break-even %.2f)" % (-c["difference_points"], be_points) if helps and pays
                           else ("the boost helps but does not pay at this drop: care only" if helps else "care only: the boost cannot be told from care alone at this size"))
                rows.append({"campaign_id": cid, "stratum": stratum, "comparison": "care plus Data boost against care only (churn to day 90; boost-eligible customers)", "arm_a": "care_boost", "arm_b": "care_only",
                             **c, "save_rate_pct": r2(100 * (c["rate_b_pct"] - c["rate_a_pct"]) / c["rate_b_pct"]) if c["rate_b_pct"] else float("nan"), "break_even_points": r2(be_points),
                             "break_even_rule": "boost pays when its extra drop exceeds 100 d (1 - churn care) / (V - d) = %.2f points" % be_points, "verdict": verdict,
                             "what_it_rules_out": "an extra drop larger than %.2f points" % (-c["range_low"]), "as_of": as_of, "simulated": tag,
                             "note": "difference = boost minus care; the comparison uses the boost-eligible cell when the file carries an eligibility column"})
        else:
            held, cont = sub[sub["arm"] == "held_back"], sub[sub["arm"] == "contacted"]
            if len(cont) and len(held):
                window = plan.tracking_window_days
                ret = lambda f: (f["returned_on"] != "") & ((pd.to_datetime(f["returned_on"]) - pd.to_datetime(f["assigned_on"])).dt.days.between(0, window - 1))  # noqa: E731
                c = _compare(cont, held, ret(cont), ret(held))
                share = c["difference_points"] / c["rate_a_pct"] if c["rate_a_pct"] else float("nan")
                ok = c["range_low"] > 0 and share > plan.winback_break_even_share
                verdict = ("continue win-back: the return lift excludes zero and the implied caused share %.1f%% is above the break-even %.2f%%" % (100 * share, 100 * plan.winback_break_even_share) if ok
                           else "not shown: %s" % ("the interval includes zero" if c["range_low"] <= 0 else "the caused share %.1f%% is below the break-even %.2f%%" % (100 * share, 100 * plan.winback_break_even_share)))
                rows.append({"campaign_id": cid, "stratum": stratum, "comparison": "win-back: returns within %d days, contacted against held back" % window, "arm_a": "contacted", "arm_b": "held_back", **c,
                             "save_rate_pct": float("nan"), "break_even_points": r2(100 * plan.winback_break_even_share * c["rate_a_pct"] / 100),
                             "break_even_rule": "the lift must exceed the break-even caused share %.2f%% x the contacted return rate" % (100 * plan.winback_break_even_share), "verdict": verdict,
                             "what_it_rules_out": "a lift larger than %.2f points" % c["range_high"], "as_of": as_of, "simulated": tag, "note": "difference = contacted minus held back; Newcombe 95% range"})
    return pd.DataFrame(rows, columns=READOUT_COLUMNS)


# ---------------------------------------------------------------- files and the demo

def _new_folder(base: Path, name: str) -> Path:
    candidate = base / name
    n = 1
    while candidate.exists():
        n += 1
        candidate = base / ("%s_%d" % (name, n))
    candidate.mkdir(parents=True)
    return candidate


def markdown(score: pd.DataFrame, read: pd.DataFrame, as_of: str, simulated: bool, quarantined: pd.DataFrame) -> str:
    title = "# %sPilot readout as of %s" % ("SIMULATED DATA: ", as_of) if simulated else "# Pilot readout as of %s" % as_of
    lines = [title, ""]
    if simulated:
        lines += [SIMULATED + ".", ""]
    lines += ["## Weekly scorecard" + (" (SIMULATED DATA)" if simulated else ""), "", "| Campaign | Assigned (by arm) | Sample-ratio p | Committed against reservation | Calls this month | Harm check | Cohorts closed / open |", "|---|---|---:|---|---|---|---|"]
    for _, r in score.iterrows():
        lines.append("| %s | %s (%s) | %s | NT$%s of NT$%s | %s | %s | %s / %s |" % (r["campaign_id"], r["assigned"], r["assigned_by_arm"], r["sample_ratio_p"], "{:,}".format(int(round(float(r["committed_cost_twd"] or 0)))),
                                                                                    "{:,}".format(int(round(float(r["reservation_twd"] or 0)))), r["calls_this_month"], str(r["harm_check"]).replace("|", "/"), r["cohorts_closed"], r["cohorts_open"]))
    lines += ["", "## Day-90 readout" + (" (SIMULATED DATA)" if simulated else ""), "", "| Campaign | Comparison | Rate a | Rate b | Difference (points) | 95% range | Break-even (points) | Verdict |", "|---|---|---:|---:|---:|---|---:|---|"]
    for _, r in read.iterrows():
        lines.append("| %s | %s | %s | %s | %s | %s to %s | %s | %s |" % (r["campaign_id"], r["comparison"], r["rate_a_pct"], r["rate_b_pct"], r["difference_points"], r["range_low"], r["range_high"], r["break_even_points"], r["verdict"]))
    if len(quarantined):
        lines += ["", "Rows quarantined: %d (for example %s)." % (len(quarantined), "; ".join(quarantined["reason"].head(3)))]
    lines.append("")
    return "\n".join(lines)


def run_readout(outcomes_path, as_of=None, out_dir=None, plan_path=None, paths=None) -> dict:
    from formosa.paths import Paths

    paths = paths or Paths.resolve()
    plan = load_plan(Path(plan_path) if plan_path else paths.shipped_dir / "06_pilot_plan.json")
    outcomes, quarantined = read_outcomes(outcomes_path)
    if as_of:
        try:
            as_of = dt.date.fromisoformat(str(as_of)).isoformat()
        except ValueError as exc:
            raise InputError("--as-of %r is not a date (YYYY-MM-DD)." % as_of) from exc
    else:
        dates = [d for c in DATE_COLUMNS for d in outcomes[c] if d]
        as_of = max(dates) if dates else plan.day90
    simulated = bool(len(outcomes) and outcomes["sub_id"].astype(str).str.startswith("SIM").all())
    score = scorecard(outcomes, plan, as_of, len(quarantined), simulated)
    read = readout(outcomes, plan, as_of, simulated)
    base = Path(out_dir).resolve() if out_dir else paths.output_dir / READOUTS_DIR
    folder = _new_folder(base, as_of)
    files = [write_csv(score, folder / ("scorecard_%s.csv" % as_of)), write_csv(read, folder / ("readout_%s.csv" % as_of)),
             write_text(markdown(score, read, as_of, simulated, quarantined), folder / ("readout_%s.md" % as_of))]
    if len(quarantined):
        files.append(write_csv(quarantined, folder / "quarantined_rows.csv"))
    return {"folder": paths.rel(folder), "files": [f.name for f in files], "as_of": as_of, "rows": int(len(outcomes)), "quarantined": int(len(quarantined)), "simulated": simulated,
            "harm_stop": bool(score["harm_stop"].astype(bool).any()) if len(score) else False, "readout_rows": int(len(read))}


def generate_demo(plan: Plan, base_churn: float, cfg: dict, multiplier=None, effects=None, seed=None) -> pd.DataFrame:
    """Synthetic outcomes: the planned cells at sample scale (selected at scale / the sample ratio) x multiplier, with stated effects
    (churn points against held back; win-back return points)."""
    rng = np.random.default_rng(int(seed if seed is not None else plan.demo["seed"]))
    mult = int(multiplier if multiplier is not None else plan.demo["multiplier"])
    eff = dict(effects if effects is not None else plan.demo["effects_points"])
    first, last = dt.date.fromisoformat(plan.first_send), dt.date.fromisoformat(plan.last_send)
    day90 = dt.date.fromisoformat(plan.day90)
    window = (last - first).days + 1
    rows = []
    n_id = 0
    for cid, camp in sorted(plan.campaigns.items()):
        for cell in camp["cells"]:
            n = int(round(cell["selected"] / plan.sample_ratio * mult))
            if not n:
                continue
            arm = cell["arm"]
            if camp["objective"] == "retention":
                rate = base_churn + eff.get("%s_%s" % (camp["stratum"], arm), 0.0) / 100.0
            else:
                rate = plan.winback_held_rate + (eff.get("winback_contacted", 0.0) / 100.0 if arm == "contacted" else 0.0)
            rate = min(max(rate, 0.0), 1.0)
            offsets = rng.integers(0, window, size=n)
            event = rng.random(n) < rate
            for i in range(n):
                n_id += 1
                a = first + dt.timedelta(days=int(offsets[i]))
                left = returned = accepted = ""
                if camp["objective"] == "retention":
                    if event[i]:
                        left = (a + dt.timedelta(days=int(rng.integers(0, max(1, (day90 - a).days + 1))))).isoformat()
                    if arm == "care_boost" and rng.random() < 0.5:
                        accepted = (a + dt.timedelta(days=int(rng.integers(0, 7)))).isoformat()
                else:
                    if event[i]:
                        returned = (a + dt.timedelta(days=int(rng.integers(0, plan.tracking_window_days)))).isoformat()
                rows.append({"sub_id": "SIM%07d" % n_id, "campaign_id": cid, "stratum": camp["stratum"], "arm": arm, "eligibility": cell["cell"] if camp["objective"] == "retention" else "",
                             "assigned_on": a.isoformat(), "contacted": "n" if arm == "held_back" else "y", "offer_accepted_on": accepted, "left_on": left, "returned_on": returned,
                             "simulated": SIMULATED})
    return pd.DataFrame(rows, columns=OUTCOME_COLUMNS[:4] + ["eligibility"] + OUTCOME_COLUMNS[4:] + ["simulated"])
