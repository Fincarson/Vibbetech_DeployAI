"""Load the tables the brief command needs from 4_outputs when the published run matches this folder exactly.

A published run matches when 4_outputs/run_manifest.json records the same raw-file hashes, the same saved-AI-output
hashes (3_ai_outputs), the same settings hash, the same code hash and the same version as the folder holds now, and
every file to load still has the hash the manifest recorded. Then the tables in SCHEMA are read back from the
published CSVs with their types restored, instead of rerunning five stages in memory (about a minute).
Any difference means rebuild: a cache that does not match is never trusted.

published_run_matches(paths, cfg) -> (True, "") or (False, why in one plain sentence)
load_tables(paths) -> {table key: DataFrame} for every table in SCHEMA (the same columns and types as ctx.tables)
SCHEMA: {table key: (file name, {column: kind})}; kinds: str, object_str (text kept as object dtype), object_int
    (whole numbers or NA as object dtype), boolean, bool, Int64, int64, float64. tests/test_brief_cache.py checks the
    schema against the in-memory tables and that the cached and rebuilt packs are byte for byte the same.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

import formosa
from formosa.core.hashing import iter_data_files, sha256_file
from formosa.core.io import read_csv_text
from formosa.manifest import code_sha256, hash_folder, settings_sha256

SCHEMA = {
    "clean.customers": ("02_customers.csv", {"sub_id": "str", "plan_type": "str", "is_postpaid": "boolean", "is_prepaid": "boolean", "is_family_or_business": "boolean", "monthly_arpu_twd": "Int64", "flag_lowest_bill": "boolean", "tenure_months": "Int64", "last_day": "str", "join_month_est": "str", "data_gb_allowance": "Int64", "unlimited_data": "boolean", "region": "str", "device_tier": "str", "profile_incomplete": "boolean", "contract_end": "object_str", "contract_end_format": "str", "contract_status": "object_str", "churn_flag": "Int64", "churn_date": "object_str", "active_on_2026_07_01": "boolean", "flag_prepaid_contract_end": "boolean", "flag_contract_end_after_leaving": "boolean", "flag_contract_end_30_month_possible": "boolean"}),
    "clean.campaigns": ("02_campaigns.csv", {"campaign_id": "str", "month": "str", "objective": "str", "target_segment": "str", "channel": "str", "channel_type": "str", "offer": "str", "spend_twd": "Int64", "media_twd": "Int64", "messaging_twd": "Int64", "offer_twd": "Int64", "creative_twd": "Int64", "sent": "Int64", "reach": "Int64", "clicks": "Int64", "conversions": "Int64", "revenue_twd": "Int64", "launched_days_after_brief": "Int64", "impressions": "Int64", "holdout_pct": "Int64", "offer_id": "str", "offer_allowed": "boolean", "offer_rule_note": "object_str", "target_segment_quality": "object_str", "spend_identity_ok": "boolean", "blank_pattern_ok": "boolean", "send_cost_ok": "boolean", "holdout_expected": "boolean", "tracking_incomplete": "boolean"}),
    "clean.contacts": ("02_contacts.csv", {"contact_id": "str", "campaign_id": "str", "sub_id": "str", "group": "str", "contact_date": "object_str", "channel": "str", "delivered": "Int64", "opened": "Int64", "clicked": "Int64", "converted": "Int64", "conversion_date": "object_str", "offer_redeemed": "Int64", "revenue_twd": "Int64", "attribution": "str", "channel_type": "str", "objective": "str", "offer_id": "str", "campaign_month": "str", "in_customer_file": "boolean", "conversion_lag_days": "Int64", "window_complete": "boolean", "contact_month_matches_campaign": "boolean", "after_customer_churn": "boolean", "duplicate_credit": "boolean", "holdout_treated_elsewhere_30d": "boolean", "treated_elsewhere_30d": "boolean"}),
    "notes.read": ("03_read_notes.csv", {"ticket_id": "str", "sub_id": "str", "date": "object_str", "date_known": "boolean", "category": "str", "source": "str", "note_sha256": "str", "status": "object_str", "leave_signal": "str", "reasons": "str", "evidence": "str", "confidence": "str", "model": "str", "prompt_version": "str", "needs_review": "boolean", "review_reason": "str"}),
    "analysis.campaign_lift": ("03_campaign_lift.csv", {"pool_kind": "str", "pool": "str", "rows_treated": "int64", "conv_treated": "int64", "rows_held": "int64", "conv_held": "int64", "rate_treated_pct": "float64", "rate_held_pct": "float64", "lift_points": "float64", "range_low": "float64", "range_high": "float64", "caused_share_pct": "float64", "smallest_detectable_lift_points": "float64", "within_noise": "bool", "basis": "str", "note": "str"}),
    "analysis.campaign_money": ("03_campaign_money.csv", {"group_kind": "str", "group": "str", "campaigns": "int64", "spend_twd": "int64", "credited_revenue_twd": "int64", "caused_revenue_twd": "int64", "credited_profit_6m_twd": "int64", "caused_profit_6m_twd": "int64", "campaigns_losing_credited": "int64", "campaigns_losing_caused": "int64", "basis_credited": "str", "basis_caused": "str", "note": "str"}),
    "analysis.cutoff_tests": ("03_cutoff_tests.csv", {"cutoff": "str", "flag": "str", "status": "str", "inputs": "str", "cohort_n": "int64", "flagged_n": "Int64", "flagged_leavers": "Int64", "unflagged_leavers": "Int64", "flagged_churn_pct": "float64", "flagged_low_pct": "float64", "flagged_high_pct": "float64", "unflagged_churn_pct": "float64", "unflagged_low_pct": "float64", "unflagged_high_pct": "float64", "base_churn_pct": "float64", "lift": "float64", "precision_pct": "float64", "recall_pct": "float64", "notes_before_cutoff": "int64", "notes_undated_excluded": "int64", "notes_unknown_in_cohort": "int64", "window_days": "int64", "window_end": "str", "basis": "str", "note": "str"}),
    "analysis.acquisition_channels": ("03_acquisition_channels.csv", {"channel": "str", "campaigns": "object_int", "spend_twd": "object_int", "new_lines": "object_int", "credited_revenue_twd": "object_int", "cost_per_line_twd": "float64", "revenue_per_line_twd": "float64", "roas": "float64", "break_even_roas": "float64", "profit_6m_twd": "object_int", "payback_months": "float64", "campaigns_paying_back": "object_int", "basis": "str", "note": "str"}),
    "sizing.register": ("04_assumptions.csv", {"id": "str", "name": "str", "low": "float64", "base": "float64", "high": "float64", "unit": "str", "type": "str", "source": "str", "where_used": "str", "who_could_confirm": "str", "what_would_change_it": "str", "used": "bool"}),
    "sizing.goal1": ("04_goal1_retention.csv", {"scenario": "str", "arm": "str", "contacts_per_year": "float64", "p": "float64", "tau": "float64", "nonpayment_share": "float64", "p_eff": "float64", "save_rate": "float64", "value_kept_twd": "float64", "offer_cost_twd": "float64", "contact_cost_twd": "float64", "eligible_share": "float64", "value_per_contact_twd": "float64", "break_even_save_rate_pct": "float64", "annual_value_twd": "float64", "retained_revenue_twd": "float64", "horizon": "str", "measure": "str", "basis": "str", "note": "str"}),
    "sizing.goal3": ("04_goal3_new_customers.csv", {"block": "str", "item": "str", "scenario": "str", "incrementality": "float64", "campaigns": "float64", "spend_twd": "float64", "credited_revenue_twd": "float64", "units": "float64", "caused_share": "float64", "cost_per_unit_twd": "float64", "profit_twd": "float64", "change_vs_hold_twd": "float64", "payback_months": "float64", "break_even_pct": "float64", "horizon": "str", "measure": "str", "basis": "str", "note": "str"}),
    "sizing.break_evens": ("04_break_evens.csv", {"goal": "str", "item": "str", "scenario": "str", "break_even": "float64", "unit": "str", "inputs": "str", "note": "str"}),
}
KINDS = ("str", "object_str", "object_int", "boolean", "bool", "Int64", "int64", "float64")
REBUILD_LINE = "%s, rebuilding the tables in memory (about a minute)"
SOURCE_PUBLISHED, SOURCE_REBUILT = "4_outputs", "rebuilt"
CACHED_LINE = "Tables loaded from 4_outputs: the published run matches this folder's data, saved AI outputs, settings and code"


def current_input_hashes(paths) -> dict:
    """The same {relative path: sha256} the run writes into run_manifest.json under inputs."""
    hashes = {rel: sha256_file(p) for rel, p in iter_data_files(paths.data_dir)}
    if paths.ai_dir.is_dir():
        for rel, sha in hash_folder(paths.ai_dir).items():
            hashes["3_ai_outputs/" + rel] = sha
    return hashes


def published_run_matches(paths, cfg) -> tuple:
    """(True, "") when the published run can stand in for a rebuild; else (False, the reason in plain words)."""
    manifest_path = paths.shipped_dir / "run_manifest.json"
    if not manifest_path.is_file():
        return False, "no published run (4_outputs/run_manifest.json not found)"
    try:
        with open(manifest_path, encoding="utf-8") as fh:
            manifest = json.load(fh)
    except (OSError, ValueError):
        return False, "the published run_manifest.json cannot be read"
    if manifest.get("formosa_version") != formosa.__version__:
        return False, "the code version changed since the published run"
    if manifest.get("code_sha256") != code_sha256(paths):
        return False, "the code changed since the published run"
    if manifest.get("settings_sha256") != settings_sha256():
        return False, "the settings changed since the published run"
    if (manifest.get("arguments") or {}).get("new_notes"):
        return False, "the published run used a new notes file"
    if manifest.get("inputs") != current_input_hashes(paths):
        return False, "the raw data or the saved AI outputs changed since the published run"
    outputs = manifest.get("outputs") or {}
    for key, (name, _) in SCHEMA.items():
        path = paths.shipped_dir / name
        rec = outputs.get(name) or {}
        if not path.is_file():
            return False, "%s is missing from 4_outputs" % name
        if rec.get("sha256") != sha256_file(path):
            return False, "%s in 4_outputs differs from the published run" % name
    return True, ""


def _restore(frame: pd.DataFrame, kinds: dict) -> pd.DataFrame:
    out = pd.DataFrame(index=frame.index)
    for col, kind in kinds.items():
        s = frame[col]
        if kind == "str":
            out[col] = s.astype("str")
        elif kind == "object_str":
            out[col] = s.astype(object)
        elif kind == "object_int":
            out[col] = pd.Series([pd.NA if v == "" else int(v) for v in s.tolist()], index=s.index, dtype=object)
        elif kind == "boolean":
            out[col] = s.map({"True": True, "False": False}).astype("boolean")
        elif kind == "bool":
            out[col] = (s == "True").astype(bool)
        elif kind == "Int64":
            out[col] = pd.to_numeric(s.replace("", np.nan), errors="raise").astype("Int64")
        elif kind == "int64":
            out[col] = pd.to_numeric(s, errors="raise").astype("int64")
        elif kind == "float64":
            out[col] = pd.to_numeric(s.replace("", np.nan), errors="raise").astype("float64")
        else:
            raise ValueError("unknown kind %r for column %s" % (kind, col))
    return out


def load_table(folder, key: str) -> pd.DataFrame:
    """One table of SCHEMA read back from `folder` with its types restored."""
    name, kinds = SCHEMA[key]
    frame = read_csv_text(Path(folder) / name)
    missing = [c for c in kinds if c not in frame.columns]
    extra = [c for c in frame.columns if c not in kinds]
    if missing or extra:
        raise ValueError("%s does not have the columns the cache expects (missing %s, extra %s)" % (name, missing, extra))
    return _restore(frame, kinds)


def load_tables(paths) -> dict:
    return {key: load_table(paths.shipped_dir, key) for key in SCHEMA}
