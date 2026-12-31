"""Cross-field and cross-file checks. Each check is a function returning (rows checked, offending rows).

run_checks(tables, cfg, facts) -> DataFrame with columns check, table, rule, source, rows_checked, rows_flagged,
status, example_keys. Status: pass (a rule that holds and must keep holding), info (a known fact of the raw
data we keep and report), fail (a rule that should hold and does not: reported and counted, never a crash).
`tables` holds customers, notes, campaigns, copy, contacts (the clean tables); `facts` is ctx.evidence.facts.
"""
import pandas as pd

from formosa.cleaning import rules
from formosa.cleaning.text import id_pattern_ok

CHECK_COLUMNS = ["check", "table", "rule", "source", "rows_checked", "rows_flagged", "status", "example_keys"]
PASS, INFO, FAIL = "pass", "info", "fail"
EXAMPLES = 3


def _keys(df: pd.DataFrame, key) -> pd.DataFrame:
    """A one-column frame of keys (joined with '|' for compound keys)."""
    if isinstance(key, str):
        return pd.DataFrame({"key": df[key].astype(str).to_numpy()})
    return pd.DataFrame({"key": df[list(key)].astype(str).agg("|".join, axis=1).to_numpy()})


def _count_frame(n: int, label: str) -> pd.DataFrame:
    return pd.DataFrame({"key": [label] * int(n)}) if n else pd.DataFrame({"key": []})


# ---------------------------------------------------------------- pass checks

def keys_customers(t, cfg, facts):
    df = t["customers"]
    bad = df["sub_id"].duplicated(keep=False) | (df["sub_id"] == "") | ~id_pattern_ok(df["sub_id"], "sub_id")
    return len(df), _keys(df[bad], "sub_id")


def keys_notes(t, cfg, facts):
    df = t["notes"]
    bad = df["ticket_id"].duplicated(keep=False) | (df["ticket_id"] == "")
    return len(df), _keys(df[bad], "ticket_id")


def keys_campaigns(t, cfg, facts):
    df = t["campaigns"]
    bad = df["campaign_id"].duplicated(keep=False) | (df["campaign_id"] == "") | ~id_pattern_ok(df["campaign_id"], "campaign_id")
    return len(df), _keys(df[bad], "campaign_id")


def keys_copy(t, cfg, facts):
    df = t["copy"]
    bad = df["campaign_id"].duplicated(keep=False) | (df["campaign_id"] == "") | ~id_pattern_ok(df["campaign_id"], "campaign_id")
    return len(df), _keys(df[bad], "campaign_id")


def keys_contacts(t, cfg, facts):
    df = t["contacts"]
    bad = (df["contact_id"].duplicated(keep=False) | (df["contact_id"] == "")
           | ~id_pattern_ok(df["contact_id"], "contact_id") | df.duplicated(subset=["campaign_id", "sub_id"], keep=False)
           | ~id_pattern_ok(df["campaign_id"], "campaign_id") | ~id_pattern_ok(df["sub_id"], "sub_id"))
    return len(df), _keys(df[bad], "contact_id")


def unparsed_dates(t, cfg, facts):
    cust = t["customers"]
    notes = t["notes"]
    bad_c = cust[cust["contract_end_format"] == "unparsed"]
    bad_n = notes[(notes["date_format"] == "unparsed") & (notes["source"] == "case_pack")]
    contacts_unparsed = sum(v.get("unparsed", 0) for v in facts.get("contacts.date_formats_clean", {}).values())
    off = pd.concat([_keys(bad_c, "sub_id"), _keys(bad_n, "ticket_id"), _count_frame(contacts_unparsed, "contacts")],
                    ignore_index=True)
    return len(cust) + int((notes["source"] == "case_pack").sum()) + len(t["contacts"]), off


def churn_fields_agree(t, cfg, facts):
    df = t["customers"]
    bad = (df["churn_flag"] == 1) != (df["churn_date"] != "")
    return len(df), _keys(df[bad.fillna(True)], "sub_id")


