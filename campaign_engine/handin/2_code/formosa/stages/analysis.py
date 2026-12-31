"""Stage analysis (Part 3): the base and its segments, who leaves, early warning signs, campaigns, room to earn,
acquisition, the Part 3 checks, the charts and the one-page findings.

Reads:  ctx.tables clean.customers, clean.notes, clean.campaigns, clean.contacts, notes.read, notes.label_status,
        notes.agreement, notes.review_queue. Never writes to 3_ai_outputs (it is hashed before and after).
Writes: ctx.tables analysis.segments and analysis.<table> for every table below.
Files (prefix 03_): base_by_plan, segments, monthly_churn, churn_mix_rate, churn_drivers, tenure_time_honest,
        cutoff_tests, note_reasons, category_vs_intent, lead_times, holdout_balance, campaign_lift, campaign_halves,
        campaign_money, contact_harm, targeting_waste, late_credit, room_to_earn, acquisition_channels,
        acquisition_trend, new_line_mix, winback, checks, findings_summary.md, and the charts
        chart_base_by_plan, chart_monthly_churn, chart_churn_drivers, chart_cutoff_tests, chart_credited_vs_caused,
        chart_lift_by_offer, chart_reach_vs_eligible, chart_paid_channels, chart_paid_trend (always), chart_note_reasons
        and chart_lead_times (when labels exist).
Headline numbers: segments.*, churn.*, warning.*, campaigns.*, calls.* (the two call costs), earn.* (the corrected
        break-even lift and the roaming later passes), acquisition.*, winback.roas, checks.part3_fail.
"""
import pandas as pd

from formosa.ai.codebook import Codebook
from formosa.analysis import acquisition, base, campaigns, churn, earn, warning
from formosa.analysis.checks import run_checks
from formosa.analysis.summary import build_summary
from formosa.cleaning import rules
from formosa.manifest import hash_folder
from formosa.report.charts import bar_chart, grouped_bar_chart, line_chart

READS = ("clean.customers", "clean.notes", "clean.campaigns", "clean.contacts", "notes.read", "notes.label_status",
         "notes.agreement", "notes.review_queue")
WRITES = ("analysis.segments",)
STAGE = "analysis"
MIN_HELD_ROWS_FOR_CHART = 1000  # an offer pool with fewer held-back rows is too small to read on the lift chart
CHART_FLAGS = ["ai_leave_any", "any_ticket", "cancel_category", "short_tenure", "ai_leave_any_or_short_tenure"]  # the lines on the cutoff chart
SORT_KEYS = {
    "base_by_plan": "plan", "segments": "segment_id", "monthly_churn": ["plan_group", "month"], "churn_mix_rate": "row",
    "churn_drivers": ["driver", "level"], "tenure_time_honest": ["plan_group", "band_low"], "cutoff_tests": ["cutoff", "flag"],
    "note_reasons": ["kind", "value"], "category_vs_intent": ["category", "leave_signal"], "lead_times": "group",
    "holdout_balance": "measure", "campaign_lift": ["pool_kind", "pool"], "campaign_halves": ["pool", "half"],
    "campaign_money": ["group_kind", "group"], "contact_harm": ["objective", "group"], "targeting_waste": ["pool", "measure"],
    "late_credit": ["objective", "group"], "room_to_earn": "pool", "acquisition_channels": "channel",
    "acquisition_trend": ["kind", "period", "channel"], "new_line_mix": "plan", "winback": "channel", "checks": ["table", "check"],
    "label_status": ["source", "status"], "label_agreement": ["comparison", "field"],
}
SOURCE_FOOT = {
    "customers": "Source: the customer file as cleaned (02_customers.csv)",
    "notes": "Source: the support notes as cleaned (02_support_notes.csv) and the saved AI labels",
    "contacts": "Source: campaign contacts with a random held-back group (02_contacts.csv)",
    "campaigns": "Source: campaigns.csv (whole base, credited by the campaign tool)",
}


