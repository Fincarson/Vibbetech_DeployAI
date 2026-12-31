"""clean_subscribers(raw, ctx) -> the customers table (one row per sub_id).

Input columns (text, blanks as ""): sub_id, plan_type, monthly_arpu_twd, tenure_months, data_gb, contract_end,
region, device_tier, churn_flag, churn_date.
Output columns, in order:
  sub_id, plan_type, is_postpaid, is_prepaid, is_family_or_business, monthly_arpu_twd, flag_lowest_bill,
  tenure_months, last_day, join_month_est, data_gb_allowance, unlimited_data, region, device_tier,
  profile_incomplete, contract_end, contract_end_format, contract_status, churn_flag, churn_date,
  active_on_2026_07_01, flag_prepaid_contract_end, flag_contract_end_after_leaving,
  flag_contract_end_30_month_possible
Every step is recorded in ctx.cleaning_log with counts before and after; changed cells go to
ctx.evidence.changes; counts the stage needs later go to ctx.evidence.facts under "subscribers.*".
"""
import pandas as pd

from formosa.cleaning import rules
from formosa.cleaning.dates import day_first_evidence, format_counts, parse_dates
from formosa.cleaning.evidence import evidence
from formosa.cleaning.labels import map_labels
from formosa.cleaning.numbers import to_int64
from formosa.cleaning.text import dedupe_exact, id_pattern_ok, resolve_key_conflicts, trim_frame

TABLE = "subscribers"
LABEL_COLUMNS = ["plan_type", "region", "device_tier"]
DATE_COLUMNS = ["contract_end", "churn_date"]
OUTPUT_COLUMNS = [
    "sub_id", "plan_type", "is_postpaid", "is_prepaid", "is_family_or_business", "monthly_arpu_twd",
    "flag_lowest_bill", "tenure_months", "last_day", "join_month_est", "data_gb_allowance", "unlimited_data",
    "region", "device_tier", "profile_incomplete", "contract_end", "contract_end_format", "contract_status",
    "churn_flag", "churn_date", "active_on_2026_07_01", "flag_prepaid_contract_end",
    "flag_contract_end_after_leaving", "flag_contract_end_30_month_possible",
]
STATUS_IN = "in_contract"
STATUS_ENDING = "ends_within_4_months"
STATUS_OUT = "out_of_contract"
STATUS_PREPAID = "no_contract_prepaid"
STATUS_LEFT = "left"


def _fact(cfg, name):
    return cfg["facts"][name]["value"]


