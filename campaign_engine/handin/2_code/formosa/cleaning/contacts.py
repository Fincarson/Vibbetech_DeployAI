"""clean_contacts(raw, campaigns, customers, ctx) -> contacts table (one row per contact_id).

Input (text): contact_id, campaign_id, sub_id, group, contact_date, channel, delivered, opened, clicked, converted,
  conversion_date, offer_redeemed, revenue_twd, attribution.
Output: every input column (trimmed; 0/1 columns and revenue as Int64 with blanks kept) plus
  channel_type, objective, offer_id, campaign_month (from the campaign), in_customer_file, conversion_lag_days,
  window_complete, contact_month_matches_campaign, after_customer_churn, duplicate_credit,
  holdout_treated_elsewhere_30d (held-back rows only), treated_elsewhere_30d (treated rows only).
Every join goes through ctx.merge. Facts the stage reads live in ctx.evidence.facts under "contacts.*".
"""
import pandas as pd

from formosa.cleaning import rules
from formosa.cleaning.dates import format_counts, parse_dates
from formosa.cleaning.evidence import evidence
from formosa.cleaning.labels import map_labels
from formosa.cleaning.numbers import to_int64
from formosa.cleaning.text import dedupe_exact, id_pattern_ok, resolve_key_conflicts, trim_frame

TABLE = "campaign_contacts"
LABEL_COLUMNS = ["group", "channel", "attribution"]
DATE_COLUMNS = ["contact_date", "conversion_date"]
ADDED_COLUMNS = ["channel_type", "objective", "offer_id", "campaign_month", "in_customer_file", "conversion_lag_days",
                 "window_complete", "contact_month_matches_campaign", "after_customer_churn", "duplicate_credit",
                 "holdout_treated_elsewhere_30d", "treated_elsewhere_30d"]


def exposure_elsewhere(rows: pd.DataFrame, ctx, window_days: int) -> dict:
    """For every owned row: was the customer treated by another owned campaign 0 to window_days after the row's
    contact date (both ends included)? Returns three boolean Series over `rows`: any such campaign, one with
    the same objective, one with the same offer. One self-join on sub_id serves all three."""
    owned = rows[rows["channel_type"] == "owned"]
    treated = owned.loc[owned["group"] == "treatment", ["sub_id", "campaign_id", "contact_date", "objective", "offer_id"]]
    treated = treated.rename(columns={"campaign_id": "other_campaign", "contact_date": "other_date",
                                      "objective": "other_objective", "offer_id": "other_offer"})
    left = owned[["contact_id", "sub_id", "campaign_id", "contact_date", "objective", "offer_id"]]
    pairs = ctx.merge(left, treated, on="sub_id", how="inner", validate="many_to_many",
                      name="contacts to other treated contacts of the same customer")
    pairs = pairs[pairs["campaign_id"] != pairs["other_campaign"]]
    start = pd.to_datetime(pairs["contact_date"], format="%Y-%m-%d")
    other = pd.to_datetime(pairs["other_date"], format="%Y-%m-%d")
    gap = (other - start).dt.days
    in_window = pairs[(gap >= 0) & (gap <= window_days)]
    result = {}
    for name, mask in (("any", pd.Series(True, index=in_window.index)),
                       ("same_objective", in_window["objective"] == in_window["other_objective"]),
                       ("same_offer", in_window["offer_id"] == in_window["other_offer"])):
        hit = set(in_window.loc[mask, "contact_id"])
        result[name] = rows["contact_id"].isin(hit)
    return result