def churn_dates_in_window(t, cfg, facts):
    df = t["customers"]
    start = pd.Timestamp(cfg["facts"]["churn_window_start"]["value"]).strftime("%Y-%m-%d")
    end = pd.Timestamp(cfg["facts"]["data_through"]["value"]).strftime("%Y-%m-%d")
    dated = df[df["churn_date"] != ""]
    bad = (dated["churn_date"] < start) | (dated["churn_date"] > end)
    return len(dated), _keys(dated[bad], "sub_id")


def _case_pack(notes):
    return notes[notes["source"] == "case_pack"]


def ticket_dates_in_window(t, cfg, facts):
    df = _case_pack(t["notes"])
    dated = df[df["date"] != ""]
    return len(dated), _keys(dated[~dated["date_in_window"].fillna(False).astype(bool)], "ticket_id")


def no_ticket_after_churn(t, cfg, facts):
    df = _case_pack(t["notes"])
    return len(df), _keys(df[df["after_churn"].fillna(False).astype(bool)], "ticket_id")


def ticket_customers_exist(t, cfg, facts):
    df = _case_pack(t["notes"])
    return len(df), _keys(df[~df["in_customer_file"].fillna(False).astype(bool)], "ticket_id")


def contact_campaigns_exist(t, cfg, facts):
    df = t["contacts"]
    return len(df), _keys(df[df["channel_type"] == ""], "contact_id")


def contact_channel_matches_campaign(t, cfg, facts):
    df = t["contacts"]
    channel = df["campaign_id"].map(t["campaigns"].set_index("campaign_id")["channel"])
    return len(df), _keys(df[(df["channel"] != channel).fillna(True)], "contact_id")


def contact_dates_in_window(t, cfg, facts):
    df = t["contacts"]
    start = pd.Timestamp(cfg["facts"]["contacts_from"]["value"]).strftime("%Y-%m-%d")
    end = pd.Timestamp(cfg["facts"]["data_through"]["value"]).strftime("%Y-%m-%d")
    bad = (df["contact_date"] == "") | (df["contact_date"] < start) | (df["contact_date"] > end)
    return len(df), _keys(df[bad], "contact_id")


def conversion_dates_in_window(t, cfg, facts):
    df = t["contacts"]
    end = pd.Timestamp(cfg["facts"]["data_through"]["value"]).strftime("%Y-%m-%d")
    conv = df[df["conversion_date"] != ""]
    bad = (conv["conversion_lag_days"] < 0).fillna(True) | (conv["conversion_date"] > end)
    return len(conv), _keys(conv[bad], "contact_id")


def conversion_fields_agree(t, cfg, facts):
    df = t["contacts"]
    converted = df["converted"] == 1
    has_date = df["conversion_date"] != ""
    has_revenue = (df["revenue_twd"] > 0).fillna(False)
    bad = (converted != has_date) | (converted != has_revenue)
    return len(df), _keys(df[bad.fillna(True)], "contact_id")


def no_conversion_on_undelivered(t, cfg, facts):
    df = t["contacts"]
    treated = df[(df["group"] == "treatment") & (df["channel_type"] == "owned")]
    bad = (treated["delivered"] == 0).fillna(False) & (treated["converted"] == 1).fillna(False)
    return len(treated), _keys(treated[bad], "contact_id")


def holdout_rows_untouched(t, cfg, facts):
    df = t["contacts"]
    h = df[df["group"] == "holdout"]
    bad = (h["delivered"].notna() | h["opened"].notna() | h["clicked"].notna() | (h["offer_redeemed"] == 1).fillna(False)
           | (h["attribution"] != "holdout_same_window"))
    return len(h), _keys(h[bad], "contact_id")


def owned_treatment_last_touch(t, cfg, facts):
    df = t["contacts"]
    rows = df[(df["group"] == "treatment") & (df["channel_type"] == "owned")]
    return len(rows), _keys(rows[rows["attribution"] != "last_touch_30d"], "contact_id")


def paid_rows_click_or_store(t, cfg, facts):
    df = t["contacts"]
    rows = df[df["channel_type"] == "paid"]
    bad = (rows["group"] != "treatment") | ~rows["attribution"].isin(["click_id", "store_code"])
    return len(rows), _keys(rows[bad], "contact_id")