def normalise(raw: pd.DataFrame, ctx) -> tuple:
    """Trim, parse dates, map labels, dedupe, resolve key conflicts. Returns (normalised rows, formats)."""
    ev = evidence(ctx)
    n_raw = len(raw)
    trimmed, changed = trim_frame(raw)
    ctx.record_step(TABLE, "trim whitespace", "strip leading and trailing spaces in every text cell",
                    rules.data_sheet("expect duplicates, mixed formats, missing values and coded values"), "fix",
                    n_raw, n_raw, cells_changed=sum(changed.values()), guarded_by="test_labels.py",
                    note="; ".join("%s %d" % kv for kv in sorted(changed.items())) or "no padded cells")
    ev.facts["subscribers.padded_cells"] = dict(changed)

    formats = {}
    norm = trimmed.copy()
    for col in DATE_COLUMNS:
        iso, fmt = parse_dates(trimmed[col])
        formats[col] = fmt
        counts = format_counts(fmt)
        norm[col] = iso
        ctx.record_step(TABLE, "parse " + col,
                        "three explicit patterns (YYYY-MM-DD; D/M/YYYY day first; YYYY-M-D in Chinese); "
                        "anything else becomes blank and is flagged unparsed",
                        rules.data_sheet("Dates written with slashes are day/month/year."), "convert", n_raw, n_raw,
                        cells_changed=counts["day_month_year"] + counts["chinese"], guarded_by="test_dates.py",
                        note="; ".join("%s %d" % (k, v) for k, v in counts.items()))
    ev.facts["subscribers.date_formats_raw"] = {col: format_counts(formats[col]) for col in DATE_COLUMNS}
    ev.facts["subscribers.day_first_raw"] = day_first_evidence(trimmed["contract_end"])

    unexpected_counts = {}
    for col in LABEL_COLUMNS:
        clean, unexpected, _ = map_labels(trimmed[col], col)
        norm[col] = clean
        unexpected_counts[col] = int(unexpected.sum())
        if unexpected.any():
            ctx.logger.warning("Warning: %s.%s has %d values outside the data sheet list, kept as given: %s",
                               TABLE, col, int(unexpected.sum()), sorted(clean[unexpected].unique())[:5])
    ctx.record_step(TABLE, "map labels", "trimmed spelling to the data sheet value; values outside the list "
                    "are kept and flagged, never invented",
                    rules.data_sheet("Rate plan type (latest): `prepaid`, `postpaid_basic`, `postpaid_premium`, "
                                     "`family`, `business`"), "flag", n_raw, n_raw,
                    cells_changed=sum(unexpected_counts.values()), guarded_by="test_labels.py",
                    note="unexpected values: " + "; ".join("%s %d" % kv for kv in sorted(unexpected_counts.items())))
    ev.facts["subscribers.unexpected_labels"] = unexpected_counts

    deduped, removed = dedupe_exact(norm)
    ctx.record_step(TABLE, "drop exact duplicates", "rows equal in every column after trimming and date "
                    "normalising; the first copy stays", rules.data_sheet("expect duplicates"), "drop",
                    n_raw, len(deduped), guarded_by="test_clean_known_answers.py")
    ev.facts["subscribers.duplicates_removed"] = removed

    survivors, set_aside = resolve_key_conflicts(deduped, "sub_id")
    ctx.record_step(TABLE, "resolve key conflicts", "rows that share sub_id but differ: the most complete row "
                    "stays (ties: first in file order); the other is set aside", rules.TEAM_ASSUMPTION, "drop",
                    len(deduped), len(survivors), guarded_by="check keys unique",
                    note="%d rows set aside" % len(set_aside))
    ev.facts["subscribers.key_conflicts"] = len(set_aside)
    ev.facts["subscribers.set_aside"] = set_aside

    ok = id_pattern_ok(survivors["sub_id"], "sub_id") & (survivors["sub_id"] != "")
    ctx.record_step(TABLE, "check id pattern", "sub_id is SUB plus six digits and never blank", rules.CHECK_WE_RAN,
                    "check", len(survivors), len(survivors), cells_changed=int((~ok).sum()),
                    guarded_by="check keys match pattern")
    ev.facts["subscribers.id_pattern_bad"] = int((~ok).sum())

    ev.facts["subscribers.date_formats_clean"] = {col: format_counts(formats[col][survivors.index])
                                                  for col in DATE_COLUMNS}
    ev.facts["subscribers.day_first_clean"] = day_first_evidence(trimmed.loc[survivors.index, "contract_end"])
    for col in DATE_COLUMNS:
        for name, n_before in ev.facts["subscribers.date_formats_raw"][col].items():
            ev.date_formats.add(TABLE, col, name, n_before, ev.facts["subscribers.date_formats_clean"][col][name])
    raw_ev, clean_ev = ev.facts["subscribers.day_first_raw"], ev.facts["subscribers.day_first_clean"]
    for key in ("first_number_above_12", "second_number_above_12", "ambiguous_either_way"):
        ev.date_formats.add(TABLE, "contract_end", "day_month_year: " + key.replace("_", " "), raw_ev[key], clean_ev[key])

    # value-level changes on the surviving rows: trimming and label mapping, then date reformatting
    kept_raw = raw.loc[survivors.index]
    for col in LABEL_COLUMNS:
        ev.changes.add(TABLE, survivors["sub_id"], col, kept_raw[col], survivors[col], "trim and map label")
    for col in DATE_COLUMNS:
        ev.changes.add(TABLE, survivors["sub_id"], col, kept_raw[col], survivors[col], "date written as YYYY-MM-DD")
    return survivors, {col: formats[col][survivors.index] for col in DATE_COLUMNS}