def call_fit_of(ctx) -> dict:
    """The Part 2 call-cost fit (NT$ per dial and per conversation) from the headline numbers."""
    numbers = ctx.headline.numbers
    return {"per_dial": numbers.get("calls.cost_per_dial", {}).get("value"),
            "per_conversation": numbers.get("calls.cost_per_conversation", {}).get("value")}


def _ai_hash(ctx) -> dict:
    folder = ctx.paths.ai_outputs_dir()
    return hash_folder(folder) if folder.is_dir() else {}


def run(ctx) -> dict:
    cfg = ctx.config
    customers = ctx.tables["clean.customers"]
    notes = ctx.tables["clean.notes"]
    camps = ctx.tables["clean.campaigns"]
    contacts = ctx.tables["clean.contacts"]
    read = ctx.tables["notes.read"]
    codebook = Codebook(cfg["ai"]["note_prompt_version"])
    ai_before = getattr(ctx, "ai_hash_before", None)
    if ai_before is None:
        ai_before = _ai_hash(ctx)
    labels_exist = bool((read["status"] == "labelled").any())
    ratio = int(cfg["facts"]["sample_ratio"]["value"])
    tables = {}

    # D. base and segments
    tables["base_by_plan"] = base.base_by_plan(customers, cfg)
    tables["segments"] = base.segments(customers, read, cfg)

    # E. who leaves
    monthly = pd.concat([churn.monthly_churn(customers, plans, label=name) for name, plans in churn.PLAN_GROUPS.items()], ignore_index=True)
    tables["monthly_churn"] = monthly
    tables["churn_mix_rate"] = churn.churn_mix_rate(customers, cfg)
    tables["churn_drivers"] = churn.churn_drivers(customers, notes, cfg)
    tenure = churn.tenure_time_honest(customers, cfg)
    tenure["band_low"] = tenure["tenure_band"].str.split("-").str[0].str.replace("+ months", "", regex=False).astype(int)
    tables["tenure_time_honest"] = tenure

    # F. early warning
    cutoffs = cfg["assumptions"]["cutoffs"]
    window = int(cfg["assumptions"]["cutoff_window_days"])
    tables["cutoff_tests"] = warning.cutoff_test(customers, read, warning.FLAGS, cutoffs, window)
    shuffles = [warning.shuffled_lift(customers, read, "any_ticket", cutoffs[0], window, cfg["run"]["seed"])]
    if labels_exist:
        shuffles.append(warning.shuffled_lift(customers, read, "ai_leave_any", cutoffs[0], window, cfg["run"]["seed"]))
    tables["note_reasons"] = warning.note_reasons(customers, read, codebook)
    tables["category_vs_intent"] = warning.category_vs_intent(read, codebook)
    tables["lead_times"] = warning.lead_times(customers, read)

    # G. campaigns
    held = campaigns.with_customers(campaigns.held_back_rows(contacts, camps), customers, ctx, "held-back rows to customers")
    tables["holdout_balance"] = campaigns.holdout_balance(held)
    lift = campaigns.campaign_lift(held, cfg)
    tables["campaign_lift"] = lift
    tables["campaign_halves"] = campaigns.campaign_halves(held, cfg)
    tables["campaign_money"] = campaigns.campaign_money(held, camps, cfg)
    tables["contact_harm"] = campaigns.contact_harm(held, cfg)
    joined = campaigns.with_customers(contacts, customers, ctx, "contacts to customers")
    tables["targeting_waste"] = campaigns.targeting_waste(joined, camps, cfg)
    tables["late_credit"] = campaigns.late_credit(contacts, camps)

    # H. room to earn
    call_fit = call_fit_of(ctx)
    tables["room_to_earn"] = earn.room_to_earn(customers, read, lift, camps, contacts, cfg, call_fit)

    # I. acquisition
    all_pool = lift[(lift["pool_kind"] == "all") & (lift["pool"] == "all held-back campaigns")].iloc[0]
    tables["acquisition_channels"] = acquisition.acquisition_channels(camps, cfg, float(all_pool["caused_share_pct"]))
    tables["acquisition_trend"] = acquisition.acquisition_trend(camps, cfg)
    tables["new_line_mix"] = acquisition.new_line_mix(joined, cfg)
    tables["winback"] = acquisition.winback(camps, lift)

    # J. checks
    tables["label_status"] = ctx.tables["notes.label_status"]
    tables["label_agreement"] = ctx.tables["notes.agreement"]
    context = {"shuffles": shuffles, "ai_hash_before": ai_before, "ai_hash_after": _ai_hash(ctx), "contacts": contacts,
               "flag_inputs": {name: spec[1] for name, spec in warning.FLAGS.items()}, "leaky": warning.LEAKY,
               "queue": ctx.tables["notes.review_queue"], "late": tables["late_credit"]}
    checks = run_checks({k: v for k, v in tables.items()}, context)
    tables["checks"] = checks
    for _, row in checks[checks["status"] == "fail"].iterrows():
        ctx.logger.warning("Warning: check failed: %s (%s): %d rows, for example %s", row["check"], row["table"],
                           row["rows_flagged"], row["example_keys"])

    # write tables
    for name, df in tables.items():
        if name in ("label_status", "label_agreement"):
            continue
        ctx.tables["analysis." + name] = df
        ctx.write_table(name, df, sort_by=SORT_KEYS[name])

    # K. charts, L. summary and headline numbers
    write_charts(ctx, tables, customers, read, labels_exist)
    ctx.write_markdown("findings_summary", build_summary(tables, {"ratio": ratio, "queue_size": int(len(ctx.tables["notes.review_queue"]))}))
    add_headline_numbers(ctx, tables, camps, labels_exist)
    ctx.logger.info("Analysis: %d tables, %d checks (%d fail)", len(tables), len(checks), int((checks["status"] == "fail").sum()))
    return {"rows_in": len(customers) + len(notes) + len(camps) + len(contacts), "rows_out": sum(len(df) for df in tables.values())}