def holdout_share_per_campaign(t, cfg, facts):
    contacts, camps = t["contacts"], t["campaigns"]
    owned = contacts[contacts["channel_type"] == "owned"]
    share = owned.groupby("campaign_id")["group"].apply(lambda g: float((g == "holdout").mean()))
    expected = camps.set_index("campaign_id")["holdout_expected"].reindex(share.index).fillna(False).astype(bool)
    target = float(cfg["facts"]["holdout_share"]["value"])
    tol = float(cfg["assumptions"]["holdout_share_tolerance"])
    bad = (expected & ((share - target).abs() > tol)) | (~expected & (share > 0))
    return len(share), pd.DataFrame({"key": share.index[bad.to_numpy()]})


def holdout_pct_matches_start(t, cfg, facts):
    camps = t["campaigns"]
    owned = camps[camps["channel_type"] == "owned"]
    exp = owned["holdout_expected"].fillna(False).astype(bool)
    pct = owned["holdout_pct"].fillna(-1)
    bad = (exp & (pct <= 0)) | (~exp & (pct != 0))
    return len(owned), _keys(owned[bad], "campaign_id")


def sample_ratio_per_campaign(t, cfg, facts):
    contacts, camps = t["contacts"], t["campaigns"]
    treated = contacts[(contacts["channel_type"] == "owned") & (contacts["group"] == "treatment")]
    n = treated.groupby("campaign_id").size()
    sent = camps.set_index("campaign_id")["sent"].reindex(n.index).astype(float)
    ratio = sent / n
    low, high = (float(v) for v in cfg["assumptions"]["sample_ratio_range"])
    bad = ratio.isna() | (ratio < low) | (ratio > high)
    return len(n), pd.DataFrame({"key": n.index[bad.to_numpy()]})


def spend_identity(t, cfg, facts):
    df = t["campaigns"]
    return len(df), _keys(df[~df["spend_identity_ok"].fillna(False).astype(bool)], "campaign_id")


def blank_pattern(t, cfg, facts):
    df = t["campaigns"]
    return len(df), _keys(df[~df["blank_pattern_ok"].fillna(False).astype(bool)], "campaign_id")


def month_format(t, cfg, facts):
    df = t["campaigns"]
    return len(df), _keys(df[~df["month"].str.fullmatch(r"\d{4}-\d{2}").fillna(False)], "campaign_id")


def offers_mapped(t, cfg, facts):
    df = t["campaigns"]
    return len(df), _keys(df[df["offer_id"] == ""], "campaign_id")


def send_cost_rule(t, cfg, facts):
    df = t["campaigns"]
    owned = df[df["channel_type"] == "owned"]
    return len(owned), _keys(owned[~owned["send_cost_ok"].fillna(False).astype(bool)], "campaign_id")


def revenue_ceilings(t, cfg, facts):
    df = t["contacts"]
    bills = cfg["facts"]["avg_bill_twd"]["value"]
    months = int(cfg["facts"]["credit_months"]["value"])
    ceilings = {"data_add_on": 149 * (months - 2), "plan_upgrade": (bills["postpaid_premium"] - bills["postpaid_basic"]) * months}
    rows = df[(df["converted"] == 1) & df["offer_id"].isin(list(ceilings))]
    limit = rows["offer_id"].map(ceilings)
    bad = (rows["revenue_twd"].astype(float) > limit.astype(float)).fillna(True)
    return len(rows), _keys(rows[bad], "contact_id")


def exposure_balance(t, cfg, facts):
    h, tr = facts.get("contacts.holdout_exposed_rate"), facts.get("contacts.treated_exposed_rate")
    tol = float(cfg["assumptions"]["exposure_balance_tolerance_points"]) / 100.0
    if h is None or tr is None:
        return 0, pd.DataFrame({"key": []})
    bad = abs(h - tr) > tol
    return facts["contacts.holdout_rows"] + facts["contacts.treated_in_held_back_rows"], _count_frame(1 if bad else 0, "rates differ")


