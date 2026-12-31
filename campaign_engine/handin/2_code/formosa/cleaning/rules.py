"""The written rules every cleaning step applies: allowed values, ID patterns, blank-by-design cells, channel
prices, the leaky columns, and the source labels a rule may carry.

Nothing here is a case number: counts come from the data at run time. The allowed values and patterns come
from the data sheet; the source label of each rule says so in the outputs.
"""
import re

# ---------------------------------------------------------------- source labels (the only allowed forms)


def data_sheet(quote: str) -> str:
    return 'DATA_SHEET.md: "%s"' % quote


def fact_sheet(quote: str) -> str:
    return 'FACT_SHEET.md: "%s"' % quote


def brand_guide(quote: str) -> str:
    return 'brand_guidelines.md: "%s"' % quote


def case_document(quote: str) -> str:
    return 'case document: "%s"' % quote


def client_answer(round_no: int) -> str:
    return "client answer, round %d" % round_no


TEAM_ASSUMPTION = "team assumption"
CHECK_WE_RAN = "check we ran"

# ---------------------------------------------------------------- keys and ID patterns
ID_PATTERNS = {
    "sub_id": re.compile(r"SUB\d{6}"),
    "ticket_id": re.compile(r"TCK\d{6}"),
    "campaign_id": re.compile(r"CMP\d{4}"),
    "contact_id": re.compile(r"CT\d{7}"),
}
PRIMARY_KEYS = {
    "subscribers": "sub_id",
    "support_tickets": "ticket_id",
    "campaigns": "campaign_id",
    "campaign_copy": "campaign_id",
    "campaign_contacts": "contact_id",
}

# ---------------------------------------------------------------- allowed values (data sheet)
PLAN_TYPES = ["prepaid", "postpaid_basic", "postpaid_premium", "family", "business"]
REGIONS = ["Hsinchu", "Kaohsiung", "New Taipei", "Taichung", "Tainan", "Taipei", "Taoyuan", "other"]
DEVICE_TIERS = ["low", "mid", "high", "flagship"]
TICKET_CATEGORIES = ["billing", "cancel_inquiry", "coverage", "device", "plan_change", "roaming", "other"]
OWNED_CHANNELS = ["SMS", "LINE", "Email", "App Push", "Outbound Call"]
PAID_CHANNELS = ["Meta Ads", "Google Search", "LINE Ads", "Retail Promotion"]
CHANNELS = OWNED_CHANNELS + PAID_CHANNELS
CHANNEL_TYPES = ["owned", "paid"]
OBJECTIVES = ["acquire", "upsell", "roaming", "winback"]
GROUPS = ["treatment", "holdout"]
ATTRIBUTIONS = ["last_touch_30d", "holdout_same_window", "click_id", "store_code"]
OPENED_CHANNELS = ["LINE", "Email", "App Push"]
UNKNOWN_LABEL = "Unknown"

ALLOWED = {
    "plan_type": PLAN_TYPES,
    "region": REGIONS,
    "device_tier": DEVICE_TIERS,
    "category": TICKET_CATEGORIES,
    "channel": CHANNELS,
    "channel_type": CHANNEL_TYPES,
    "objective": OBJECTIVES,
    "group": GROUPS,
    "attribution": ATTRIBUTIONS,
}

# ---------------------------------------------------------------- offers (names as campaigns.csv writes them)
OFFER_IDS = {
    "Data boost": "data_boost",
    "Renewal discount": "renewal_discount",
    "Device credit": "device_credit",
    "Plan upgrade": "plan_upgrade",
    "Data add-on": "data_add_on",
    "Roaming pass": "roaming_pass",
    "Welcome gift": "welcome_gift",
    "In-store new-line gift": "in_store_new_line_gift",
    "Comeback offer": "comeback_offer",
}
# Offers the fact sheet restricts to current customers; using one on a win-back campaign is flagged.
RETENTION_OFFERS_CURRENT_CUSTOMERS_ONLY = ["renewal_discount", "data_boost", "device_credit"]

# ---------------------------------------------------------------- campaigns: blanks by design, numbers, prices
CAMPAIGN_NUMBER_COLUMNS = ["spend_twd", "media_twd", "messaging_twd", "offer_twd", "creative_twd", "sent", "reach",
                           "clicks", "conversions", "revenue_twd", "launched_days_after_brief", "impressions",
                           "holdout_pct"]
