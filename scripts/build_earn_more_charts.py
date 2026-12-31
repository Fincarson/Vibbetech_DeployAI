#!/usr/bin/env python3
"""Export aggregate-only report figures for Room To Earn More.

Inputs are private, already-cleaned case files and the v7 audit exports.
No customer IDs, note excerpts, credentials or raw records are exported.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", "/tmp/formosa-earn-more-matplotlib")
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

BLUE, ORANGE, INK = "#2179B2", "#FF7F0E", "#242A2D"


def configure():
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 11,
        "text.color": INK, "axes.labelcolor": INK,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.edgecolor": "#92999D", "svg.fonttype": "none",
        "figure.facecolor": "white", "savefig.facecolor": "white",
        "text.parse_math": False,
    })


def figure(title, subtitle, rows, xlabel, xlim, money=False):
    fig, ax = plt.subplots(figsize=(10.8, 6.3))
    fig.subplots_adjust(left=.245, right=.965, top=.80, bottom=.245)
    fig.text(.50, .955, title, ha="center", va="top", weight="bold", size=16)
    fig.text(.50, .900, subtitle, ha="center", va="top", size=10.5, color="#51595E")
    ax.set_yticks(np.arange(len(rows)), rows)
    ax.invert_yaxis()
    ax.set_xlim(*xlim)
    ax.set_xlabel(xlabel, labelpad=11, size=10.5)
    ax.tick_params(axis="y", length=0, pad=10)
    ax.tick_params(axis="x", colors="#51595E", labelsize=10)
    ax.xaxis.grid(True, color="#E9ECEE", linewidth=.8)
    ax.set_axisbelow(True)
    if money:
        from matplotlib.ticker import FuncFormatter
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    return fig, ax


def pairs(ax, first, second, first_labels, second_labels):
    y = np.arange(len(first))
    width = .31
    for vals, offset, color, labels in [
        (first, -width/2, BLUE, first_labels),
        (second, width/2, ORANGE, second_labels),
    ]:
        bars = ax.barh(y + offset, vals, height=width, color=color)
        pad = (ax.get_xlim()[1] - ax.get_xlim()[0]) * .011
        for bar, value, label in zip(bars, vals, labels):
            ax.text(value + (pad if value >= 0 else -pad),
                    bar.get_y() + bar.get_height()/2, label,
                    ha="left" if value >= 0 else "right", va="center", size=10)


def finish(fig, ax, out, name, table, legend, footer):
    from matplotlib.patches import Patch
    fig.legend(handles=[Patch(color=color, label=label) for color, label in zip([BLUE, ORANGE], legend)],
              frameon=False, loc="lower center", bbox_to_anchor=(.55, .105),
              ncol=2, fontsize=10)
    fig.text(.03, .035, footer, size=9.2, va="bottom", color="#51595E", linespacing=1.5)
    fig.savefig(out / f"{name}.png", dpi=300)
    fig.savefig(out / f"{name}.svg")
    plt.close(fig)
    table.to_csv(out / f"{name}.csv", index=False)


def build(clean: Path, audit_dir: Path, out: Path):
    configure()
    out.mkdir(parents=True, exist_ok=True)
    paths = [clean / "subscribers.csv", audit_dir / "upsell_candidates.csv",
             audit_dir / "campaign_incrementality_audit.csv", clean / "campaigns.csv"]
    customers, upsell, audit, campaigns = [pd.read_csv(p) for p in paths]
    if customers.sub_id.duplicated().any() or audit.campaign_id.duplicated().any():
        raise ValueError("Customer and campaign audit keys must be unique.")

    # Latest values are suitable for current audience description, never for
    # estimating what an earlier campaign knew about a customer.
    active = customers[customers.churn_flag.eq(0) & customers.plan_type.isin(
        ["postpaid_basic", "postpaid_premium"])].copy()
    active["device_tier"] = active.device_tier.fillna("Unknown")
    mix = pd.crosstab(active.device_tier, active.plan_type).reindex(
        ["flagship", "high", "mid", "low", "Unknown"], fill_value=0)
    mix = mix.rename(columns={"postpaid_basic": "basic_lines", "postpaid_premium": "premium_lines"})
    mix["total_postpaid_lines"] = mix.basic_lines + mix.premium_lines
    mix["basic_pct"] = 100 * mix.basic_lines / mix.total_postpaid_lines
    mix["premium_pct"] = 100 * mix.premium_lines / mix.total_postpaid_lines
    assert int(mix.total_postpaid_lines.sum()) == len(active)
    assert np.allclose(mix.basic_pct + mix.premium_pct, 100)
    mix = mix.rename_axis("device_tier").reset_index()
    labels = ["Flagship phone", "High tier phone", "Mid tier phone", "Low tier phone", "Phone tier unknown"]
    fig, ax = figure("Upgrade headroom exists across phone tiers",
                      f"Latest active postpaid sample | {len(active):,} customer lines | 1 July 2026",
                      labels, "Share of active postpaid customer lines within each phone tier (%)", (0, 100))
    pairs(ax, mix.basic_pct, mix.premium_pct,
          [f"{v:.1f}% (n={n:,})" for v,n in zip(mix.basic_pct, mix.basic_lines)],
          [f"{v:.1f}% (n={n:,})" for v,n in zip(mix.premium_pct, mix.premium_lines)])
    finish(fig, ax, out, "01_upgrade_headroom", mix, ["Basic plan", "Premium plan"],
           "Each row totals 100%; n = active customer lines on that plan. Latest plans and phone tiers only.\n"
           "Phone price tier does not establish upgrade intent, affordability or expected conversion. Synthetic case data.")

    # Strict, documented randomized holdouts with complete 30-day windows and
    # campaign-level QA. Descriptive arm pools can repeat a line across campaigns.
    strict = audit[audit.incrementality_status.eq("CASE_DOCUMENTED_HOLDOUT") &
                   audit.offer.isin(["Plan upgrade", "Data add-on", "Roaming pass"])].copy()
    if strict.empty:
        raise ValueError("No audited growth campaigns available.")
    response = strict.groupby("offer").agg(
        campaigns=("campaign_id", "size"),
        treatment_n=("treatment_assigned_n", "sum"),
        treatment_conversions=("treatment_conversions", "sum"),
        holdout_n=("control_assigned_n", "sum"),
        holdout_conversions=("control_conversions", "sum"),
    ).reindex(["Plan upgrade", "Data add-on", "Roaming pass"]).reset_index()
    if response.isna().any().any():
        raise ValueError("Each requested offer needs audited treatment and holdout observations.")
    for group in ["treatment", "holdout"]:
        assert (response[f"{group}_n"] > 0).all()
        assert response[f"{group}_conversions"].between(0, response[f"{group}_n"]).all()
        response[f"{group}_rate_pct"] = 100 * response[f"{group}_conversions"] / response[f"{group}_n"]
    response["descriptive_gap_pp"] = response.treatment_rate_pct - response.holdout_rate_pct
    period = strict[["campaign_id"]].merge(campaigns[["campaign_id", "month"]], validate="one_to_one")
    fig, ax = figure("Growth offers need a held-back comparison",
                      f"{int(response.campaigns.sum())} audited campaigns | {period.month.min()} to {period.month.max()} | completed 30-day windows",
                      [f"{r.offer}\n({r.campaigns} campaigns)" for r in response.itertuples()],
                      "Observed conversions per 100 assigned campaign-contact rows (%)", (0, .58))
    pairs(ax, response.treatment_rate_pct, response.holdout_rate_pct,
          [f"{v:.2f}% (n={n:,})" for v,n in zip(response.treatment_rate_pct, response.treatment_n)],
          [f"{v:.2f}% (n={n:,})" for v,n in zip(response.holdout_rate_pct, response.holdout_n)])
    finish(fig, ax, out, "02_observed_offer_response", response, ["Sent campaign", "Randomly held back"],
           "n = assigned campaign-contact rows, including non-deliveries. Customers can recur across campaigns.\n"
           "Descriptive pooled rates; campaign mix can affect the gap. Sparse outcomes do not establish incremental profit.")

    # Fact-sheet planning arithmetic. Discount/offer costs stay separate from
    # finance's six-month service revenue credit, then contact/creative costs follow.
    economics = pd.DataFrame([
        {"scenario": "Basic to premium", "revenue_credit_twd": (950-551)*6, "offer_cost_twd":400},
        {"scenario": "Data add-on", "revenue_credit_twd":149*4, "offer_cost_twd":298},
        {"scenario": "Roaming: 1 paid repeat", "revenue_credit_twd":499, "offer_cost_twd":499},
        {"scenario": "Roaming: 2 paid repeats", "revenue_credit_twd":499*2, "offer_cost_twd":499},
    ])
    economics["margin"] = .60
    economics["service_contribution_twd"] = economics.revenue_credit_twd * economics.margin
    economics["after_offer_twd"] = economics.service_contribution_twd - economics.offer_cost_twd
    assert np.allclose(economics.after_offer_twd, [1036.4, 59.6, -199.6, 99.8])
    fig, ax = figure("Plan upgrades leave more room to cover campaign costs",
                      "Planning scenarios per taker | 60% service margin | contact and creative costs still to deduct",
                      ["Basic to premium\n6 paid months", "Data add-on\n4 paid months", "Roaming pass\n1 later paid pass", "Roaming pass\n2 later paid passes"],
                      "NT$ per offer taker over the six-month finance window", (-550, 1900), money=True)
    ax.axvline(0, color="#92999D", linewidth=.9)
    pairs(ax, economics.service_contribution_twd, economics.after_offer_twd,
          [f"NT${v:,.2f}" for v in economics.service_contribution_twd],
          [f"{'−' if v < 0 else ''}NT${abs(v):,.2f}" for v in economics.after_offer_twd])
    finish(fig, ax, out, "03_offer_economics", economics,
           ["Service contribution before offer cost", "After offer cost"],
           "Assumes no cancellation during paid months. Upgrade scenario uses the difference between average plan bills.\n"
           "First roaming pass is free. These are scenarios per taker, not measured incremental profit or rollout forecasts.")

    eligible = upsell[upsell.eligible_plan_upgrade.eq(True)]
    care = int(eligible.needs_service_resolution_first.eq(True).sum())
    pool = len(eligible) - care
    basic_total = int(active.plan_type.eq("postpaid_basic").sum())
    assert len(eligible) == basic_total
    assert pool >= 0
    summary = {
        "active_postpaid_lines": len(active), "basic_lines":basic_total,
        "care_first_lines":care, "remaining_for_upgrade_review":pool,
        "accepted_growth_campaigns":int(response.campaigns.sum()),
        "input_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
    }
    (out / "reproduction_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    copy = f'''# Room To Earn More: charts and report text

Use the PNG files in the report. SVG files retain editable vectors and text. CSV files contain only the aggregate values plotted. All figures describe the synthetic hackathon case.

## Recommended direction

Test the approved basic-to-premium upgrade with customers who have a relevant need, after resolving service issues. Its planning contribution per taker is stronger than the data add-on, but the historical conversion evidence is sparse. A randomized pilot must establish whether the offer creates enough additional purchases to cover the full campaign cost.

## 1. Current upgrade headroom

Insert 01_upgrade_headroom.png.

There are {basic_total:,} active basic-plan customer lines out of {len(active):,} active postpaid lines ({100*basic_total/len(active):.1f}%). Basic plans represent roughly 58% to 61% of the lines within every known phone tier. This indicates that upgrade headroom is broad. Phone price alone provides little separation and does not show that a customer wants, can afford or will buy an upgrade. After routing {care:,} basic lines to care first, {pool:,} remain for offer review. Current consent, eligibility and customer need must still be checked before a send.

Caption: Latest plan mix within each phone tier among active postpaid customer lines on 1 July 2026. Each pair totals 100%; n is the customer-line count in that plan and tier. Source: cleaned subscribers.csv. Latest attributes describe the current audience and are not historical predictors. These are sample counts, not whole-base totals.

## 2. What the historical offers actually show

Insert 02_observed_offer_response.png.

Across {int(response.campaigns.sum())} growth campaigns that pass the v7 documented-holdout audit, observed response is low in both arms. The descriptive treatment-minus-holdout gaps are approximately +{response.iloc[0].descriptive_gap_pp:.2f} percentage points for Plan upgrade, +{response.iloc[1].descriptive_gap_pp:.2f} for Data add-on and +{response.iloc[2].descriptive_gap_pp:.2f} for Roaming pass. A campaign conversion is not automatically a conversion caused by the campaign. Use each campaign's randomized comparison for the incremental analysis, and keep uncertainty visible. The pooled bars alone cannot establish which offer produces the most incremental profit.

Caption: Observed 30-day conversion rates pooled by offer in accepted randomized-holdout campaigns. Blue is the assigned treatment group, orange is the assigned holdout group. n is campaign-contact rows, not unique customers, messages opened or whole-base sends. All assigned contacts are included. Customers can recur across campaigns, and different campaign mixes affect pooled comparisons. Source: v7 campaign_incrementality_audit.csv, CASE_DOCUMENTED_HOLDOUT rows, excluding win-back. Small differences and sparse outcomes need a prospective test.

## 3. Which offers have room to pay for marketing

Insert 03_offer_economics.png.

At the case's 60% service margin, the upgrade planning scenario leaves NT$1,036.40 per taker after the NT$400 offer cost. This assumes six paid months and uses the NT$399 difference between the case's average premium and basic bills, rather than a verified price change for an individual customer. The data add-on leaves NT$59.60 after its NT$298 offer cost because only months three to six generate revenue. A roaming taker with one later paid pass leaves a loss of NT$199.60 before contact costs; two later paid passes leave NT$99.80. Roaming therefore needs repeat paid use, while the data add-on needs especially low campaign costs. The upgrade is the strongest unit-economics hypothesis to test.

Caption: Scenario service contribution per offer taker, before and after the approved offer cost. These are illustrative paid-month or repeat-use scenarios within finance's six-month window. Contact, creative and other campaign costs still need to be deducted. A taker may have purchased without the campaign, so this is not incremental profit. Source: FACT_SHEET.md approved offers, average plan bills, revenue-credit rule and 60% margin. Offer cost is deducted once; it is not also subtracted from the service revenue credit.

### Calculation table

| Offer scenario | Service revenue credit | 60% service contribution | Offer cost | After offer cost |
| --- | ---: | ---: | ---: | ---: |
| Upgrade, six paid months | NT$2,394.00 | NT$1,436.40 | NT$400.00 | NT$1,036.40 |
| Data add-on, four paid months | NT$596.00 | NT$357.60 | NT$298.00 | NT$59.60 |
| Roaming, one later paid pass | NT$499.00 | NT$299.40 | NT$499.00 | -NT$199.60 |
| Roaming, two later paid passes | NT$998.00 | NT$598.80 | NT$499.00 | NT$99.80 |

## How to interpret all three together

The audience chart answers who could be reviewed now. The response chart describes what happened in earlier campaign arms. The economics chart shows what a taker could contribute under stated assumptions. Keep those units separate. Do not multiply the current audience by a pooled response gap and present the result as proven profit. Forecast scenarios need current reach and consent assumptions, paid-month or repeat-use assumptions, incremental conversion estimates and the full campaign cost.

## Reproduce

From the repository, using the notebook environment:

    work/notebook-venv/bin/python scripts/build_earn_more_charts.py --clean-dir work/formosa/clean --audit-dir work/formosa-notebook --output ../outputs/Formosa_Content_Pack/Room_To_Earn_More

The script checks primary keys, audience reconciliation, percentage totals, response denominators and offer arithmetic. Input hashes are in reproduction_summary.json. Customer-level records are never exported.
'''
    (out / "READ_ME_AND_COPY_TEXT.md").write_text(copy)
    concise = f'''Room To Earn More

Formosa has {basic_total:,} active basic-plan customer lines out of {len(active):,} active postpaid lines, representing {100*basic_total/len(active):.1f}% of the postpaid sample. Basic plans account for approximately 58% to 61% of active postpaid lines within every known phone tier. Upgrade headroom therefore exists across phone tiers, while phone price alone offers little separation and does not establish upgrade intent or affordability. Current screening flags {care:,} basic lines for care first, leaving {pool:,} for further offer review. This is a preliminary review pool. Current consent, eligibility and customer needs still require checks before contact.

Historical response provides a reason to test, rather than a basis for assuming success. Across {int(response.campaigns.sum())} growth campaigns passing the documented-holdout audit, pooled treatment-minus-holdout conversion gaps are approximately +0.15 percentage points for Plan upgrade, +0.21 for Data add-on and +0.04 for Roaming pass. Conversion counts are sparse, and customers can appear in multiple campaigns. These descriptive gaps do not establish the most profitable offer; incremental performance should be evaluated within each campaign's randomized comparison.

The upgrade has the strongest planning contribution per taker among the scenarios examined. Using the NT$399 difference between the case's average premium and basic bills, six paid months and a 60% service margin, it leaves NT$1,036.40 after the NT$400 offer cost. This is an assumption based on average bills, not a verified price increase for each customer. The data add-on leaves NT$59.60 after offer cost. Roaming leaves negative NT$199.60 with one later paid pass and positive NT$99.80 with two. Contact and creative costs still need to be deducted, and these amounts are not measured incremental profit.

We recommend testing the approved basic-to-premium upgrade with consenting basic-plan customers who have a relevant need, after resolving service issues. Compare assigned treatment and randomized holdout groups using incremental service contribution after all campaign costs. Keep the data add-on and roaming as targeted alternatives where customer need and expected paid use justify their costs.

Figure 1. Latest plan mix within each phone tier among active postpaid customer lines on 1 July 2026. Each pair totals 100%; n is the number of customer lines in that plan and tier. These are sample counts. Latest attributes describe the current audience and are not historical predictors.

Figure 2. Observed 30-day conversion rates pooled by offer across 42 audited growth campaigns. n is assigned campaign-contact rows, including non-deliveries, rather than unique customers. Customers can recur across campaigns. The pooled differences are descriptive and do not establish incremental profit.

Figure 3. Scenario contribution per offer taker before and after the approved offer cost. Upgrade calculations use average plan bills and six paid months; data add-on calculations use four paid months. Roaming scenarios specify later paid passes. Contact and creative costs remain to be deducted.

Source: cleaned subscribers.csv, v7 upsell_candidates.csv and campaign_incrementality_audit.csv, and the Formosa case fact sheet. All figures describe the synthetic hackathon case.
'''
    (out / "COPY_PASTE_REPORT_TEXT.md").write_text(concise)
    print(json.dumps({k:v for k,v in summary.items() if k != "input_sha256"}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clean-dir", required=True, type=Path)
    parser.add_argument("--audit-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    build(args.clean_dir, args.audit_dir, args.output)