def clean_contacts(raw: pd.DataFrame, campaigns: pd.DataFrame, customers: pd.DataFrame, ctx) -> pd.DataFrame:
    ev = evidence(ctx)
    cfg = ctx.config
    n_raw = len(raw)
    trimmed, changed = trim_frame(raw)
    ctx.record_step(TABLE, "trim whitespace", "strip leading and trailing spaces in every text cell",
                    rules.data_sheet("expect duplicates, mixed formats, missing values and coded values"), "fix",
                    n_raw, n_raw, cells_changed=sum(changed.values()), guarded_by="test_labels.py",
                    note="; ".join("%s %d" % kv for kv in sorted(changed.items())) or "no padded cells")
    ev.facts["contacts.padded_cells"] = dict(changed)

    norm = trimmed.copy()
    formats = {}
    for col in DATE_COLUMNS:
        iso, fmt = parse_dates(trimmed[col])
        formats[col] = fmt
        norm[col] = iso
        counts = format_counts(fmt)
        ctx.record_step(TABLE, "parse " + col, "three explicit patterns; anything else becomes blank and is flagged "
                        "unparsed", rules.data_sheet("Dates written with slashes are day/month/year."), "convert",
                        n_raw, n_raw, cells_changed=counts["day_month_year"] + counts["chinese"],
                        guarded_by="test_dates.py", note="; ".join("%s %d" % kv for kv in counts.items()))
    ev.facts["contacts.date_formats_raw"] = {col: format_counts(formats[col]) for col in DATE_COLUMNS}

    unexpected_counts = {}
    for col in LABEL_COLUMNS:
        clean, unexpected, _ = map_labels(trimmed[col], col)
        norm[col] = clean
        unexpected_counts[col] = int(unexpected.sum())
        if unexpected.any():
            ctx.logger.warning("Warning: %s.%s has %d values outside the data sheet list, kept as given: %s",
                               TABLE, col, int(unexpected.sum()), sorted(clean[unexpected].unique())[:5])
    ctx.record_step(TABLE, "map labels", "trimmed spelling to the data sheet value; values outside the list are kept "
                    "and flagged", rules.data_sheet("`treatment` = sent the campaign; `holdout` = chosen for the "
                                                     "campaign but set aside at random and sent nothing"), "flag",
                    n_raw, n_raw, cells_changed=sum(unexpected_counts.values()), guarded_by="test_labels.py",
                    note="unexpected values: " + "; ".join("%s %d" % kv for kv in sorted(unexpected_counts.items())))
    ev.facts["contacts.unexpected_labels"] = unexpected_counts

    deduped, removed = dedupe_exact(norm)
    ctx.record_step(TABLE, "drop exact duplicates", "rows equal in every column after trimming and date normalising; "
                    "the first copy stays", rules.data_sheet("expect duplicates"), "drop", n_raw, len(deduped),
                    guarded_by="test_clean_known_answers.py")
    ev.facts["contacts.duplicates_removed"] = removed
    ev.facts["contacts.duplicates_by_group"] = norm.loc[~norm.index.isin(deduped.index), "group"].value_counts().to_dict()
    rows, set_aside = resolve_key_conflicts(deduped, "contact_id")
    ctx.record_step(TABLE, "resolve key conflicts", "rows that share contact_id but differ: the most complete row "
                    "stays (ties: first in file order); the other is set aside", rules.TEAM_ASSUMPTION, "drop",
                    len(deduped), len(rows), guarded_by="check keys unique", note="%d rows set aside" % len(set_aside))
    ev.facts["contacts.key_conflicts"] = len(set_aside)
    pair_dup = rows.duplicated(subset=["campaign_id", "sub_id"], keep=False)
    ev.facts["contacts.campaign_sub_duplicates"] = int(pair_dup.sum())
    ok = (id_pattern_ok(rows["contact_id"], "contact_id") & id_pattern_ok(rows["campaign_id"], "campaign_id")
          & id_pattern_ok(rows["sub_id"], "sub_id"))
    ev.facts["contacts.id_pattern_bad"] = int((~ok).sum())
    ctx.record_step(TABLE, "check keys", "contact_id unique and matching its pattern; (campaign_id, sub_id) unique; "
                    "campaign_id and sub_id match their patterns", rules.CHECK_WE_RAN, "check", len(rows), len(rows),
                    cells_changed=int((~ok).sum()) + int(pair_dup.sum()), guarded_by="check keys unique")
    kept_raw = raw.loc[rows.index]
    for col in rows.columns:
        rule = "trim and map label" if col in LABEL_COLUMNS else ("date written as YYYY-MM-DD" if col in DATE_COLUMNS else "trim")
        ev.changes.add(TABLE, rows["contact_id"], col, kept_raw[col], rows[col], rule)
    ev.facts["contacts.date_formats_clean"] = {col: format_counts(formats[col][rows.index]) for col in DATE_COLUMNS}
    for col in DATE_COLUMNS:
        for name, n_before in ev.facts["contacts.date_formats_raw"][col].items():
            ev.date_formats.add(TABLE, col, name, n_before, ev.facts["contacts.date_formats_clean"][col][name])

    n = len(rows)
    out = rows.copy()
    converted, bad_total = {}, 0
    for col in rules.CONTACT_NUMBER_COLUMNS:
        values, converted[col], bad = to_int64(rows[col])
        out[col] = values
        bad_total += int(bad.sum())
    ctx.record_step(TABLE, "convert numbers", "0/1 columns and revenue to whole numbers (Int64); blank stays blank "
                    "(opened is blank by design where it cannot be measured); a value that is not a whole number "
                    "becomes blank and is counted here", rules.data_sheet("1 if opened (LINE, Email, App Push only); "
                                                                            "blank where it cannot be measured"),
                    "convert", n, n, cells_changed=sum(converted.values()), guarded_by="test_value_changes.py",
                    note="unparseable %d; opened blank %d" % (bad_total, int(out["opened"].isna().sum())))
    ev.facts["contacts.unparseable_numbers"] = bad_total
    ev.facts["contacts.opened_blank"] = int(out["opened"].isna().sum())

    camp = campaigns[["campaign_id", "channel_type", "objective", "offer_id", "month", "channel"]].rename(
        columns={"month": "campaign_month", "channel": "campaign_channel"})
    merged = ctx.merge(out, camp, on="campaign_id", how="left", validate="many_to_one", name="contacts to campaigns")
    unmatched = merged["channel_type"].isna()
    ev.facts["contacts.campaign_unmatched"] = int(unmatched.sum())
    ev.facts["contacts.channel_mismatch"] = int((~unmatched & (merged["channel"] != merged["campaign_channel"])).sum())
    out = merged.drop(columns=["campaign_channel"])
    for col in ("channel_type", "objective", "offer_id", "campaign_month"):
        out[col] = out[col].fillna("")

    cust = customers[["sub_id", "churn_date", "join_month_est", "plan_type"]].rename(
        columns={"churn_date": "customer_churn_date", "join_month_est": "customer_join_month", "plan_type": "customer_plan"})
    cust = cust.assign(in_customer_file=True)
    out = ctx.merge(out, cust, on="sub_id", how="left", validate="many_to_one", name="contacts to customers")
    out["in_customer_file"] = out["in_customer_file"].fillna(False).astype("boolean")
    ev.facts["contacts.not_in_customer_file"] = int((~out["in_customer_file"]).sum())
    ev.facts["contacts.not_in_customer_file_by_type"] = out.loc[~out["in_customer_file"], "channel_type"].value_counts().to_dict()
    ctx.record_step(TABLE, "flag customers outside the file", "a contact whose sub_id is not in the customer file is "
                    "kept and flagged (expected: the customer file holds only people who were customers in 2026)",
                    rules.data_sheet("A `sub_id` in the other files joins here when that person was a customer at some "
                                     "time from 1 January to 30 June 2026"), "flag", n, n,
                    cells_changed=ev.facts["contacts.not_in_customer_file"], guarded_by="check info counts",
                    note="; ".join("%s %d" % kv for kv in sorted(ev.facts["contacts.not_in_customer_file_by_type"].items())))

    contact_dt = pd.to_datetime(out["contact_date"].where(out["contact_date"] != "", None), format="%Y-%m-%d")
    conv_dt = pd.to_datetime(out["conversion_date"].where(out["conversion_date"] != "", None), format="%Y-%m-%d")
    out["conversion_lag_days"] = (conv_dt - contact_dt).dt.days.astype("Int64")
    data_through = pd.Timestamp(cfg["facts"]["data_through"]["value"])
    window_days = int(cfg["facts"]["tracking_window_days"]["value"])
    last_complete = data_through - pd.Timedelta(days=window_days)
    out["window_complete"] = (contact_dt <= last_complete).fillna(False).astype("boolean")
    ev.facts["contacts.window_incomplete"] = int((~out["window_complete"]).sum())
    held_back_campaigns = set(campaigns.loc[campaigns["holdout_expected"].fillna(False), "campaign_id"])
    late_held = (~out["window_complete"]) & out["campaign_id"].isin(held_back_campaigns)
    ev.facts["contacts.window_incomplete_held_back"] = int(late_held.sum())
    ev.facts["contacts.window_incomplete_held_back_campaigns"] = int(out.loc[late_held, "campaign_id"].nunique())
    ev.facts["contacts.campaigns_with_incomplete_window"] = sorted(out.loc[~out["window_complete"], "campaign_id"].unique())
    ctx.record_step(TABLE, "flag unfinished tracking windows", "a contact after %s (less than %d days before %s) had "
                    "not finished its tracking window; kept and flagged" % (last_complete.date(), window_days, data_through.date()),
                    rules.data_sheet("A campaign contact made less than 30 days before 30 June had not finished its "
                                     "tracking window on that date."), "flag", n, n,
                    cells_changed=ev.facts["contacts.window_incomplete"], guarded_by="check info counts",
                    note="in held-back campaigns %d" % ev.facts["contacts.window_incomplete_held_back"])

    out["contact_month_matches_campaign"] = (out["contact_date"].str[:7] == out["campaign_month"]).astype("boolean")
    month_off = ~out["contact_month_matches_campaign"]
    ev.facts["contacts.month_mismatch"] = int(month_off.sum())
    ev.facts["contacts.month_mismatch_by_type"] = out.loc[month_off, "channel_type"].value_counts().to_dict()

    churn = out["customer_churn_date"].fillna("")
    out["after_customer_churn"] = ((churn != "") & (out["contact_date"] > churn)).astype("boolean")
    after = out["after_customer_churn"]
    ev.facts["contacts.after_churn"] = int(after.sum())
    ev.facts["contacts.after_churn_owned"] = int((after & (out["channel_type"] == "owned")).sum())
    ev.facts["contacts.after_churn_by_group"] = out.loc[after & (out["channel_type"] == "owned"), "group"].value_counts().to_dict()
    ev.facts["contacts.after_churn_by_objective"] = out.loc[after & (out["channel_type"] == "owned"), "objective"].value_counts().to_dict()
    ctx.record_step(TABLE, "flag contacts after the customer left", "contact_date after the customer's churn_date; "
                    "expected on win-back campaigns, which target former customers", rules.data_sheet("`winback` (bring "
                                                                                                        "back a former customer)"),
                    "flag", n, n, cells_changed=ev.facts["contacts.after_churn"], guarded_by="check info counts",
                    note="; ".join("%s %d" % kv for kv in sorted(ev.facts["contacts.after_churn_by_objective"].items())))

    converted_rows = out["converted"] == 1
    key = out.loc[converted_rows, ["sub_id", "offer_id", "conversion_date", "campaign_id"]]
    campaigns_per_purchase = key.groupby(["sub_id", "offer_id", "conversion_date"])["campaign_id"].transform("nunique")
    dup = pd.Series(False, index=out.index)
    dup[key.index] = (campaigns_per_purchase > 1).to_numpy()
    out["duplicate_credit"] = dup.astype("boolean")
    ev.facts["contacts.duplicate_credit_rows"] = int(dup.sum())
    purchases = key[dup[key.index]].groupby(["sub_id", "offer_id", "conversion_date"]).size()
    ev.facts["contacts.duplicate_credit_purchases"] = int(len(purchases))
    ev.facts["contacts.duplicate_credit_campaigns"] = int(key.loc[dup[key.index], "campaign_id"].nunique())
    ctx.record_step(TABLE, "flag duplicate credit", "a converted row whose sub_id, offer and conversion_date also appear "
                    "on another campaign's converted row (one purchase credited to two campaigns)",
                    rules.TEAM_ASSUMPTION, "flag", n, n, cells_changed=ev.facts["contacts.duplicate_credit_rows"],
                    guarded_by="check info counts", note="purchases %d; campaigns %d" % (
                        ev.facts["contacts.duplicate_credit_purchases"], ev.facts["contacts.duplicate_credit_campaigns"]))

    exposure = exposure_elsewhere(out, ctx, window_days)
    exposed = exposure["any"]
    holdout = out["group"] == "holdout"
    treatment = out["group"] == "treatment"
    owned = out["channel_type"] == "owned"
    out["holdout_treated_elsewhere_30d"] = pd.Series(exposed, index=out.index).astype("boolean").where(holdout, pd.NA)
    out["treated_elsewhere_30d"] = pd.Series(exposed, index=out.index).astype("boolean").where(treatment & owned, pd.NA)
    in_held_back = out["campaign_id"].isin(held_back_campaigns)
    h_n = int(holdout.sum())
    h_hit = int((holdout & exposed).sum())
    t_n = int((treatment & owned & in_held_back).sum())
    t_hit = int((treatment & owned & in_held_back & exposed).sum())
    ev.facts["contacts.holdout_rows"] = h_n
    ev.facts["contacts.holdout_exposed"] = h_hit
    ev.facts["contacts.treated_in_held_back_rows"] = t_n
    ev.facts["contacts.treated_exposed"] = t_hit
    ev.facts["contacts.holdout_exposed_rate"] = h_hit / h_n if h_n else None
    ev.facts["contacts.treated_exposed_rate"] = t_hit / t_n if t_n else None
    ev.facts["contacts.holdout_exposed_same_objective"] = int((holdout & exposure["same_objective"]).sum())
    ev.facts["contacts.holdout_exposed_same_offer"] = int((holdout & exposure["same_offer"]).sum())
    ctx.record_step(TABLE, "check cross-campaign exposure", "held-back rows whose customer was treated by another owned "
                    "campaign 0 to %d days after the hold-back date, against the same rate for treated rows in the same "
                    "campaigns; balanced exposure does not bias the comparison" % window_days, rules.CHECK_WE_RAN,
                    "check", n, n, cells_changed=h_hit, guarded_by="check holdout exposure balance",
                    note="held back %d of %d; treated %d of %d; same objective %d; same offer %d" % (
                        h_hit, h_n, t_hit, t_n, ev.facts["contacts.holdout_exposed_same_objective"],
                        ev.facts["contacts.holdout_exposed_same_offer"]))

    ev.facts["contacts.groups"] = out["group"].value_counts().to_dict()
    ev.facts["contacts.channel_types"] = out["channel_type"].value_counts().to_dict()
    ev.facts["contacts.treatment_owned"] = int((treatment & owned).sum())
    ev.facts["contacts.holdout_converted"] = int((holdout & converted_rows).sum())
    ev.facts["contacts.converted_not_redeemed"] = int((converted_rows & (out["offer_redeemed"] == 0)).sum())
    ev.facts["contacts.redeemed_not_converted"] = int(((out["offer_redeemed"] == 1) & (out["converted"] == 0)).sum())
    paid = out["channel_type"] == "paid"
    ev.facts["contacts.paid_rows"] = int(paid.sum())
    ev.facts["contacts.paid_in_customer_file"] = int((paid & out["in_customer_file"]).sum())
    ev.facts["contacts.paid_by_plan"] = out.loc[paid & out["in_customer_file"], "customer_plan"].value_counts().to_dict()
    ev.facts["contacts.click_id"] = int((out["attribution"] == "click_id").sum())
    ev.facts["contacts.store_code"] = int((out["attribution"] == "store_code").sum())
    ev.facts["contacts.last_touch_owned_treatment"] = int((treatment & owned & (out["attribution"] == "last_touch_30d")).sum())
    # paid "new lines" whose customer joined two or more months before the conversion month (weak evidence)
    conv_month = out["conversion_date"].str[:7]
    join_month = out["customer_join_month"].fillna("")
    early = paid & converted_rows & (join_month != "") & (conv_month != "")
    months_before = pd.Series(pd.NA, index=out.index, dtype="Int64")
    if early.any():
        diff = (pd.PeriodIndex(conv_month[early], freq="M") - pd.PeriodIndex(join_month[early], freq="M"))
        months_before[early] = pd.Series([d.n for d in diff], index=out.index[early]).astype("Int64")
    ev.facts["contacts.paid_joined_two_months_before"] = int((months_before >= 2).fillna(False).sum())
    # win-back contacts sent to people who were still customers on the contact date
    winback = owned & (out["objective"] == "winback")
    still_customer = winback & out["in_customer_file"] & (join_month != "") & (join_month <= out["contact_date"].str[:7]) & ~after
    ev.facts["contacts.winback_to_current_customers"] = int(still_customer.sum())
    ev.facts["contacts.contact_date_min"] = out["contact_date"].min()
    ev.facts["contacts.contact_date_max"] = out["contact_date"].max()
    ev.facts["contacts.revenue_range_by_offer"] = {
        offer: [int(v.min()), int(v.max())] for offer, v in
        out.loc[converted_rows & out["revenue_twd"].notna()].groupby("offer_id")["revenue_twd"] if len(v)}

    out = out.drop(columns=["customer_churn_date", "customer_join_month", "customer_plan"])
    columns = list(raw.columns) + ADDED_COLUMNS
    return out[columns].sort_values("contact_id", kind="mergesort").reset_index(drop=True)