BLANK_ON_PAID = ["sent", "messaging_twd", "holdout_pct"]
BLANK_ON_OWNED = ["reach", "media_twd", "impressions"]
BLANK_ON_RETAIL = ["impressions"]
SPEND_PARTS = ["media_twd", "messaging_twd", "offer_twd", "creative_twd"]
# NT$ per message on the owned non-call channels; found by dividing messaging_twd by sent (check we ran).
CHANNEL_PRICES = {"SMS": 0.25, "LINE": 0.20, "Email": 0.03, "App Push": 0.01}
CALL_CHANNEL = "Outbound Call"

SEGMENT_MISSING = ["", "TBD", "not yet defined"]
SEGMENT_VAGUE = ["everyone", "all subscribers", "broad target", "general customer base"]
SEGMENT_EXAMPLE = "high-usage prepaid users"

SAMPLE_SUFFIX_BY_CHANNEL = {"Email": "email", "SMS": "sms", "LINE": "line", "App Push": "push",
                            "Outbound Call": "call", "Meta Ads": "meta_ad", "LINE Ads": "line_ad",
                            "Google Search": "search_ad", "Retail Promotion": "store"}

# ---------------------------------------------------------------- contacts
CONTACT_FLAG_COLUMNS = ["delivered", "opened", "clicked", "converted", "offer_redeemed"]
CONTACT_NUMBER_COLUMNS = CONTACT_FLAG_COLUMNS + ["revenue_twd"]

# ---------------------------------------------------------------- subscribers
SUBSCRIBER_NUMBER_COLUMNS = ["monthly_arpu_twd", "tenure_months", "data_gb", "churn_flag"]
PROFILE_COLUMNS = ["data_gb", "region", "device_tier"]

# ---------------------------------------------------------------- notes safety scans
SCAN_PATTERNS = {
    "phone_like": re.compile(r"(?<!\d)(?:\d[ -]?){8,}(?!\d)"),
    "email_like": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "url_like": re.compile(r"(?i)\b(?:https?://|www\.)\S+"),
    "instruction_like": re.compile(r"(?i)\b(?:ignore (?:all |the |any |these |your )?(?:previous|prior|above|earlier|brand|rules?|instructions?|guide)"
                                   r"|system prompt|you are now|disregard)\b"),
}

# ---------------------------------------------------------------- what was known when (step H)
LEAKY_COLUMNS = [
    {"column": "plan_type", "table": "customers",
     "why": "latest value (1 July 2026, or the last day for leavers); a plan-upgrade converter already shows premium",
     "use_instead": "plan at the cutoff is unknown; state the assumption, or use notes dated before the cutoff"},
    {"column": "monthly_arpu_twd", "table": "customers",
     "why": "latest average bill, not the bill on the cutoff date",
     "use_instead": "treat as a current-audience field only"},
    {"column": "data_gb_allowance", "table": "customers",
     "why": "latest allowance; derived from data_gb, which is a latest value",
     "use_instead": "treat as a current-audience field only"},
    {"column": "unlimited_data", "table": "customers",
     "why": "derived from data_gb, which is a latest value",
     "use_instead": "treat as a current-audience field only"},
    {"column": "contract_end", "table": "customers",
     "why": "latest contract end; a renewal after the cutoff overwrites the value that applied at the cutoff",
     "use_instead": "do not read months-to-contract-end as of a past date"},
    {"column": "contract_status", "table": "customers",
     "why": "derived from contract_end as of 2026-07-01",
     "use_instead": "do not use at a past cutoff"},
    {"column": "region", "table": "customers",
     "why": "latest value; earlier values are not kept",
     "use_instead": "assume unchanged and say so"},
    {"column": "device_tier", "table": "customers",
     "why": "latest value; earlier values are not kept",
     "use_instead": "assume unchanged and say so"},
    {"column": "tenure_months", "table": "customers",
     "why": "counts to the customer's last day, so leavers show mechanically shorter tenure in any window",
     "use_instead": "tenure_at(customers, cutoff) from join_month_est"},
    {"column": "churn_flag", "table": "customers",
     "why": "the outcome", "use_instead": "only as the outcome after the cutoff"},
    {"column": "churn_date", "table": "customers",
     "why": "the outcome", "use_instead": "only as the outcome after the cutoff (active_at handles it)"},
    {"column": "converted", "table": "contacts",
     "why": "the outcome of a contact", "use_instead": "only as the outcome"},
    {"column": "conversion_date", "table": "contacts",
     "why": "the outcome of a contact", "use_instead": "only as the outcome"},
    {"column": "offer_redeemed", "table": "contacts",
     "why": "the outcome of a contact", "use_instead": "only as the outcome"},
    {"column": "revenue_twd", "table": "contacts",
     "why": "the outcome of a contact", "use_instead": "only as the outcome"},
]
LEAKY_SOURCE = data_sheet("are the latest known values")