def copy_and_sample_messages(t, cfg, facts):
    copy, camps = t["copy"], t["campaigns"]
    missing = camps[~camps["campaign_id"].isin(copy["campaign_id"])]
    bad_copy = copy[~copy["sample_message_ok"].fillna(False).astype(bool) | ~copy["campaign_id"].isin(camps["campaign_id"])]
    return len(camps), pd.concat([_keys(missing, "campaign_id"), _keys(bad_copy, "campaign_id")], ignore_index=True)


def notes_safety_scans(t, cfg, facts):
    df = _case_pack(t["notes"])
    return len(df), _keys(df[df["scan_flags"] != ""], "ticket_id")


def mean_bill_matches_fact_sheet(t, cfg, facts):
    df = t["customers"]
    active = df[df["active_on_2026_07_01"].fillna(False).astype(bool)]
    means = active.groupby("plan_type")["monthly_arpu_twd"].mean()
    bad = []
    for plan, expected in cfg["facts"]["avg_bill_twd"]["value"].items():
        actual = means.get(plan)
        if actual is None or pd.isna(actual) or int(round(float(actual))) != int(expected):
            bad.append(plan)
    return len(means), pd.DataFrame({"key": bad})


# ---------------------------------------------------------------- info checks (counts we keep and report)

def _flag_rows(table, column, key):
    def check(t, cfg, facts):
        df = t[table]
        return len(df), _keys(df[df[column].fillna(False).astype(bool)], key)
    return check


def info_contract_end_30_month(t, cfg, facts):
    df = t["customers"]
    return int(df["flag_contract_end_after_leaving"].sum()), _keys(df[df["flag_contract_end_30_month_possible"].fillna(False).astype(bool)], "sub_id")


def info_not_in_customer_file(t, cfg, facts):
    df = t["contacts"]
    return len(df), _keys(df[~df["in_customer_file"].fillna(False).astype(bool)], "contact_id")


def info_paid_month_mismatch(t, cfg, facts):
    df = t["contacts"]
    return len(df), _keys(df[~df["contact_month_matches_campaign"].fillna(False).astype(bool)], "contact_id")


def info_window_incomplete(t, cfg, facts):
    df = t["contacts"]
    return len(df), _keys(df[~df["window_complete"].fillna(False).astype(bool)], "contact_id")


def info_offer_misuse(t, cfg, facts):
    df = t["campaigns"]
    return len(df), _keys(df[~df["offer_allowed"].fillna(True).astype(bool)], "campaign_id")


def info_segment(quality):
    def check(t, cfg, facts):
        df = t["campaigns"]
        return len(df), _keys(df[df["target_segment_quality"] == quality], "campaign_id")
    return check


def info_winback_to_current(t, cfg, facts):
    df = t["contacts"]
    cust = t["customers"].set_index("sub_id")
    rows = df[(df["channel_type"] == "owned") & (df["objective"] == "winback")]
    join_month = rows["sub_id"].map(cust["join_month_est"]).fillna("")
    still = (rows["in_customer_file"].fillna(False).astype(bool) & (join_month != "")
             & (join_month <= rows["contact_date"].str[:7]) & ~rows["after_customer_churn"].fillna(False).astype(bool))
    return len(rows), _keys(rows[still], "contact_id")


def info_paid_joined_earlier(t, cfg, facts):
    df = t["contacts"]
    cust = t["customers"].set_index("sub_id")
    rows = df[(df["channel_type"] == "paid") & (df["converted"] == 1).fillna(False)]
    join_month = rows["sub_id"].map(cust["join_month_est"]).fillna("")
    has = (join_month != "") & (rows["conversion_date"] != "")
    months = pd.Series(0, index=rows.index)
    if has.any():
        diff = pd.PeriodIndex(rows.loc[has, "conversion_date"].str[:7], freq="M") - pd.PeriodIndex(join_month[has], freq="M")
        months[has] = [d.n for d in diff]
    return len(rows), _keys(rows[has & (months >= 2)], "contact_id")


def info_holdout_converted(t, cfg, facts):
    df = t["contacts"]
    h = df[df["group"] == "holdout"]
    return len(h), _keys(h[(h["converted"] == 1).fillna(False)], "contact_id")


