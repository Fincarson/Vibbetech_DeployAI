"""build_dictionary(tables) -> 02_data_dictionary.csv: one row per column of every clean table.

Columns: table, column, type, unit, meaning, example, pct_blank, distinct_values, latest_value_or_outcome,
derived_by (blank for source columns, else the rule).
"""
import pandas as pd

from formosa.cleaning import rules

DICTIONARY_COLUMNS = ["table", "column", "type", "unit", "meaning", "example", "pct_blank", "distinct_values",
                      "latest_value_or_outcome", "derived_by"]
NOTE_HASH_DEFINITION = ("SHA-256 hex digest of the UTF-8 bytes of free_text_note exactly as written in this table "
                        "(outer spaces trimmed, inner text untouched), blank notes included. Saved AI outputs are "
                        "matched to notes by (ticket_id, note_sha256).")

# (unit, meaning, derived_by) per column; derived_by blank means a source column from the raw file.
MEANINGS = {
    "customers": {
        "sub_id": ("", "Customer id", ""),
        "plan_type": ("", "Rate plan type (latest): prepaid, postpaid_basic, postpaid_premium, family, business", "trimmed"),
        "is_postpaid": ("flag", "postpaid_basic or postpaid_premium", "plan_type"),
        "is_prepaid": ("flag", "plan_type prepaid", "plan_type"),
        "is_family_or_business": ("flag", "family or business plan: flagged, not marketed to in the pilot", "plan_type"),
        "monthly_arpu_twd": ("NT$ per month", "Average monthly bill (latest)", "text to integer"),
        "flag_lowest_bill": ("flag", "bill equals the lowest bill in the file (kept, not an error)", "monthly_arpu_twd"),
        "tenure_months": ("months", "Months from joining to the customer's last day", "text to integer"),
        "last_day": ("date", "churn_date for leavers, 2026-07-01 for active customers", "churn_flag, churn_date"),
        "join_month_est": ("YYYY-MM", "Estimated join month: the month of last_day minus tenure_months (month precision)", "last_day, tenure_months"),
        "data_gb_allowance": ("GB per month", "Monthly data allowance; blank when unlimited or unknown", "data_gb, blank when 999 or blank"),
        "unlimited_data": ("flag", "True when data_gb was 999; blank when data_gb was blank", "data_gb == 999"),
        "region": ("", "Home region; Unknown when blank", "trimmed; blank becomes Unknown"),
        "device_tier": ("", "Price tier of the phone: low, mid, high, flagship; Unknown when blank", "trimmed; blank becomes Unknown"),
        "profile_incomplete": ("flag", "data_gb, region or device_tier was blank", "blank cells"),
        "contract_end": ("date", "Date the current contract ends (latest); blank means no fixed-term contract", "parsed from three formats"),
        "contract_end_format": ("", "Format the raw value was written in: iso, day_month_year, chinese, blank, unparsed", "parse_dates"),
        "contract_status": ("", "As of 2026-07-01: in_contract, ends_within_4_months, out_of_contract (blank or past), no_contract_prepaid, left", "contract_end, plan_type, churn_flag"),
        "churn_flag": ("0/1", "1 if the customer left between 1 Jan and 30 Jun 2026, 0 if still a customer on 1 Jul 2026", "text to integer"),
        "churn_date": ("date", "Date the customer left; blank if still a customer", "parsed from ISO"),
        "active_on_2026_07_01": ("flag", "churn_flag 0", "churn_flag"),
        "flag_prepaid_contract_end": ("flag", "prepaid customer with a contract_end (kept, never read as a contract)", "plan_type, contract_end"),
        "flag_contract_end_after_leaving": ("flag", "contract_end more than 730 days after churn_date", "contract_end, churn_date"),
        "flag_contract_end_30_month_possible": ("flag", "of those, postpaid_premium within 913 days (a possible 30-month contract)", "plan_type, gap"),
    },
    "notes": {
        "ticket_id": ("", "Ticket id", ""),
        "sub_id": ("", "Customer id (joins to customers)", ""),
        "date": ("date", "Date of the contact; blank when blank or unparsed in the raw file", "parsed from three formats"),
        "date_format": ("", "Format the raw value was written in", "parse_dates"),
        "date_known": ("flag", "False when the date is blank or unparsed: the note cannot be placed before or after any cutoff", "date"),
        "category": ("", "Tag the agent chose: billing, cancel_inquiry, coverage, device, plan_change, roaming, other", "trimmed"),
        "category_missing": ("flag", "category blank", "category"),
        "category_unexpected": ("flag", "category outside the data sheet list (kept as given)", "category"),
        "free_text_note": ("", "The agent's note, outer spaces trimmed, inner text untouched", "trimmed"),
        "note_sha256": ("", NOTE_HASH_DEFINITION, "sha256_text(free_text_note)"),
        "note_blank": ("flag", "free_text_note blank", "free_text_note"),
        "source": ("", "case_pack (the delivered file) or new_notes (a file given with --new-notes)", "which file"),
        "in_customer_file": ("flag", "sub_id is in the customer file", "join to customers"),
        "after_churn": ("flag", "dated after the customer's churn_date", "date, churn_date"),
        "date_in_window": ("flag", "date between 2025-10-01 and 2026-06-30; blank when the date is unknown", "date"),
        "id_pattern_ok": ("flag", "ticket_id is TCK plus six digits and sub_id SUB plus six digits", "patterns"),
        "scan_flags": ("", "Semicolon list of safety scans that hit: phone_like, email_like, url_like, instruction_like; blank when none", "regular expressions"),
    },
    "campaigns": {
        "campaign_id": ("", "Campaign id", ""),
        "month": ("YYYY-MM", "Month the campaign ran", ""),
        "objective": ("", "acquire, upsell, roaming, winback", "trimmed"),
        "target_segment": ("", "Audience as the marketer described it", "trimmed"),
        "channel": ("", "Where it ran", "trimmed"),
        "channel_type": ("", "owned or paid", "trimmed"),
        "offer": ("", "The offer the campaign carried, as written", "trimmed"),
        "spend_twd": ("NT$", "Total cost = media + messaging + offer + creative", "text to integer"),
        "media_twd": ("NT$", "Paid media and store promotion cost (paid rows only)", "text to integer"),
        "messaging_twd": ("NT$", "Cost of sending (owned rows only)", "text to integer"),
        "offer_twd": ("NT$", "Cost of the offers taken up by 30 June 2026", "text to integer"),
        "creative_twd": ("NT$", "Creative, production and agency cost", "text to integer"),
        "sent": ("messages", "Messages sent or numbers dialled (owned rows only)", "text to integer"),
        "reach": ("people", "People reached or leaflets handed out (paid rows only)", "text to integer"),
        "clicks": ("count", "Owned: clicked or replied (calls: conversations); paid: ad clicks; retail: QR scans", "text to integer"),
        "conversions": ("count", "Customers credited with taking the offer or opening a line by 30 June 2026", "text to integer"),
        "revenue_twd": ("NT$", "Revenue credited to the campaign (six months per conversion)", "text to integer"),
        "launched_days_after_brief": ("days", "Days from the brief to the first send", "text to integer"),
        "impressions": ("count", "Times the ad was shown (Meta Ads, Google Search, LINE Ads only)", "text to integer"),
        "holdout_pct": ("percent", "Share of chosen customers held back (owned rows only; 0 = nobody)", "text to integer"),
        "offer_id": ("", "Approved-offer key: data_boost, renewal_discount, device_credit, plan_upgrade, data_add_on, roaming_pass, welcome_gift, in_store_new_line_gift, comeback_offer; blank when unmapped", "offer name"),
        "offer_allowed": ("flag", "False when a current-customer retention offer ran on a win-back campaign", "offer_id, objective"),
        "offer_rule_note": ("", "Why offer_allowed is False", "offer_id, objective"),
        "target_segment_quality": ("", "missing, vague or stated", "target_segment"),
        "spend_identity_ok": ("flag", "spend_twd equals the four parts", "spend columns"),
        "blank_pattern_ok": ("flag", "blank-by-design cells follow channel_type; channel matches channel_type", "channel_type"),
        "send_cost_ok": ("flag", "messaging_twd follows the per-channel price (calls: per dial plus per conversation); blank on paid rows", "messaging_twd, sent, clicks"),
        "holdout_expected": ("flag", "owned campaign from July 2025 on", "channel_type, month"),
        "tracking_incomplete": ("flag", "the campaign has contacts dated after 2026-05-31", "contacts"),
    },
    "copy": {
        "campaign_id": ("", "Campaign id", ""),
        "headline": ("", "Headline or subject line as stored", "trimmed"),
        "body": ("", "Body text as stored", "trimmed"),
        "cta": ("", "Call to action", "trimmed"),
        "has_full_footer": ("flag", "body holds the legal footer word for word", "body"),
        "has_short_footer": ("flag", "body holds the short closing line", "body"),
        "sample_message_file": ("", "The file in sample_messages for this campaign", "file names"),
        "sample_message_ok": ("flag", "exactly one sample file and its suffix matches the channel", "file names, channel"),
    },
    "contacts": {
        "contact_id": ("", "Contact id", ""),
        "campaign_id": ("", "Campaign id (joins to campaigns)", ""),
        "sub_id": ("", "Customer id", ""),
        "group": ("", "treatment (sent) or holdout (chosen, set aside at random, sent nothing)", "trimmed"),
        "contact_date": ("date", "Date of the send (holdout rows: the date the others were contacted)", "parsed"),
        "channel": ("", "Channel of the contact", "trimmed"),
        "delivered": ("0/1", "1 if the message arrived or the call connected; blank for holdout and paid rows", "text to integer"),
        "opened": ("0/1", "1 if opened (LINE, Email, App Push only); blank where it cannot be measured", "text to integer"),
        "clicked": ("0/1", "1 if clicked, replied or talked to an agent; blank for holdout and paid rows", "text to integer"),
        "converted": ("0/1", "1 if the customer took the offer or opened a line within the tracking window", "text to integer"),
        "conversion_date": ("date", "Date of the conversion; blank if none", "parsed"),
        "offer_redeemed": ("0/1", "1 if the customer used the campaign's offer", "text to integer"),
        "revenue_twd": ("NT$", "Revenue credited for this customer (six-month rule)", "text to integer"),
        "attribution": ("", "last_touch_30d, holdout_same_window, click_id, store_code", "trimmed"),
        "channel_type": ("", "owned or paid, from the campaign", "join to campaigns"),
        "objective": ("", "The campaign's objective", "join to campaigns"),
        "offer_id": ("", "The campaign's approved-offer key", "join to campaigns"),
        "campaign_month": ("YYYY-MM", "The campaign's month", "join to campaigns"),
        "in_customer_file": ("flag", "sub_id is in the customer file", "join to customers"),
        "conversion_lag_days": ("days", "conversion_date minus contact_date; blank when not converted", "dates"),
        "window_complete": ("flag", "contact_date on or before 2026-05-31 (30-day window finished by 30 June)", "contact_date"),
        "contact_month_matches_campaign": ("flag", "contact month equals the campaign month", "contact_date, campaign_month"),
        "after_customer_churn": ("flag", "contact_date after the customer's churn_date", "join to customers"),
        "duplicate_credit": ("flag", "converted row whose sub_id, offer and conversion_date also appear on another campaign's converted row", "converted rows"),
        "holdout_treated_elsewhere_30d": ("flag", "held-back rows: the customer was treated by another owned campaign 0 to 30 days after the hold-back date; blank on other rows", "self-join on sub_id"),
        "treated_elsewhere_30d": ("flag", "owned treated rows: the same rule; blank on other rows", "self-join on sub_id"),
    },
}
LATEST = {row["column"] for row in rules.LEAKY_COLUMNS if row["why"].startswith("latest") or row["column"] in ("tenure_months", "contract_status")}
OUTCOME = {row["column"] for row in rules.LEAKY_COLUMNS if "outcome" in row["why"]}


