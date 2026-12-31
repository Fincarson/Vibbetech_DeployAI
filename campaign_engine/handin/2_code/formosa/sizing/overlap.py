"""No double counting: one offer per customer, written in plain words and applied in code (04_overlap.csv).

build(reg, tables, customers, contacts) -> one row per rule: rule_no, rule, claimed_by, removed_from,
    customers_sample, customers_at_scale, basis, note. The three goal ranges may be added only after these rules
    (the summary says so).
Rules: a postpaid customer with a labelled leave signal belongs to Goal 1 only (already held out of the upsell
    pools); a customer with a bill-problem note gets care only, no promotion; family and business customers are
    in no pool; prepaid customers have no retention offer; a former customer counts in Goal 3 (win-back) only and
    win-back sends to current customers are flagged; paid lines credited to family or business are flagged.
"""
import pandas as pd

from formosa.analysis.common import mask

COLUMNS = ["rule_no", "rule", "claimed_by", "removed_from", "customers_sample", "customers_at_scale", "basis", "note"]
TODAY = "today's audience (1 Jul 2026)"
IN_SAMPLE = "in-sample association"


def winback_sends_to_current_customers(contacts: pd.DataFrame, customers: pd.DataFrame) -> int:
    """Owned win-back contact rows whose customer had joined (join_month_est) and had not left by the contact date (the
    Part 2 check's rule, so the count ties to 02_checks.csv)."""
    rows = contacts[(contacts["channel_type"] == "owned") & (contacts["objective"] == "winback")]
    cust = customers.set_index("sub_id")
    join_month = rows["sub_id"].map(cust["join_month_est"]).fillna("")
    still = (mask(rows["in_customer_file"]) & (join_month != "") & (join_month <= rows["contact_date"].astype(str).str[:len("YYYY-MM")])
             & ~mask(rows["after_customer_churn"]))
    return int(still.sum())


def build(reg, tables: dict, customers: pd.DataFrame, contacts: pd.DataFrame) -> pd.DataFrame:
    ratio = float(reg.base("sample_ratio"))
    seg = tables["segments"].set_index("segment_id")
    room = tables["room_to_earn"].set_index("offer")
    mix = tables["new_line_mix"].set_index("plan")
    rows = []

    def add(rule, claimed, removed, n, basis, note):
        rows.append({"rule_no": len(rows) + 1, "rule": rule, "claimed_by": claimed, "removed_from": removed, "customers_sample": int(n),
                     "customers_at_scale": int(round(float(n) * ratio)), "basis": basis, "note": note})

    held_out = {offer: int(room.loc[offer, "excluded_leave_signal"]) for offer in ("Plan upgrade", "Data add-on", "Roaming pass")}
    add("a postpaid customer with a labelled leave signal belongs to Goal 1 (keep) only: no upsell offer while the care call is open", "Goal 1",
        "Goal 2 upsell pools (Plan upgrade %d, Data add-on %d, Roaming pass %d customers held out)" % (held_out["Plan upgrade"], held_out["Data add-on"], held_out["Roaming pass"]),
        max(held_out.values()), TODAY, "03_room_to_earn.csv excluded_leave_signal; the largest pool's count is shown, the pools overlap")
    add("a customer with a bill-problem note gets care only: fix the bill first, no promotion", "Goal 1 (care only)", "the Data boost (plan mix)",
        int(reg.base("g1_stock_bill_problem")), TODAY, "of the Goal 1 stock; counted in the boost-eligible share")
    add("family and business customers belong to other teams: flagged, in no pool", "no goal", "every pool", int(seg.loc["S06", "customers_sample"]), TODAY,
        "03_segments.csv S06; the fact sheet says do not market to them in the pilot")
    add("prepaid customers have no contract and no approved retention offer: Goal 1 is postpaid only", "no goal (retention)", "Goal 1", int(seg.loc["S05", "customers_sample"]), TODAY,
        "03_segments.csv S05")
    still = winback_sends_to_current_customers(contacts, customers)
    add("a former customer counts in Goal 3 (win-back) only; a win-back send to someone still a customer is flagged, never valued", "Goal 3", "Goal 1 and Goal 2",
        still, IN_SAMPLE, "treated win-back contact rows in the sample whose customer was still active on the contact date (02_contacts.csv); Part 5's audience rules drop them")
    fb = int(mix.loc["family", "new_lines"]) + int(mix.loc["business", "new_lines"])
    add("a paid new line credited to a family or business plan is flagged: another team's line, not Goal 3 value", "no goal", "Goal 3 credited lines", fb, IN_SAMPLE,
        "03_new_line_mix.csv family plus business lines in the sample (credited)")
    return pd.DataFrame(rows, columns=COLUMNS)