def info_converted_not_redeemed(t, cfg, facts):
    df = t["contacts"]
    c = df[(df["converted"] == 1).fillna(False)]
    return len(c), _keys(c[(c["offer_redeemed"] == 0).fillna(False)], "contact_id")


def info_without_full_footer(t, cfg, facts):
    df = t["copy"]
    return len(df), _keys(df[~df["has_full_footer"].fillna(False).astype(bool)], "campaign_id")


def info_undated_notes(t, cfg, facts):
    df = t["notes"]
    return len(df), _keys(df[~df["date_known"].fillna(False).astype(bool)], "ticket_id")


def info_new_notes_flagged(t, cfg, facts):
    df = t["notes"]
    new = df[df["source"] == "new_notes"]
    bad = ((new["scan_flags"] != "") | ~new["in_customer_file"].fillna(False).astype(bool)
           | ~new["date_known"].fillna(False).astype(bool) | ~new["id_pattern_ok"].fillna(False).astype(bool)
           | new["category_unexpected"].fillna(False).astype(bool) | new["note_blank"].fillna(False).astype(bool)
           | ~new["date_in_window"].fillna(True).astype(bool))
    return len(new), _keys(new[bad], "ticket_id")


DS, FS, CD, TA, CW = rules.data_sheet, rules.fact_sheet, rules.case_document, rules.TEAM_ASSUMPTION, rules.CHECK_WE_RAN