def _type_name(series: pd.Series, column: str) -> str:
    dtype = str(series.dtype)
    if dtype == "Int64":
        return "integer (blank allowed)"
    if dtype == "boolean":
        return "flag True/False (blank when unknown)"
    if column.endswith("date") or column in ("contract_end", "last_day", "conversion_date", "contact_date"):
        return "date YYYY-MM-DD or blank"
    return "text"


def _example(series: pd.Series) -> str:
    non_blank = series[series.notna()]
    if str(series.dtype) == "boolean":
        return "True" if bool(non_blank.astype(bool).any()) else ("False" if len(non_blank) else "")
    non_blank = non_blank[non_blank.astype(str) != ""]
    return str(non_blank.iloc[0]) if len(non_blank) else ""


def build_dictionary(tables: dict) -> pd.DataFrame:
    rows = []
    for table, df in tables.items():
        meanings = MEANINGS[table]
        for column in df.columns:
            unit, meaning, derived = meanings.get(column, ("", "", ""))
            series = df[column]
            blank = series.isna()
            if str(series.dtype) not in ("Int64", "boolean"):
                blank = blank | (series == "")
            if column in OUTCOME:
                latest = "outcome"
            elif column in LATEST and table in ("customers",):
                latest = "latest value"
            else:
                latest = ""
            rows.append({
                "table": table, "column": column, "type": _type_name(series, column), "unit": unit, "meaning": meaning,
                "example": _example(series), "pct_blank": round(100.0 * float(blank.mean()), 2) if len(series) else 0.0,
                "distinct_values": int(series.dropna().nunique()), "latest_value_or_outcome": latest,
                "derived_by": derived,
            })
    return pd.DataFrame(rows, columns=DICTIONARY_COLUMNS)
