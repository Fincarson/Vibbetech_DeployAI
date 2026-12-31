"""The one-page summary of Part 5 (05_engine_summary.md): every number read from the generated tables.

markdown(campaigns_table, audiences_table, findings, refusals, ledger_table, draft_verdicts, offers_table, cfg) -> str.
Sections: one row per goal (campaign, counts, reserved cost, expected range, break-even, verdict); the top five
audit findings; the permission line; how the engine weighs objectives (round 3); the limits.
"""
import pandas as pd

from formosa.engine.pack import PERMISSION, PRIORITIES


def _n(value) -> str:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    if v != v:
        return "n/a"
    return ("minus NT$" if v < 0 else "NT$") + "{:,}".format(int(round(abs(v))))


def _c(value) -> str:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    return "{:,}".format(int(round(v))) if v == v else "n/a"


def markdown(campaigns: pd.DataFrame, audiences: pd.DataFrame, findings: pd.DataFrame, refusals: pd.DataFrame, ledger: pd.DataFrame, drafts: pd.DataFrame,
             offers: pd.DataFrame, cfg: dict) -> str:
    budget = float(cfg["facts"]["pilot_budget_twd"]["value"])
    total = ledger[ledger["line"] == "total reserved"].iloc[0] if len(ledger) else None
    lines = ["# Part 5: the campaign engine (one page)", ""]
    lines.append("Every number here is read from a table in this folder (05_*.csv). A marketer fills in the Excel brief form, runs `python run.py brief <file>` and gets a "
                 "campaign pack: who (a written rule with counts), the approved offer by id, the channel, two or three checked message variants with the offer line and the "
                 "legal footer inserted by code, timing, the held-back group, the money, the stop rule, the QA checklist and a decision record to sign. The model proposes "
                 "wording; code decides everything else. The same checker audits all 240 past campaigns.")
    lines.append("")
    lines.append("## The campaigns the engine built (one per goal)")
    lines.append("")
    lines.append("| Goal | Campaign (who, offer, channel, timing) | Funding | Sample | At scale | Contacts (held back) | Reserved | Expected value (low to high, base) | Break-even | Verdict |")
    lines.append("|---|---|---|---:|---:|---|---:|---|---|---|")
    from formosa.engine.campaign import brief_order

    ordered = campaigns.assign(_order=campaigns["campaign_id"].map(brief_order)).sort_values("_order")
    for _, r in ordered.iterrows():
        who = r["who"] if len(str(r["who"])) < 120 else str(r["who"])[:117] + "..."
        contacts = "%s (%s)" % (_c(r["contacts"]), _c(r["held_back"])) if r["audience_id"] else "%s expected lines" % _c(r["offer_offered"])
        lines.append("| %s (%s) | %s; %s (%s); %s; first send %s, %d days | %s | %s | %s | %s | %s | %s to %s, base %s | %s | %s |" % (
            r["goal"], r["campaign_id"], who, r["offer_name"], r["offer_id"], r["channel"], r["first_send"], int(r["run_days"]), r["funding"], _c(r["customers_sample"]),
            _c(r["customers_at_scale"]), contacts, _n(r["reserved_total_twd"]), _n(r["expected_low_twd"]), _n(r["expected_high_twd"]), _n(r["expected_base_twd"]),
            str(r["break_even"]).split(" (")[0], r["verdict"]))
    lines.append("")
    if total is not None:
        n_pilot = int((campaigns["funding"] == "pilot").sum())
        n_regular = int((campaigns["funding"] != "pilot").sum())
        regular = ledger[ledger["line"] == "total regular"]
        lines.append("The %d pilot-funded reservations sum to %s of the %s pilot, leaving %s for moves under the stop rule; %s calls a month against the call centre's %s (05_ledger.csv). "
                     "Reserved means a card hold on the most each campaign could cost; offers are paid only on take-up.%s" % (
                         n_pilot, _n(total["reserved_twd"]), _n(budget), _n(total["reserve_left_twd"]), _c(total["calls_per_month"]), _c(total["calls_cap_per_month"]),
                         (" The %d regular-budget campaigns (%s) run beside the pilot from Formosa's usual campaign and media budgets, with their own held-back groups and the same checks."
                          % (n_regular, _n(regular.iloc[0]["reserved_twd"]))) if n_regular and len(regular) else ""))
        lines.append("")
    lines.append("Audiences (05_audiences.csv): " + "; ".join("%s %s in the sample (%s at scale), %s" % (r["audience_id"], _c(r["customers_sample"]), _c(r["customers_at_scale"]),
                                                                                                        str(r["rule_plain"])[:90] + "...") for _, r in audiences.iterrows()))
    lines.append("")
    if len(refusals):
        lines.append("Must-refuse briefs: %d of %d refused with their expected rule (05_refusals.csv), for example %s." % (
            int((refusals["refused"] == True).sum()), len(refusals), "; ".join("%s (%s)" % (r["brief_id"], r["rule_id"]) for _, r in refusals.head(3).iterrows())))  # noqa: E712
        lines.append("")
    if len(drafts):
        valid = drafts[drafts["status"] == "valid"]
        lines.append("Saved AI drafts (05_draft_verdicts.csv): %d files, %d valid; %d of %d variants pass the checker; blocked drafts stay in the folder, marked blocked." % (
            len(drafts), len(valid), int(drafts["variants_passed"].sum()), int(drafts["variants_total"].sum())))
        lines.append("")
    lines.append("## Top audit findings on the 240 past campaigns (05_audit_findings.csv)")
    lines.append("")
    for _, r in findings.head(5).iterrows():
        count = "%s of %s (%.1f%%)" % (_c(r["count"]), _c(r["of"]), float(r["share_pct"])) if r["share_pct"] == r["share_pct"] else _c(r["count"])
        lines.append("%d. %s: %s. %s. What the engine does: %s." % (int(r["rank"]), r["finding"], count, r["why_it_matters"], r["what_the_engine_does"]))
    lines.append("")
    lines.append("## Permission")
    lines.append("")
    lines.append(PERMISSION)
    lines.append("")
    lines.append("## How the engine weighs objectives (client answer, round 3: our call, stated)")
    lines.append("")
    lines.extend(PRIORITIES)
    lines.append("")
    lines.append("## Limits")
    lines.append("")
    lines.append("- No per-customer consent flags exist: reach is planned with the fact sheet's channel shares (former customers: the same shares, a stated assumption); the send list says to check Formosa's consent list at send time.")
    lines.append("- plan_type, allowance and contract_end are latest values (1 Jul 2026): right for today's audience, never for a back-test.")
    lines.append("- contract_end is unreliable for the Renewal discount (221 impossible values; a blank counts as out of contract), so renewal eligibility is confirmed on the call.")
    lines.append("- The save rate is unknown until the pilot measures it; the retention value is a range over the Part 4 scenarios.")
    lines.append("- Taiwan's rules on marketing messages (PDPA, NCC) are not checked by this code; the brand guide and the fact sheet are.")
    lines.append("- Offline, a new brief without a saved AI draft gets template copy and a needs-live-run line; with a key, `--live` drafts wording through the same prompt file.")
    lines.append("")
    stopped = offers[offers["status"].str.startswith("stopped")]
    if len(stopped):
        lines.append("Stopped offers (refused with the evidence): " + "; ".join("%s: %s" % (r["name"], r["stop_evidence"]) for _, r in stopped.iterrows()))
        lines.append("")
    return "\n".join(lines)
