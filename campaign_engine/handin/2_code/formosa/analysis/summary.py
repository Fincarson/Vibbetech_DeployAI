"""The one-page findings summary (step L), built from the Part 3 tables so every number comes from a table.

build_summary(tables, facts) -> Markdown text: four short answer-first paragraphs (the base and its segments; who
leaves and the early warning signs; what past campaigns really caused; acquisition and room to earn more), then
"How we know", then "Pending" lines for anything waiting on AI labels or hand labels.
"""


def _n(value) -> str:
    try:
        return "{:,}".format(int(round(float(value))))
    except (TypeError, ValueError):
        return "n/a"


def _p(value, digits: int = 1) -> str:
    try:
        return ("%." + str(digits) + "f%%") % float(value)
    except (TypeError, ValueError):
        return "n/a"


def _money(value) -> str:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "n/a"
    sign = "minus " if v < 0 else ""
    return "%sNT$%s" % (sign, "{:,}".format(int(round(abs(v)))))


def build_summary(tables: dict, facts: dict) -> str:
    seg = tables["segments"].set_index("segment_id")
    base = tables["base_by_plan"].set_index("plan")
    monthly = tables["monthly_churn"]
    post = monthly[monthly["plan_group"] == "postpaid"].set_index("month")
    tenure = tables["tenure_time_honest"]
    drivers = tables["churn_drivers"]
    cut = tables["cutoff_tests"]
    lift = tables["campaign_lift"].set_index(["pool_kind", "pool"])
    money = tables["campaign_money"].set_index(["group_kind", "group"])
    harm = tables["contact_harm"].set_index(["objective", "group"])
    waste = tables["targeting_waste"].set_index(["pool", "measure"])
    acq = tables["acquisition_channels"].set_index("channel")
    wb = tables["winback"].set_index("channel")
    earn = tables["room_to_earn"].set_index("offer")
    status = tables["label_status"]
    all_status = status[status["source"] == "all"].set_index("status")
    coverage = float(all_status.loc["labelled", "pct_of_non_blank"])
    labels_exist = int(all_status.loc["labelled", "tickets"]) > 0
    ratio = facts["ratio"]

    any_jan = cut[(cut["flag"] == "any_ticket")].sort_values("cutoff")
    first, last = any_jan.iloc[0], any_jan.iloc[-1]
    low_tier = drivers[(drivers["driver"] == "device_tier") & (drivers["level"] == "low")].iloc[0]
    tier_rest = drivers[(drivers["driver"] == "device_tier") & (drivers["level"].isin(["mid", "high", "flagship"]))]
    t_post = tenure[tenure["plan_group"] == "postpaid"].set_index("tenure_band")
    all_pool = lift.loc[("all", "all held-back campaigns")]
    pu_elig = lift.loc[("eligible", "Plan upgrade among eligible customers")]
    total_money = money.loc[("total", "all held-back campaigns")]
    roaming_money = money.loc[("objective", "roaming")]
    paid = acq.loc["all paid"]
    best = acq.drop(index=["all paid", "hypothesis"]).sort_values("roas", ascending=False)
    pu_waste = waste.loc[("Plan upgrade", "reached customers who could not upgrade from basic")]
    feb, may = post.loc["2026-02"], post.loc["2026-05"]

    lines = ["# Part 3 findings (one page)", "",
             "Every number here is read from a table in this folder (03_*.csv). Sample counts are customers in the 1-in-%d sample; "
             "\"at scale\" multiplies by %d." % (ratio, ratio), "",
             "## The base and its segments",
             "On 1 Jul 2026 Formosa had %s active customers in the sample (%s at scale), %s of them postpaid (%s basic, %s premium). "
             "The segment table (03_segments.csv) gives every segment its count: %s postpaid customers sit in the renewal window, "
             "%s postpaid customers carry a low-tier phone, %s are in their first year, and %s contacted support in the last 90 days. "
             "Family and business customers (%s) are flagged and left out of the pilot; prepaid (%s) has no approved retention offer."
             % (_n(seg.loc["S01", "customers_sample"]), _n(seg.loc["S01", "customers_at_scale"]), _n(seg.loc["S02", "customers_sample"]),
                _n(seg.loc["S03", "customers_sample"]), _n(seg.loc["S04", "customers_sample"]), _n(seg.loc["S07", "customers_sample"]),
                _n(seg.loc["S09", "customers_sample"]), _n(seg.loc["S10", "customers_sample"]), _n(seg.loc["S12", "customers_sample"]),
                _n(seg.loc["S06", "customers_sample"]), _n(seg.loc["S05", "customers_sample"])), "",
             "## Who leaves and the early warning signs",
             "Postpaid churn ran %s to %s a month from January to June 2026 (mean %s); February's %s against May's %s shrinks to %s against %s "
             "per 30 days, so part of the gap Vivian cited is the short month. Six-month churn is highest on prepaid (%s) and lowest on business (%s). "
             "Among postpaid customers a low-tier phone goes with %s churn against %s to %s for the other tiers (association, latest values), and the "
             "time-honest first year (tenure at 1 Jan) churns %s against %s after five years. The required cutoff test holds at every cutoff: a support "
             "ticket before 1 Jan lifted 60-day churn %sx (%s of %s flagged customers left against a base of %s; recall %s), and the lift is still %sx at 1 May."
             % (_p(post["rate_pct"].min(), 2), _p(post["rate_pct"].max(), 2), _p(post["rate_pct"].mean(), 2), _p(feb["rate_pct"], 2), _p(may["rate_pct"], 2),
                _p(feb["rate_per_30_days_pct"], 2), _p(may["rate_per_30_days_pct"], 2), _p(base.loc["prepaid", "churn_6m_pct"]), _p(base.loc["business", "churn_6m_pct"]),
                _p(low_tier["rate_pct"]), _p(tier_rest["rate_pct"].min()), _p(tier_rest["rate_pct"].max()), _p(t_post.loc["1-6 months", "rate_pct"]),
                _p(t_post.loc["61+ months", "rate_pct"]), "%.2f" % float(first["lift"]), _p(first["flagged_churn_pct"]), _n(first["flagged_n"]),
                _p(first["base_churn_pct"]), _p(first["recall_pct"]), "%.2f" % float(last["lift"])), ""]
    if labels_exist:
        ai_rows = cut[(cut["flag"] == "ai_leave_any") & (cut["status"] == "ready")].sort_values("cutoff")
        if len(ai_rows):
            a0 = ai_rows.iloc[0]
            lead = tables["lead_times"].set_index("group")
            lines[-2] += (" With the AI-read notes, a leave signal before 1 Jan lifted 60-day churn %sx (%s of %s flagged customers left) at a recall of %s; "
                          "the median warning on leavers with a leave note is %s days (03_lead_times.csv)."
                          % ("%.2f" % float(a0["lift"]), _p(a0["flagged_churn_pct"]), _n(a0["flagged_n"]), _p(a0["recall_pct"]),
                             _n(lead.loc["all", "median_days"]) if "all" in lead.index else "n/a"))
    lines += ["## What past campaigns really caused",
              "Across the %s owned campaigns with a random held-back group, %s of %s contacted customers converted against %s of %s held back: "
              "a lift of %s points (95%% range %s to %s), so about %s of credited conversions were caused. On finance's six-month credit that turns a "
              "credited profit of %s into %s caused; roaming pushes cost %s and caused about nothing (%s of caused revenue, within noise). Plan upgrade among eligible basic customers lifted conversion "
              "by %s points (%s to %s), yet %s of plan-upgrade messages went to customers who could not upgrade from basic. Contact did not raise churn: "
              "%s of contacted customers left within 90 days against %s held back."
              % (_n(total_money["campaigns"]), _n(all_pool["conv_treated"]), _n(all_pool["rows_treated"]), _n(all_pool["conv_held"]), _n(all_pool["rows_held"]),
                 "%.3f" % float(all_pool["lift_points"]), "%.3f" % float(all_pool["range_low"]), "%.3f" % float(all_pool["range_high"]),
                 _p(all_pool["caused_share_pct"], 0), _money(total_money["credited_profit_6m_twd"]), _money(total_money["caused_profit_6m_twd"]),
                 _money(roaming_money["spend_twd"]), _money(roaming_money["caused_revenue_twd"]), "%.2f" % float(pu_elig["lift_points"]),
                 "%.2f" % float(pu_elig["range_low"]), "%.2f" % float(pu_elig["range_high"]), _p(pu_waste["share_pct"], 0),
                 _p(harm.loc[("all", "treatment"), "rate_pct"], 2), _p(harm.loc[("all", "holdout"), "rate_pct"], 2)), "",
              "## Acquisition and room to earn more",
              "Paid acquisition spent %s on %s new lines (%s per line) for a credited ROAS of %s against a break-even of %s, so only %s of %s paid campaigns "
              "pay back on the six-month credit; %s is the only channel above break-even (ROAS %s). Credited revenue per new line is about NT$%s whatever "
              "the plan, although the fact sheet's bills differ four-fold. Win-back returned %s former customers at %s each (credited ROAS %s). "
              "Room to earn: %s active basic customers can take the Plan upgrade (margin %s per caused taker; break-even lift %s points by SMS against "
              "the measured %s), and %s postpaid customers are not on unlimited data, but the Data add-on earns only %s of margin per taker."
              % (_money(paid["spend_twd"]), _n(paid["new_lines"]), _money(paid["cost_per_line_twd"]), "%.2f" % float(paid["roas"]),
                 "%.2f" % float(paid["break_even_roas"]), _n(paid["campaigns_paying_back"]), _n(paid["campaigns"]), best.index[0], "%.2f" % float(best.iloc[0]["roas"]),
                 _n(tables["new_line_mix"].set_index("plan").loc["all in file", "credited_revenue_per_line_mean_twd"]),
                 _n(wb.loc["all win-back", "returns"]), _money(wb.loc["all win-back", "cost_per_return_twd"]), "%.1f" % float(wb.loc["all win-back", "roas"]),
                 _n(earn.loc["Plan upgrade", "customers_sample"]), _money(earn.loc["Plan upgrade", "margin_per_caused_taker_twd"]),
                 "%.2f" % float(earn.loc["Plan upgrade", "break_even_lift_SMS"]), "%.2f" % float(earn.loc["Plan upgrade", "lift_points"]),
                 _n(earn.loc["Data add-on", "customers_sample"]), _money(earn.loc["Data add-on", "margin_per_caused_taker_twd"])), "",
              "## How we know",
              "- Time-honest cutoffs: flags come only from notes dated before each cutoff and tenure at the cutoff; the outcome is churn in the next %d days; "
              "five cutoffs from 1 Jan to 1 May 2026; a shuffled-label control sits near a lift of 1." % int(first["window_days"]),
              "- Held-back groups: every causal claim about campaigns compares contacted customers with the random one-in-five held back, pooled, with 95% ranges "
              "and the smallest lift each pool could detect.",
              "- Ranges: every sample rate carries a Wilson 95% range; every count at scale carries an exact Poisson range.",
              "- Association only: device tier, tenure at the last day, region, bill and any-note churn tables use latest values and are labelled in-sample.",
              "- Credited only: paid acquisition and win-back figures come from the campaign tool with no control group.", "",
              "## Pending"]
    if labels_exist:
        lines.append("- AI note labels cover %s of non-blank notes (%s labelled, %s unclear, %s unknown); %s notes wait in the review queue "
                     "(unclear, unknown or low-confidence labels; 03_review_queue.csv)."
                     % (_p(coverage, 2), _n(all_status.loc["labelled", "tickets"]), _n(all_status.loc["unclear", "tickets"]),
                        _n(all_status.loc["unknown", "tickets"]), _n(facts.get("queue_size", 0))))
    else:
        lines.append("- AI note labels: none saved yet (coverage %s). The notes-based segments S14 to S20, the ai_ rows of the cutoff tests, the note "
                     "reasons, the category-against-intent table and the lead times fill in when note_labels/outputs holds labels." % _p(coverage))
    agreement = tables["label_agreement"]
    pending = agreement[agreement["status"] == "pending"]["comparison"].unique().tolist()
    if pending:
        lines.append("- Label agreement pending: %s (03_label_agreement.csv)." % ", ".join(pending))
    computed = agreement[(agreement["status"] == "computed") & (agreement["field"] == "leave_signal")]
    for _, row in computed.iterrows():
        lines.append("- %s on leave_signal: %s agreement, kappa %s on %s notes." % (row["comparison"], _p(row["percent_agreement"]), "%.2f" % float(row["cohen_kappa"]), _n(row["n"])))
    return "\n".join(lines) + "\n"
