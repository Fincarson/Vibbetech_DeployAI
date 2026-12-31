#!/usr/bin/env python3
"""Build aggregate acquisition figures and report text from cleaned case files."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from build_earn_more_charts import configure, figure, pairs, finish

ORDER = ["Google Search", "Meta Ads", "LINE Ads", "Retail Promotion"]
MARGIN = .60


def summarize(frame):
    data = frame.groupby("channel").agg(
        campaigns=("campaign_id", "size"), spend_twd=("spend_twd", "sum"),
        conversions=("conversions", "sum"), revenue_twd=("revenue_twd", "sum"),
    ).reindex(ORDER)
    if data.isna().any().any() or (data[["spend_twd", "conversions", "revenue_twd"]] <= 0).any().any():
        raise ValueError("Every channel needs positive spend, conversions and revenue.")
    data["cpa_twd"] = data.spend_twd / data.conversions
    data["roas"] = data.revenue_twd / data.spend_twd
    data["service_contribution_per_line_twd"] = MARGIN * data.revenue_twd / data.conversions
    data["attributed_contribution_twd"] = MARGIN * data.revenue_twd - data.spend_twd
    data["break_even_incremental_revenue_share"] = data.spend_twd / (MARGIN * data.revenue_twd)
    return data.rename_axis("channel").reset_index()


def build(clean_dir, audit_dir, out):
    configure()
    out.mkdir(parents=True, exist_ok=True)
    source = clean_dir / "campaigns.csv"
    reference = audit_dir / "acquisition_channels.csv"
    campaigns = pd.read_csv(source)
    if campaigns.campaign_id.duplicated().any():
        raise ValueError("Campaign IDs are not unique.")
    acquired = campaigns[campaigns.objective.eq("acquire")].copy()
    assert acquired.channel_type.eq("paid").all()
    assert set(acquired.channel) == set(ORDER)
    assert acquired.month.str.fullmatch(r"\d{4}-\d{2}").all()
    assert acquired[["spend_twd", "revenue_twd", "conversions"]].notna().all().all()
    cost = acquired[["media_twd", "messaging_twd", "offer_twd", "creative_twd"]].fillna(0).sum(axis=1)
    assert np.allclose(cost, acquired.spend_twd)
    full = summarize(acquired)
    # Exclude June as a conservative check on incomplete tracking. Whole-base
    # campaign aggregates do not expose exact individual send/launch dates.
    earlier = summarize(acquired[acquired.month.lt("2026-06")])
    reference_data = pd.read_csv(reference).set_index("channel").reindex(ORDER)
    for field in ["campaigns", "spend_twd", "conversions", "revenue_twd"]:
        assert np.allclose(full[field], reference_data[field]), f"Notebook reconciliation failed: {field}"

    fig, ax = figure("Search has a narrow attributed contribution surplus",
                      "104 whole-base acquisition campaigns | July 2024 to June 2026 | six-month revenue credit",
                      [f"{r.channel}\nn={int(r.conversions):,} attributed lines" for r in full.itertuples()],
                      "NT$ per campaign-attributed new-line conversion", (0, 2350))
    pairs(ax, full.service_contribution_per_line_twd, full.cpa_twd,
          [f"NT${v:,.0f}" for v in full.service_contribution_per_line_twd],
          [f"NT${v:,.0f}" for v in full.cpa_twd])
    finish(fig, ax, out, "01_acquisition_unit_economics", full,
           ["60% of credited revenue / attributed line", "All-in cost / attributed line"],
           "n = campaign-attributed new-line conversions; not a deduplicated prospect population. June follow-up is incomplete.\n"
           "Whole-base campaign totals are not multiplied by 130. Credited revenue does not establish incremental revenue.")

    comparison = full[["channel", "campaigns", "roas"]].merge(
        earlier[["channel", "campaigns", "roas"]], on="channel", suffixes=("_all", "_through_may"), validate="one_to_one")
    fig, ax = figure("Results change when June campaigns are excluded",
                      "All recorded campaigns compared with earlier campaign months | outcomes recorded by 30 June 2026",
                      ORDER, "Attributed revenue / all-in campaign spend (ROAS, times)", (0, 2.65))
    ax.axvline(1 / MARGIN, color="#727A7E", linestyle="--", linewidth=1, zorder=1)
    ax.text(1/MARGIN + .025, 1.02, "1.67x break-even at 60% margin", transform=ax.get_xaxis_transform(),
            color="#51595E", fontsize=9.5, va="bottom")
    pairs(ax, comparison.roas_all, comparison.roas_through_may,
          [f"{v:.3f}x (n={int(n)})" for v,n in zip(comparison.roas_all, comparison.campaigns_all)],
          [f"{v:.3f}x (n={int(n)})" for v,n in zip(comparison.roas_through_may, comparison.campaigns_through_may)])
    for item in ax.texts[1:]:
        item.set_bbox(dict(facecolor="white", edgecolor="none", pad=1))
    finish(fig, ax, out, "02_june_tracking_sensitivity", comparison,
           ["All 104 campaigns, including June", "100 campaigns, June excluded"],
           "n = campaigns. Excluding June reduces incomplete-window risk; it does not reconstruct exact launch-date cohorts.\n"
           "The 1.67x threshold assumes all credited revenue is incremental. Earlier-month rates still do not prove payback.")

    search = full[full.channel.eq("Google Search")].iloc[0]
    spend = 1_000_000
    scenarios = pd.DataFrame({"incremental_revenue_share": [.70, .85, 1.00]})
    scenarios["assumed_spend_twd"] = spend
    scenarios["historical_search_roas"] = search.roas
    scenarios["assumed_incremental_revenue_twd"] = spend * search.roas * scenarios.incremental_revenue_share
    scenarios["incremental_service_contribution_twd"] = MARGIN * scenarios.assumed_incremental_revenue_twd
    scenarios["net_contribution_twd"] = scenarios.incremental_service_contribution_twd - spend
    fig, ax = figure("Search's apparent surplus depends on incrementality",
                      "Illustrative NT$1 million all-in spend | historical Search unit economics held constant",
                      ["70% incremental\nrevenue scenario", "85% incremental\nrevenue scenario", "100% incremental\nrevenue scenario"],
                      "NT$ thousands, within finance's six-month credit framework", (0, 1500))
    pairs(ax, scenarios.incremental_service_contribution_twd/1000,
          scenarios.assumed_spend_twd/1000,
          [f"NT${v/1000:,.1f}k" for v in scenarios.incremental_service_contribution_twd],
          [f"NT${v/1000:,.1f}k" for v in scenarios.assumed_spend_twd])
    finish(fig, ax, out, "03_search_incrementality_scenarios", scenarios,
           ["Incremental service contribution", "All-in campaign cost"],
           "Incremental revenue share is an assumption, not a measured conversion rate. No extra service fee is modeled.\n"
           "Linear spending scenario, not a proposed pilot budget or a forecast. Six-month credit does not measure cash payback timing.")

    cost_mix = acquired[["media_twd", "offer_twd", "creative_twd"]].sum().rename_axis("cost_type").reset_index(name="cost_twd")
    cost_mix["spend_share"] = cost_mix.cost_twd / full.spend_twd.sum()
    cost_mix.to_csv(out / "acquisition_cost_mix.csv", index=False)
    earlier.to_csv(out / "channel_economics_june_excluded.csv", index=False)
    table = full[["channel", "conversions", "cpa_twd", "roas"]].merge(
        earlier[["channel", "roas"]], on="channel", suffixes=("_all", "_june_excluded"), validate="one_to_one")
    table.to_csv(out / "channel_summary_table.csv", index=False)
    table_text = "\n".join([
        "| Channel | All-in cost per attributed line | ROAS, all campaigns | ROAS, June excluded |",
        "| --- | ---: | ---: | ---: |",
        *[f"| {r.channel} | NT${r.cpa_twd:,.0f} | {r.roas_all:.3f}x | {r.roas_june_excluded:.3f}x |" for r in table.itertuples()],
    ])
    totals = dict(campaigns=len(acquired), spend_twd=float(full.spend_twd.sum()),
                  attributed_conversions=int(full.conversions.sum()), credited_revenue_twd=float(full.revenue_twd.sum()),
                  attributed_contribution_twd=float(full.attributed_contribution_twd.sum()),
                  june_excluded_campaigns=int(earlier.campaigns.sum()),
                  june_excluded_attributed_contribution_twd=float(earlier.attributed_contribution_twd.sum()),
                  search_break_even_incremental_revenue_share=float(search.break_even_incremental_revenue_share))
    totals["input_sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in [source, reference]}
    (out / "reproduction_summary.json").write_text(json.dumps(totals, indent=2) + "\n")
    body = f'''How Acquisition Performs

Formosa's 104 acquisition campaigns recorded 55,720 attributed new-line conversions between July 2024 and June 2026. Total spend was NT$85.78 million, against NT$141.18 million of credited six-month revenue. At the case's 60% service margin, this produces NT$84.71 million of service contribution before campaign costs. After deducting the recorded campaign spend, contribution calculated from credited revenue is negative NT$1.07 million. This is a recorded-at-cutoff result, and June's tracking windows are incomplete.

Google Search has the strongest attributed channel economics. It generated 11,517 attributed new-line conversions at an average all-in cost of NT$1,499 per line and an attributed ROAS of 1.77x. Its service contribution is approximately NT$1,595 per attributed line before campaign costs, leaving only NT$96 per line after those costs. Meta Ads produced the largest attributed volume, with 21,124 conversions, but its full-period ROAS of 1.64x sits slightly below the 1.67x break-even threshold at a 60% margin. LINE Ads recorded 1.64x and Retail Promotion 1.54x.

{table_text}

Results are sensitive to the treatment of June. Excluding June leaves 100 campaigns and moves Meta Ads to 1.673x and LINE Ads to 1.681x, both only slightly above attributed break-even. Search remains at 1.773x and Retail Promotion at 1.544x because neither had a June campaign. Across these earlier-month campaigns, contribution calculated from credited revenue is approximately positive NT$64,000, compared with negative NT$1.07 million when June is included. These are different campaign populations, so the change is a sensitivity check rather than evidence of improved performance. June's results should be refreshed after the tracking window closes before concluding that Meta or LINE cannot pay back.

Paid acquisition has no randomized individual holdout in the case. A credited conversion therefore cannot automatically be treated as an additional customer caused by advertising. At Search's historical economics, at least {100*search.break_even_incremental_revenue_share:.1f}% of credited revenue would need to be incremental to break even. For an illustrative NT$1 million of all-in spend, modeled net contribution is approximately negative NT$255,000 at a 70% incremental revenue share, negative NT$96,000 at 85%, and positive NT$64,000 at 100%, assuming historical unit economics hold. These are scenarios, not measured effects or a proposed pilot budget.

We recommend prioritizing Search for a controlled acquisition test before increasing spending. Subject to regional targeting feasibility, randomly assign matched regions to additional Search spending or business as usual, and measure total new-line additions across channels. The main decision metric is incremental service contribution minus all campaign costs, supported by cost per incremental new line and incremental ROAS. The six-month revenue credit is an accounting measure and does not establish the actual cash payback period.

Source and scope: cleaned campaigns.csv, reconciled to the v7 acquisition_channels.csv export, and FACT_SHEET.md. Campaign aggregates cover the whole customer base and must not be multiplied by the 1-in-130 subscriber-sample factor. Acquisition conversions are campaign-attributed counts and are not verified as unique across campaigns. Regional targeting feasibility is an assumption for the proposed test.
'''
    captions = '''Chart captions

Figure 1. Acquisition unit economics by channel. Blue is 60% of credited six-month revenue per attributed new-line conversion. Orange is the all-in campaign cost per attributed conversion, including media, offers and creative. n is attributed conversions. July 2024 to June 2026; outcomes recorded by 30 June. June follow-up is incomplete. These are whole-base campaign aggregates, and attribution does not establish incrementality.

Figure 2. Attributed ROAS with and without June campaigns. n is the number of campaigns. The dashed 1.67x threshold is revenue ROAS required to cover costs at a 60% service margin, assuming all credited revenue is incremental. Excluding June reduces incomplete-window risk but changes the campaign population and does not prove causal payback.

Figure 3. Search contribution sensitivity at an illustrative NT$1 million of all-in spend. Blue is incremental service contribution under assumed incremental revenue shares; orange is campaign spend. The model holds historical Search unit economics constant. The shares are scenario assumptions, and six-month finance credit does not measure cash payback timing.
'''
    (out / "COPY_PASTE_REPORT_TEXT.md").write_text(body + "\n" + captions)
    (out / "README.md").write_text('''# How Acquisition Performs

Start with COPY_PASTE_REPORT_TEXT.md. It contains finished report paragraphs and captions.

- 01_acquisition_unit_economics: service contribution and cost per attributed new line.
- 02_june_tracking_sensitivity: full-period ROAS and a June-excluded comparison.
- 03_search_incrementality_scenarios: Search contribution under three assumed incremental revenue shares.

Each chart has a 300 dpi PNG, editable SVG and aggregate CSV. Supplementary CSVs contain the cost mix and earlier-month channel economics. The source data is the synthetic hackathon case.

Reproduce from the repository:

    work/notebook-venv/bin/python scripts/build_acquisition_charts.py --clean-dir work/formosa/clean --audit-dir work/formosa-notebook --output ../outputs/Formosa_Content_Pack/How_Acquisition_Performs

Checks reconcile all four channels to the v7 exports and campaign costs to their components. No customer-level records are exported. Hashes are in reproduction_summary.json.
''')
    print(json.dumps({k:v for k,v in totals.items() if k != "input_sha256"}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clean-dir", required=True, type=Path)
    parser.add_argument("--audit-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    build(args.clean_dir, args.audit_dir, args.output)