CHECKS = [
    # (check, table, rule, source, kind, function)
    ("keys unique and matching pattern", "customers", "sub_id unique, never blank, SUB plus six digits", CW, PASS, keys_customers),
    ("keys unique and matching pattern", "notes", "ticket_id unique and never blank", CW, PASS, keys_notes),
    ("keys unique and matching pattern", "campaigns", "campaign_id unique, never blank, CMP plus four digits", CW, PASS, keys_campaigns),
    ("keys unique and matching pattern", "copy", "campaign_id unique, never blank, CMP plus four digits", CW, PASS, keys_copy),
    ("keys unique and matching pattern", "contacts", "contact_id unique (CT plus seven digits); (campaign_id, sub_id) unique; ids match their patterns", CW, PASS, keys_contacts),
    ("zero unparsed dates", "all", "every date matched one of the three explicit patterns or was blank", DS("Dates written with slashes are day/month/year."), PASS, unparsed_dates),
    ("churn fields agree", "customers", "churn_flag is 1 exactly when churn_date is present", DS("1 if the customer left between 1 January and 30 June 2026, 0 if still a customer on 1 July 2026"), PASS, churn_fields_agree),
    ("churn dates inside the window", "customers", "churn_date between 1 Jan and 30 Jun 2026", DS("1 if the customer left between 1 January and 30 June 2026"), PASS, churn_dates_in_window),
    ("ticket dates inside the window", "notes", "dated case-pack notes fall between 1 Oct 2025 and 30 Jun 2026", DS("Service contacts from October 2025 to 30 June 2026"), PASS, ticket_dates_in_window),
    ("no ticket after churn", "notes", "no case-pack note is dated after its customer's churn_date", CW, PASS, no_ticket_after_churn),
    ("ticket customers exist", "notes", "every case-pack note's sub_id is in the customer file", DS("Customer id (joins to `subscribers.csv`)"), PASS, ticket_customers_exist),
    ("contact campaigns exist", "contacts", "every contact's campaign_id is in campaigns", DS("Campaign id (joins to `campaigns.csv`)"), PASS, contact_campaigns_exist),
    ("contact channel matches campaign", "contacts", "the contact's channel equals its campaign's channel", CW, PASS, contact_channel_matches_campaign),
    ("contact dates inside the window", "contacts", "contact_date between 1 Jul 2024 and 30 Jun 2026", DS("Campaign contacts from July 2024 to 30 June 2026"), PASS, contact_dates_in_window),
    ("conversion dates inside the window", "contacts", "conversion_date between contact_date and 30 Jun 2026", DS("Every outcome (churn, conversions, revenue, offer use) is what Formosa had recorded by 30 June 2026"), PASS, conversion_dates_in_window),
    ("conversion fields agree", "contacts", "converted = 1 exactly when conversion_date is present and revenue_twd > 0", DS("Date of the conversion; blank if none"), PASS, conversion_fields_agree),
    ("no conversion on an undelivered message", "contacts", "no owned treatment row has delivered 0 and converted 1", CW, PASS, no_conversion_on_undelivered),
    ("holdout rows untouched", "contacts", "held-back rows: delivered, opened, clicked blank; never redeemed; attribution holdout_same_window", DS("blank for holdout and paid rows"), PASS, holdout_rows_untouched),
    ("owned treatment rows last touch", "contacts", "owned treatment rows carry attribution last_touch_30d", DS("`last_touch_30d` (campaign tool, purchase within 30 days of the contact)"), PASS, owned_treatment_last_touch),
    ("paid rows treatment with click or store", "contacts", "paid rows are treatment with attribution click_id or store_code", DS("Paid campaigns have no control group"), PASS, paid_rows_click_or_store),
    ("holdout share per campaign", "contacts", "held-back share within 0.5 points of one in five on campaigns from Jul 2025; no held-back rows before", DS("set aside one in five of them at random"), PASS, holdout_share_per_campaign),
    ("holdout_pct matches the start", "campaigns", "holdout_pct above 0 on owned campaigns from Jul 2025 and 0 before", DS("Formosa started holding some customers back in July 2025"), PASS, holdout_pct_matches_start),
    ("sent over treated sample per campaign", "contacts", "sent / treated sample contacts between 125 and 140 on every owned campaign (about 1 in 130)", FS("random sample of about 1 in 130"), PASS, sample_ratio_per_campaign),
    ("spend identity", "campaigns", "spend_twd equals media + messaging + offer + creative", DS("Total cost of the campaign, NT$ = `media_twd` + `messaging_twd` + `offer_twd` + `creative_twd`"), PASS, spend_identity),
    ("blank pattern", "campaigns", "blank-by-design cells follow channel_type; channel matches channel_type", DS("A column that does not apply to a row is blank"), PASS, blank_pattern),
    ("month format", "campaigns", "month is YYYY-MM", DS("Month the campaign ran"), PASS, month_format),
    ("offers mapped", "campaigns", "every offer name maps to an approved offer", FS("Every campaign in `campaigns.csv` names the offer it carried."), PASS, offers_mapped),
    ("send cost rule", "campaigns", "messaging_twd = round(price x sent) per channel; calls = per dial plus per conversation within NT$1", CD("they are the same for every campaign on a channel"), PASS, send_cost_rule),
    ("revenue inside the fixed ceilings", "contacts", "Data add-on revenue at most NT$149 x 4; Plan upgrade at most (premium bill - basic bill) x 6", FS("the credit per taker is at most what the offer tables show"), PASS, revenue_ceilings),
    ("holdout exposure balance", "contacts", "held-back and treated cross-campaign exposure rates within 1 point of each other", CW, PASS, exposure_balance),
    ("copy and sample messages", "campaigns", "every campaign has one copy row and one sample message file whose suffix matches its channel", DS("The file name ends in the channel"), PASS, copy_and_sample_messages),
    ("notes safety scans", "notes", "no case-pack note holds a phone-like number, an email, a URL or instruction-like text", TA, PASS, notes_safety_scans),
    ("mean active bill by plan", "customers", "mean monthly_arpu_twd of active customers, rounded to whole NT$, equals the fact sheet for every plan", FS("Average monthly bill of active customers, from the customer file"), PASS, mean_bill_matches_fact_sheet),
    ("prepaid customers with a contract_end", "customers", "flag_prepaid_contract_end True: kept, never read as a contract", FS("Prepaid customers have no contract and no approved retention offer."), INFO, _flag_rows("customers", "flag_prepaid_contract_end", "sub_id")),
    ("contract_end after leaving", "customers", "contract_end more than 730 days after churn_date (all leavers)", TA, INFO, _flag_rows("customers", "flag_contract_end_after_leaving", "sub_id")),
    ("contract_end after leaving, 30-month possible", "customers", "of those, premium customers within 913 days: may be real 30-month contracts", FS("NT$3,000 toward a new phone on a new 30-month premium contract"), INFO, info_contract_end_30_month),
    ("customers with an incomplete profile", "customers", "data_gb, region or device_tier was blank", DS("expect duplicates, mixed formats, missing values and coded values"), INFO, _flag_rows("customers", "profile_incomplete", "sub_id")),
    ("contacts outside the customer file", "contacts", "sub_id not in the customer file (expected by the join rule); kept", DS("A `sub_id` in the other files joins here when that person was a customer at some time from 1 January to 30 June 2026"), INFO, info_not_in_customer_file),
    ("paid contacts dated outside the campaign month", "contacts", "contact month differs from the campaign month (the new line's date)", CW, INFO, info_paid_month_mismatch),
    ("contacts with an unfinished tracking window", "contacts", "contact_date after 31 May 2026", DS("A campaign contact made less than 30 days before 30 June had not finished its tracking window on that date."), INFO, info_window_incomplete),
    ("win-back contacts after the customer left", "contacts", "contact_date after churn_date (former customers, as win-back intends)", DS("`winback` (bring back a former customer)"), INFO, _flag_rows("contacts", "after_customer_churn", "contact_id")),
    ("duplicate credit", "contacts", "one purchase credited to two campaigns", TA, INFO, _flag_rows("contacts", "duplicate_credit", "contact_id")),
    ("retention offer on win-back", "campaigns", "offer_allowed False: a current-customer offer on a win-back campaign", FS("Retention, postpaid only"), INFO, info_offer_misuse),
    ("audience labels missing", "campaigns", "target_segment blank, TBD or not yet defined", DS("Audience as the marketer described it"), INFO, info_segment("missing")),
    ("audience labels vague", "campaigns", "target_segment everyone, all subscribers, broad target or general customer base", DS("Audience as the marketer described it"), INFO, info_segment("vague")),
    ("win-back contacts to current customers", "contacts", "owned win-back rows whose customer had joined (join_month_est) and had not left by the contact date", TA, INFO, info_winback_to_current),
    ("paid new lines whose customer joined earlier", "contacts", "join_month_est two or more months before the conversion month (weak evidence: the join month is an estimate)", TA, INFO, info_paid_joined_earlier),
    ("converted rows that did not redeem", "contacts", "converted 1 with offer_redeemed 0", DS("1 if the customer used the campaign's offer"), INFO, info_converted_not_redeemed),
    ("held-back customers who converted", "contacts", "holdout rows with converted 1 (bought without a message)", DS("Some customers buy even without a campaign."), INFO, info_holdout_converted),
    ("copy bodies without the full footer", "copy", "has_full_footer False (a data fact; the compliance audit is a later part)", rules.brand_guide("in full, verbatim, as the closing paragraph of the body"), INFO, info_without_full_footer),
    ("undated notes", "notes", "date blank or unparsed: cannot be placed before or after any cutoff", CW, INFO, info_undated_notes),
    ("new notes flagged for review", "notes", "new-notes rows with a flag: scan hit, unknown customer, unknown date, odd id, unexpected category, blank note or date outside the window", CD("Notes it has not read may wait in a review queue"), INFO, info_new_notes_flagged),
]


def run_checks(tables: dict, cfg: dict, facts: dict) -> pd.DataFrame:
    rows = []
    for name, table, rule, source, kind, func in CHECKS:
        checked, offending = func(tables, cfg, facts)
        flagged = int(len(offending))
        if kind == PASS:
            status = PASS if flagged == 0 else FAIL
        else:
            status = INFO
        examples = ";".join(str(k) for k in offending["key"].head(EXAMPLES)) if flagged else ""
        rows.append({"check": name, "table": table, "rule": rule, "source": source, "rows_checked": int(checked),
                     "rows_flagged": flagged, "status": status, "example_keys": examples})
    return pd.DataFrame(rows, columns=CHECK_COLUMNS)