def clean_subscribers(raw: pd.DataFrame, ctx) -> pd.DataFrame:
    ev = evidence(ctx)
    cfg = ctx.config
    today = pd.Timestamp(_fact(cfg, "today"))
    unlimited_code = int(_fact(cfg, "unlimited_data_code"))
    postpaid = list(_fact(cfg, "postpaid_plans"))
    not_in_pilot = list(_fact(cfg, "not_in_pilot_plans"))
    window_months = int(_fact(cfg, "renewal_window_months"))
    gap_days = int(cfg["assumptions"]["contract_end_after_leaving_days"])
    premium_days = int(cfg["assumptions"]["premium_contract_max_days"])

    rows, formats = normalise(raw, ctx)
    n = len(rows)
    out = pd.DataFrame(index=rows.index)
    out["sub_id"] = rows["sub_id"]
    out["plan_type"] = rows["plan_type"]
    out["is_postpaid"] = rows["plan_type"].isin(postpaid).astype("boolean")
    out["is_prepaid"] = (rows["plan_type"] == "prepaid").astype("boolean")
    out["is_family_or_business"] = rows["plan_type"].isin(not_in_pilot).astype("boolean")

    converted = {}
    bill, converted["monthly_arpu_twd"], bad_bill = to_int64(rows["monthly_arpu_twd"])
    tenure, converted["tenure_months"], bad_tenure = to_int64(rows["tenure_months"])
    gb, converted["data_gb"], bad_gb = to_int64(rows["data_gb"])
    churn_flag, converted["churn_flag"], bad_flag = to_int64(rows["churn_flag"])
    bad = int(bad_bill.sum() + bad_tenure.sum() + bad_gb.sum() + bad_flag.sum())
    ctx.record_step(TABLE, "convert numbers", "text with a decimal point to whole numbers (Int64); blank stays "
                    "blank; a value that is not a whole number becomes blank and is counted here",
                    rules.CHECK_WE_RAN, "convert", n, n, cells_changed=sum(converted.values()),
                    guarded_by="test_value_changes.py",
                    note="; ".join("%s %d" % kv for kv in sorted(converted.items())) + "; unparseable %d" % bad)
    ev.facts["subscribers.unparseable_numbers"] = bad
    if bad:
        ctx.logger.warning("Warning: %d subscriber number cells could not be read as whole numbers and were "
                           "left blank", bad)

    out["monthly_arpu_twd"] = bill
    lowest = bill.min()
    out["flag_lowest_bill"] = (bill == lowest).fillna(False).astype("boolean")
    ev.facts["subscribers.lowest_bill"] = int(lowest) if pd.notna(lowest) else None
    ev.facts["subscribers.lowest_bill_rows"] = int((bill == lowest).sum())
    ev.facts["subscribers.lowest_bill_plans"] = rows.loc[(bill == lowest).fillna(False), "plan_type"].value_counts().to_dict()
    ctx.record_step(TABLE, "flag lowest bill", "the lowest monthly bill in the file is kept and flagged, not "
                    "treated as an error", rules.TEAM_ASSUMPTION, "flag", n, n,
                    cells_changed=ev.facts["subscribers.lowest_bill_rows"], guarded_by="test_clean_known_answers.py",
                    note="lowest bill NT$%s" % ev.facts["subscribers.lowest_bill"])

    out["tenure_months"] = tenure
    churn_dates = pd.to_datetime(rows["churn_date"].where(rows["churn_date"] != "", None), format="%Y-%m-%d")
    left = churn_flag == 1
    last_day = churn_dates.where(left, today)
    out["last_day"] = last_day.dt.strftime("%Y-%m-%d")
    join_period = last_day.dt.to_period("M") - tenure.fillna(0).astype(int).to_numpy()
    out["join_month_est"] = join_period.astype(str).where(tenure.notna(), "")

    unlimited = gb == unlimited_code
    out["data_gb_allowance"] = gb.where(~unlimited.fillna(False), pd.NA)
    out["unlimited_data"] = unlimited.astype("boolean")
    ev.changes.add(TABLE, rows["sub_id"], "data_gb",
                   rows["data_gb"].where(unlimited.fillna(False), ""), pd.Series("", index=rows.index),
                   "%d means unlimited: allowance blank, unlimited_data True" % unlimited_code)
    ev.facts["subscribers.unlimited"] = int(unlimited.fillna(False).sum())
    ev.facts["subscribers.unlimited_by_plan"] = rows.loc[unlimited.fillna(False), "plan_type"].value_counts().to_dict()
    ev.facts["subscribers.allowance_values"] = sorted(int(v) for v in out["data_gb_allowance"].dropna().unique())
    ctx.record_step(TABLE, "split data_gb", "%d means unlimited: the allowance becomes blank and unlimited_data "
                    "True, so no average ever includes the code" % unlimited_code,
                    rules.data_sheet("In `data_gb`, 999 means unlimited."), "fix", n, n,
                    cells_changed=ev.facts["subscribers.unlimited"], guarded_by="test_golden_subscribers.py")

    blanks = {col: int((rows[col] == "").sum()) for col in rules.PROFILE_COLUMNS}
    blank_count = (rows[rules.PROFILE_COLUMNS] == "").sum(axis=1)
    ev.facts["subscribers.profile_blanks"] = blanks
    ev.facts["subscribers.profile_incomplete"] = int((blank_count >= 1).sum())
    ev.facts["subscribers.profile_two_blanks"] = int((blank_count >= 2).sum())
    ev.facts["subscribers.profile_three_blanks"] = int((blank_count >= 3).sum())
    out["region"] = rows["region"].where(rows["region"] != "", rules.UNKNOWN_LABEL)
    out["device_tier"] = rows["device_tier"].where(rows["device_tier"] != "", rules.UNKNOWN_LABEL)
    out["profile_incomplete"] = (blank_count >= 1).astype("boolean")
    for col in ("region", "device_tier"):
        ev.changes.add(TABLE, rows["sub_id"], col, rows[col], out[col], "blank becomes the category Unknown")
    ctx.record_step(TABLE, "flag incomplete profiles", "a blank region or device_tier becomes the explicit "
                    "category Unknown; a blank data_gb stays blank; profile_incomplete marks the customer",
                    rules.TEAM_ASSUMPTION, "flag", n, n, cells_changed=blanks["region"] + blanks["device_tier"],
                    guarded_by="test_golden_subscribers.py",
                    note="; ".join("%s blank %d" % kv for kv in sorted(blanks.items())))

    contract_end = pd.to_datetime(rows["contract_end"].where(rows["contract_end"] != "", None), format="%Y-%m-%d")
    out["contract_end"] = rows["contract_end"]
    out["contract_end_format"] = formats["contract_end"].astype(str)
    window_end = today + pd.DateOffset(months=window_months)
    status = pd.Series(STATUS_LEFT, index=rows.index, dtype=object)
    active = ~left.fillna(False)
    prepaid = rows["plan_type"] == "prepaid"
    status[active & prepaid] = STATUS_PREPAID
    not_prepaid_active = active & ~prepaid
    status[not_prepaid_active & (contract_end.isna() | (contract_end < today))] = STATUS_OUT
    status[not_prepaid_active & (contract_end >= today) & (contract_end <= window_end)] = STATUS_ENDING
    status[not_prepaid_active & (contract_end > window_end)] = STATUS_IN
    out["contract_status"] = status
    ev.facts["subscribers.contract_status"] = status[active].value_counts().to_dict()
    ev.facts["subscribers.contract_ends_on_window_end"] = int((not_prepaid_active & (contract_end == window_end)).sum())
    ctx.record_step(TABLE, "set contract_status", "as of %s: prepaid customers no_contract_prepaid; blank or past "
                    "contract_end out_of_contract (blank means no fixed-term contract); within %d months "
                    "ends_within_%d_months (both ends included); later in_contract; leavers left"
                    % (today.date(), window_months, window_months),
                    rules.fact_sheet("Postpaid customers out of contract or within four months of the contract end"),
                    "flag", n, n, cells_changed=n, guarded_by="test_clean_known_answers.py",
                    note="; ".join("%s %d" % kv for kv in sorted(ev.facts["subscribers.contract_status"].items())))

    out["churn_flag"] = churn_flag
    out["churn_date"] = rows["churn_date"]
    out["active_on_2026_07_01"] = (churn_flag == 0).fillna(False).astype("boolean")
    agree = ((churn_flag == 1) == (rows["churn_date"] != "")).fillna(False)
    ev.facts["subscribers.churn_fields_disagree"] = int((~agree).sum())
    ctx.record_step(TABLE, "check churn fields", "churn_flag is 1 exactly when churn_date is present",
                    rules.data_sheet("1 if the customer left between 1 January and 30 June 2026, 0 if still a "
                                     "customer on 1 July 2026"), "check", n, n,
                    cells_changed=ev.facts["subscribers.churn_fields_disagree"], guarded_by="check churn fields agree")
    ev.facts["subscribers.active"] = int(active.sum())
    ev.facts["subscribers.active_postpaid"] = int((active & out["is_postpaid"].fillna(False)).sum())
    ev.facts["subscribers.left"] = int(left.fillna(False).sum())
    ev.facts["subscribers.plans"] = rows["plan_type"].value_counts().to_dict()
    ev.facts["subscribers.tenure_min"] = int(tenure.min()) if tenure.notna().any() else None
    ev.facts["subscribers.tenure_max"] = int(tenure.max()) if tenure.notna().any() else None

    has_contract = contract_end.notna()
    out["flag_prepaid_contract_end"] = (prepaid & has_contract).astype("boolean")
    ev.facts["subscribers.prepaid_contract_end"] = int((prepaid & has_contract).sum())
    ev.facts["subscribers.prepaid_contract_end_before_last_day"] = int((prepaid & has_contract & (contract_end < last_day)).sum())
    ev.facts["subscribers.prepaid_contract_end_left"] = int((prepaid & has_contract & left.fillna(False)).sum())
    ctx.record_step(TABLE, "flag prepaid contract ends", "a prepaid customer with a contract_end is kept and "
                    "flagged; the date is never read as a contract",
                    rules.fact_sheet("Prepaid customers have no contract and no approved retention offer."), "flag",
                    n, n, cells_changed=ev.facts["subscribers.prepaid_contract_end"], guarded_by="check info counts")

    gap = (contract_end - churn_dates).dt.days
    after_leaving = (gap > gap_days).fillna(False)
    out["flag_contract_end_after_leaving"] = after_leaving.astype("boolean")
    premium_possible = after_leaving & (rows["plan_type"] == "postpaid_premium") & (gap <= premium_days).fillna(False)
    out["flag_contract_end_30_month_possible"] = premium_possible.astype("boolean")
    ev.facts["subscribers.contract_end_after_leaving"] = int(after_leaving.sum())
    ev.facts["subscribers.contract_end_after_leaving_by_plan"] = rows.loc[after_leaving, "plan_type"].value_counts().to_dict()
    ev.facts["subscribers.contract_end_after_leaving_gap_min"] = int(gap[after_leaving].min()) if after_leaving.any() else None
    ev.facts["subscribers.contract_end_after_leaving_gap_max"] = int(gap[after_leaving].max()) if after_leaving.any() else None
    ev.facts["subscribers.contract_end_30_month_possible"] = int(premium_possible.sum())
    ev.facts["subscribers.contract_end_after_leaving_active"] = int((after_leaving & active).sum())
    active_far = active & has_contract & (contract_end > today + pd.DateOffset(months=24))
    ev.facts["subscribers.active_contract_end_beyond_24_months"] = int(active_far.sum())
    ev.facts["subscribers.latest_active_contract_end"] = (
        contract_end[active & has_contract].max().strftime("%Y-%m-%d") if (active & has_contract).any() else "")
    ctx.record_step(TABLE, "flag contract ends after leaving", "contract_end more than %d days after churn_date "
                    "is flagged (kept, not changed); premium customers within %d days may hold a real 30-month "
                    "contract and get a second flag" % (gap_days, premium_days),
                    rules.fact_sheet("NT$3,000 toward a new phone on a new 30-month premium contract"), "flag", n, n,
                    cells_changed=ev.facts["subscribers.contract_end_after_leaving"], guarded_by="check info counts",
                    note="premium within 30 months: %d" % ev.facts["subscribers.contract_end_30_month_possible"])

    out = out[OUTPUT_COLUMNS].sort_values("sub_id", kind="mergesort").reset_index(drop=True)
    return out