def _fmt_n(n) -> str:
    return "{:,}".format(int(n))


def _money_m(value) -> str:
    """NT$ in millions with the sign spelled out: 'minus NT$2.4M'."""
    value = float(value) / 1_000_000.0
    return ("minus NT$%.1fM" % -value) if value < 0 else "NT$%.1fM" % value


def write_charts(ctx, tables: dict, customers, read, labels_exist: bool) -> None:
    seg = tables["segments"].set_index("segment_id")
    base_tab = tables["base_by_plan"].set_index("plan")
    plans = list(rules.PLAN_TYPES)
    values = [int(base_tab.loc[p, "active_sample"]) for p in plans]
    postpaid = int(seg.loc["S02", "customers_sample"])
    total = int(seg.loc["S01", "customers_sample"])
    fig = bar_chart(plans, values, title="%s of %s active customers are postpaid (%.0f%%); the pilot targets them"
                    % (_fmt_n(postpaid), _fmt_n(total), 100.0 * postpaid / total),
                    unit="active customers on 1 Jul 2026 (sample; x130 at scale)",
                    footnote=SOURCE_FOOT["customers"] + "; %s active customers in the 1-in-130 sample." % _fmt_n(total),
                    accent=[p in ("postpaid_basic", "postpaid_premium") for p in plans])
    ctx.write_png("chart_base_by_plan", fig)

    monthly = tables["monthly_churn"]
    months = sorted(monthly["month"].unique().tolist())
    series, bands = {}, {}
    for group in ("postpaid", "prepaid"):
        sub = monthly[monthly["plan_group"] == group].set_index("month").reindex(months)
        series[group] = sub["rate_pct"].tolist()
        bands[group] = (sub["low_pct"].tolist(), sub["high_pct"].tolist())
    post = monthly[monthly["plan_group"] == "postpaid"].set_index("month")
    fig = line_chart(months, series, title="Postpaid churn stayed between %.2f%% and %.2f%% a month; February's dip is partly the 28-day month (%.2f%% per 30 days)"
                     % (post["rate_pct"].min(), post["rate_pct"].max(), post.loc["2026-02", "rate_per_30_days_pct"]),
                     unit="customers who left in the month, % of those at risk (95% band)",
                     footnote=SOURCE_FOOT["customers"] + "; Jan to Jun 2026; %s to %s postpaid at risk a month." % (_fmt_n(post["at_risk"].min()), _fmt_n(post["at_risk"].max())),
                     bands=bands, marks=["2026-02"])
    ctx.write_png("chart_monthly_churn", fig)

    tenure = tables["tenure_time_honest"]
    t_post = tenure[tenure["plan_group"] == "postpaid"]
    drivers = tables["churn_drivers"]
    tiers = drivers[(drivers["driver"] == "device_tier") & (drivers["level"].isin(rules.DEVICE_TIERS))].set_index("level").reindex(rules.DEVICE_TIERS)
    labels = ["%s\n(n=%s)" % (b, _fmt_n(n)) for b, n in zip(t_post["tenure_band"], t_post["customers"])] + \
             ["%s phone\n(n=%s)" % (t, _fmt_n(n)) for t, n in zip(tiers.index, tiers["customers"])]
    values = t_post["rate_pct"].tolist() + tiers["rate_pct"].tolist()
    low_tier = float(tiers.loc["low", "rate_pct"])
    first_year = float(t_post.iloc[0]["rate_pct"])
    fig = bar_chart(labels, values, title="Postpaid churn: %.1f%% in the first year (tenure at 1 Jan) and %.1f%% with a low-tier phone, against about %.0f%% for the rest"
                    % (first_year, low_tier, float(tiers.loc[["mid", "high", "flagship"], "rate_pct"].mean())),
                    unit="churn Jan to Jun 2026, % of customers",
                    footnote=SOURCE_FOOT["customers"] + "; postpaid; tenure bands among customers active on 1 Jan (known at the time); "
                             "phone tier is the latest value (association).",
                    accent=[i == 0 or lab.startswith("low") for i, lab in enumerate(labels)], figsize=(12, 6))
    ctx.write_png("chart_churn_drivers", fig)

    cut = tables["cutoff_tests"]
    ready = cut[cut["status"] == "ready"]
    cutoffs = sorted(cut["cutoff"].unique().tolist())
    shown_flags = [f for f in CHART_FLAGS if f in set(ready["flag"])]
    series = {}
    for flag in shown_flags:
        sub = ready[ready["flag"] == flag].set_index("cutoff").reindex(cutoffs)
        series[flag] = sub["lift"].tolist()
    any_t = ready[ready["flag"] == "any_ticket"].set_index("cutoff")
    if "ai_leave_any" in series:
        ai = ready[ready["flag"] == "ai_leave_any"].set_index("cutoff")
        title = ("An AI-read leave signal before the cutoff lifts 60-day churn %.0fx at 1 Jan and %.0fx at 1 May; any ticket %.1fx to %.1fx"
                 % (ai.loc[cutoffs[0], "lift"], ai.loc[cutoffs[-1], "lift"], any_t.loc[cutoffs[0], "lift"], any_t.loc[cutoffs[-1], "lift"]))
        labelled = ["ai_leave_any", "any_ticket"]
    else:
        title = ("A support ticket before the cutoff lifts 60-day churn %.1fx at 1 Jan and %.1fx at 1 May; the pattern holds at every cutoff"
                 % (any_t.loc[cutoffs[0], "lift"], any_t.loc[cutoffs[-1], "lift"]))
        labelled = ["any_ticket"]
    fig = line_chart(cutoffs, series, title=title, unit="lift = churn of flagged customers / churn of the cohort (60-day window)",
                     footnote=SOURCE_FOOT["notes"] + "; cohorts of %s to %s customers active at each cutoff; flags from data dated before the cutoff only."
                     % (_fmt_n(cut["cohort_n"].min()), _fmt_n(cut["cohort_n"].max())), figsize=(11, 6), label_series=labelled)
    ctx.write_png("chart_cutoff_tests", fig)

    money = tables["campaign_money"]
    by_obj = money[money["group_kind"] == "objective"].set_index("group")
    objectives = by_obj.index.tolist()
    total_row = money[money["group_kind"] == "total"].iloc[0]
    million = 1_000_000.0
    fig = grouped_bar_chart(objectives, {"credited": (by_obj["credited_profit_6m_twd"] / million).round(2).tolist(),
                                         "caused": (by_obj["caused_profit_6m_twd"] / million).round(2).tolist()},
                            title="Credited, the %d held-back campaigns made NT$%.1fM of six-month profit; measured against the held-back groups, %s"
                            % (int(total_row["campaigns"]), total_row["credited_profit_6m_twd"] / million, _money_m(total_row["caused_profit_6m_twd"])),
                            unit="six-month profit at the 60% margin, NT$ million (whole base)",
                            footnote=SOURCE_FOOT["contacts"] + " and campaigns.csv; caused = (treated minus held-back rate) x sent x revenue per conversion.",
                            accent_names=("caused",))
    ctx.write_png("chart_credited_vs_caused", fig)

    lift = tables["campaign_lift"]
    all_pool = lift[(lift["pool_kind"] == "all") & (lift["pool"] == "all held-back campaigns")].iloc[0]
    offers = lift[lift["pool_kind"] == "offer"].set_index("pool")
    shown = offers[offers["rows_held"] >= MIN_HELD_ROWS_FOR_CHART]
    left_out = offers[offers["rows_held"] < MIN_HELD_ROWS_FOR_CHART].index.tolist()
    clear = [p for p in shown.index if not bool(shown.loc[p, "within_noise"])]
    fig = grouped_bar_chart(shown.index.tolist(), {"lift": shown["lift_points"].tolist()},
                            title="Pooled over all offers, contact lifts conversion by %.2f points (95%% range %.2f to %.2f); %s"
                            % (all_pool["lift_points"], all_pool["range_low"], all_pool["range_high"],
                               ("only %s is clearly above zero" % " and ".join(clear)) if clear else "no single offer is clearly above zero"),
                            unit="treated minus held-back conversion, percentage points (95% range)",
                            footnote=SOURCE_FOOT["contacts"] + "; %s treated, %s held back; left out (under %s held-back rows): %s."
                            % (_fmt_n(all_pool["rows_treated"]), _fmt_n(all_pool["rows_held"]), _fmt_n(MIN_HELD_ROWS_FOR_CHART), ", ".join(left_out) or "none"),
                            errors={"lift": (shown["range_low"].tolist(), shown["range_high"].tolist())}, ref_line=(0.0, "no effect"))
    ctx.write_png("chart_lift_by_offer", fig)

    waste = tables["targeting_waste"]
    pu = waste[waste["pool"] == "Plan upgrade"].set_index("measure")
    plan_rows = ["reached %s customers" % p for p in rules.PLAN_TYPES]
    could_not = pu.loc["reached customers who could not upgrade from basic"]
    fig = bar_chart([p.replace("reached ", "").replace(" customers", "") for p in plan_rows], pu.loc[plan_rows, "rows_flagged"].tolist(),
                    title="%.0f%% of plan-upgrade messages went to customers who could not upgrade from basic" % could_not["share_pct"],
                    unit="treated contact rows, customer in file (latest plan)",
                    footnote=SOURCE_FOOT["contacts"][8:].replace("campaign contacts with a random held-back group", "Source: owned Plan upgrade contacts")
                    + "; %s treated rows in the customer file, %s more with no customer record." % (_fmt_n(could_not["treated_rows_in_file"]), _fmt_n(could_not["rows_no_customer_record"])),
                    accent=[p == "reached postpaid_basic customers" for p in plan_rows])
    ctx.write_png("chart_reach_vs_eligible", fig)

    acq = tables["acquisition_channels"].set_index("channel")
    channels = list(rules.PAID_CHANNELS)
    paid = acq.loc["all paid"]
    fig = grouped_bar_chart(channels, {"ROAS": acq.loc[channels, "roas"].tolist()},
                            title="Paid acquisition returns %.2f credited revenue per NT$ against a break-even of %.2f; only %s pays back"
                            % (paid["roas"], paid["break_even_roas"], acq.loc[channels, "roas"].idxmax()),
                            unit="credited revenue / spend (campaign tool, no control group)",
                            footnote=SOURCE_FOOT["campaigns"] + "; %d paid campaigns Jul 2024 to Jun 2026, NT$%s spent." % (int(paid["campaigns"]), _fmt_n(paid["spend_twd"])),
                            ref_line=(float(paid["break_even_roas"]), "break-even at the 60% margin"))
    ctx.write_png("chart_paid_channels", fig)

    trend = tables["acquisition_trend"]
    monthly_all = trend[(trend["kind"] == "month") & (trend["channel"] == "all paid")].sort_values("period")
    recent = monthly_all[monthly_all["period"] >= "2025-07"]
    immature = recent[~recent["mature"].astype(bool)]
    fig = bar_chart(recent["period"].tolist(), [int(round(v)) for v in recent["cost_per_line_twd"].tolist()],
                    title="Paid cost per new line ran NT$%s to NT$%s a month from Jul 2025; %s (in blue) have unfinished tracking windows"
                    % (_fmt_n(recent[recent["mature"].astype(bool)]["cost_per_line_twd"].min()), _fmt_n(recent[recent["mature"].astype(bool)]["cost_per_line_twd"].max()),
                       " and ".join(immature["period"].tolist()) if len(immature) else "no months"),
                    unit="spend / credited new lines, NT$ (all paid channels)",
                    footnote=SOURCE_FOOT["campaigns"] + "; %d paid campaigns Jul 2025 to Jun 2026." % int(recent["campaigns"].sum()),
                    accent=(~recent["mature"].astype(bool)).tolist(), figsize=(11, 5.5))
    ctx.write_png("chart_paid_trend", fig)

    if labels_exist:
        reasons = tables["note_reasons"]
        rs = reasons[(reasons["kind"] == "reason") & (reasons["customers"] > 0)].sort_values("rate_pct", ascending=False)
        if len(rs):
            labels = ["%s (n=%s)" % (v, _fmt_n(n)) for v, n in zip(rs["value"], rs["customers"])]
            top = rs.iloc[0]
            fig = bar_chart(labels, rs["rate_pct"].tolist(), title="Among customers who contacted support, notes about %s go with %.0f%% six-month churn"
                            % (top["value"], top["rate_pct"]), unit="churn Jan to Jun 2026, % of customers with such a note (in-sample)",
                            footnote=SOURCE_FOOT["notes"] + "; customers with a labelled note; association, not known at the time.", horizontal=True,
                            accent=[v in ("price_value", "competitor") for v in rs["value"]], figsize=(10, 7), left_margin=0.3)
            ctx.write_png("chart_note_reasons", fig)
        days = warning.lead_days(customers, read)
        if len(days):
            edges = [(0, 7), (8, 14), (15, 30), (31, 60), (61, 90), (91, 180), (181, 400)]
            labels = ["%d-%d" % e for e in edges]
            counts = [int(((days >= lo) & (days <= hi)).sum()) for lo, hi in edges]
            fig = bar_chart(labels, counts, title="Leavers with a leave note gave a median %.0f days of warning; %.0f%% left within 30 days"
                            % (days.median(), 100.0 * (days <= 30).mean()), unit="leavers (days from the first leave note to leaving)",
                            footnote=SOURCE_FOOT["notes"] + "; %s leavers with a labelled leave note before leaving." % _fmt_n(len(days)))
            ctx.write_png("chart_lead_times", fig)


def add_headline_numbers(ctx, tables: dict, camps, labels_exist: bool) -> None:
    add = ctx.headline.add
    seg = tables["segments"].set_index("segment_id")
    for sid in ("S02", "S07", "S08", "S09", "S10", "S11", "S12"):
        add("segments.%s_customers" % sid, int(seg.loc[sid, "customers_sample"]), "customers", STAGE, "%s: %s (sample)" % (sid, seg.loc[sid, "name"]))
    if labels_exist:
        for sid in ("S14", "S15"):
            add("segments.%s_customers" % sid, int(seg.loc[sid, "customers_sample"]), "customers", STAGE, "%s: %s (sample)" % (sid, seg.loc[sid, "name"]))
    monthly = tables["monthly_churn"]
    post = monthly[monthly["plan_group"] == "postpaid"].set_index("month")
    add("churn.postpaid_feb_per_30_days_pct", float(post.loc["2026-02", "rate_per_30_days_pct"]), "percent", STAGE,
        "February postpaid churn scaled to 30 days", tolerance={"type": "abs", "value": 0.001})
    cut = tables["cutoff_tests"].set_index(["cutoff", "flag"])
    first = sorted(tables["cutoff_tests"]["cutoff"].unique())[0]
    last = sorted(tables["cutoff_tests"]["cutoff"].unique())[-1]
    add("warning.any_ticket_lift_first_cutoff", float(cut.loc[(first, "any_ticket"), "lift"]), "ratio", STAGE,
        "Lift of 60-day churn for customers with any ticket before %s" % first, tolerance={"type": "abs", "value": 0.005})
    add("warning.any_ticket_lift_last_cutoff", float(cut.loc[(last, "any_ticket"), "lift"]), "ratio", STAGE,
        "Lift of 60-day churn for customers with any ticket before %s" % last, tolerance={"type": "abs", "value": 0.005})
    add("warning.any_ticket_recall_first_cutoff_pct", float(cut.loc[(first, "any_ticket"), "recall_pct"]), "percent", STAGE,
        "Share of 60-day leavers after %s who had a ticket before it" % first, tolerance={"type": "abs", "value": 0.005})
    if labels_exist and cut.loc[(first, "ai_leave_any"), "status"] == "ready":
        add("warning.ai_leave_any_lift_first_cutoff", float(cut.loc[(first, "ai_leave_any"), "lift"]), "ratio", STAGE,
            "Lift of 60-day churn for customers with an AI-read leave signal before %s" % first, tolerance={"type": "abs", "value": 0.005})
        add("warning.ai_leave_any_recall_first_cutoff_pct", float(cut.loc[(first, "ai_leave_any"), "recall_pct"]), "percent", STAGE,
            "Share of 60-day leavers after %s who had a leave signal before it" % first, tolerance={"type": "abs", "value": 0.005})
    lift = tables["campaign_lift"].set_index(["pool_kind", "pool"])
    all_pool = lift.loc[("all", "all held-back campaigns")]
    add("campaigns.pooled_lift_points", float(all_pool["lift_points"]), "percentage points", STAGE, "Treated minus held-back conversion, all held-back campaigns",
        tolerance={"type": "abs", "value": 0.0001})
    add("campaigns.caused_share_pct", float(all_pool["caused_share_pct"]), "percent", STAGE, "Share of credited conversions that were caused (pooled)",
        tolerance={"type": "abs", "value": 0.01})
    add("campaigns.plan_upgrade_eligible_lift_points", float(lift.loc[("eligible", "Plan upgrade among eligible customers"), "lift_points"]), "percentage points",
        STAGE, "Plan upgrade lift among eligible customers", tolerance={"type": "abs", "value": 0.0001})
    money = tables["campaign_money"].set_index(["group_kind", "group"]).loc[("total", "all held-back campaigns")]
    add("campaigns.credited_profit_6m_twd", int(money["credited_profit_6m_twd"]), "NT$", STAGE, "Credited six-month profit of the held-back campaigns")
    add("campaigns.caused_profit_6m_twd", int(money["caused_profit_6m_twd"]), "NT$", STAGE, "Caused six-month profit of the held-back campaigns")
    add("campaigns.roaming_spend_twd", int(camps.loc[camps["objective"] == "roaming", "spend_twd"].sum()), "NT$", STAGE, "Spend on all roaming campaigns")
    harm = tables["contact_harm"].set_index(["objective", "group"])
    add("campaigns.harm_treated_90d_pct", float(harm.loc[("all", "treatment"), "rate_pct"]), "percent", STAGE, "Churn within 90 days of a Jan to Apr 2026 contact, treated",
        tolerance={"type": "abs", "value": 0.005})
    add("campaigns.harm_held_back_90d_pct", float(harm.loc[("all", "holdout"), "rate_pct"]), "percent", STAGE, "Churn within 90 days, held back",
        tolerance={"type": "abs", "value": 0.005})
    acq = tables["acquisition_channels"].set_index("channel").loc["all paid"]
    add("acquisition.paid_roas", float(acq["roas"]), "ratio", STAGE, "Credited revenue per NT$ of paid spend", tolerance={"type": "abs", "value": 0.0001})
    add("acquisition.paid_cost_per_line_twd", float(acq["cost_per_line_twd"]), "NT$", STAGE, "Paid spend per credited new line", tolerance={"type": "abs", "value": 0.005})
    add("acquisition.campaigns_paying_back", int(acq["campaigns_paying_back"]), "campaigns", STAGE, "Paid campaigns whose six-month margin covers their spend")
    add("winback.roas", float(tables["winback"].set_index("channel").loc["all win-back", "roas"]), "ratio", STAGE, "Credited win-back revenue per NT$",
        tolerance={"type": "abs", "value": 0.0001})
    shares = earn.call_shares(camps, ctx.tables["clean.contacts"])
    costs = earn.send_costs(camps, ctx.tables["clean.contacts"], ctx.config, call_fit_of(ctx))
    add("calls.conversation_share_past_pct", float(100.0 * shares["conversation_share_past"]), "percent", STAGE,
        "Conversations (clicks) per number dialled, pooled over the Outbound Call campaigns", tolerance={"type": "abs", "value": 0.005})
    add("calls.answered_share_pct", float(100.0 * shares["answered_share"]), "percent", STAGE,
        "Calls that connected (delivered) on treated Outbound Call contact rows", tolerance={"type": "abs", "value": 0.005})
    add("calls.cost_past_twd", float(costs[earn.economics.CALL_PAST]), "NT$", STAGE,
        "Cost per dialled customer at the past conversation share (per dial + per conversation x conversation share)", tolerance={"type": "abs", "value": 0.005})
    add("calls.cost_if_answered_converses_twd", float(costs[earn.economics.CALL_ANSWERED]), "NT$", STAGE,
        "Cost per dialled customer if every answered call becomes a conversation", tolerance={"type": "abs", "value": 0.005})
    room = tables["room_to_earn"].set_index("offer")
    add("earn.plan_upgrade_break_even_lift_sms_points", float(room.loc["Plan upgrade", "break_even_lift_SMS"]), "percentage points", STAGE,
        "Plan upgrade break-even lift by SMS: (send cost + treated rate x offer cost) / (margin x earns)", tolerance={"type": "abs", "value": 0.0005})
    add("earn.roaming_later_passes_per_taker", float(room.loc["Roaming pass", "later_passes_needed_per_taker"]), "passes", STAGE,
        "Later passes a Roaming pass taker must buy inside the credit to repay the free first pass", tolerance={"type": "abs", "value": 0.005})
    checks = tables["checks"]
    add("checks.part3_fail", int((checks["status"] == "fail").sum()), "checks", STAGE, "Part 3 checks with status fail (expected 0)")
