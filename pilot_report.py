"""Render the measured historical evidence and the pilot planning results."""


def twd(value):
    return f"{'−' if value < 0 else ''}NT${abs(value):,.0f}"


def pp(basis_points):
    return "Outside the modeled range" if basis_points is None else f"{basis_points / 100:.2f} pp"


def render_report(bundle, audited):
    costs = bundle["costs"]
    base = {
        row["liftBp"]: row
        for row in bundle["scenarios"]
        if row["design"] == "balanced" and row["baselineBp"] == 550 and row["uptakePct"] == 10
    }
    selected = base[100]
    original = next(
        row for row in bundle["scenarios"]
        if row["design"] == "original" and row["baselineBp"] == 550
        and row["uptakePct"] == 10 and row["liftBp"] == 100
    )
    positives = sum(float(row["incremental_net_contribution_twd"]) > 0 for row in audited)
    negatives = sum(float(row["incremental_net_contribution_twd"]) < 0 for row in audited)
    intervals = sum(bool(row["net_contribution_low95_twd"] and row["net_contribution_high95_twd"]) for row in audited)
    historical_rows = []
    for row in (audited[0], audited[-1]):
        lower, upper = row["net_contribution_low95_twd"], row["net_contribution_high95_twd"]
        interval = f"{twd(float(lower))} to {twd(float(upper))}" if lower and upper else "Withheld for sparse outcomes"
        historical_rows.append(
            f"| {row['campaign_id']} · {row['channel']} · {row['offer']} "
            f"| {int(row['treatment_conversions']):,} / {int(row['treatment_assigned_n']):,} "
            f"| {int(row['control_conversions']):,} / {int(row['control_assigned_n']):,} "
            f"| {float(row['attributed_roas']):.2f}× "
            f"| {twd(float(row['incremental_net_contribution_twd']))} | {interval} |"
        )
    scenario_rows = []
    for effect in (-50, 0, 100, 200, 300):
        row = base[effect]
        month = row["paybackMonth"]
        scenario_rows.append(
            f"| {effect / 100:+.2f} pp | {row['savedAt90']:+,.0f} "
            f"| {twd(row['expectedNet'])} | {twd(row['netP10'])} to {twd(row['netP90'])} "
            f"| {row['profitChance']:.0%} | {f'Month {month}' if month else 'No payback within six months'} |"
        )
    sms_total = 5000 * costs["smsTwd"]
    references = ", ".join(costs["creativeReferences"])
    return f"""# 6. Measurement and pilot

**Decision requested.** Approve a learning pilot of the approved Data boost offer, 10 GB per month for six months, by SMS for eligible, consenting postpaid lines with a known limited allowance. Assign 5,000 lines to usual care plus one offer and 5,000 to usual care. Route lines with recent billing concerns to care before promotional eligibility review. Reserve up to **{twd(selected['ceilingCost'])}** for this design. The planning case estimates a **{twd(abs(selected['expectedNet']))} {'loss' if selected['expectedNet'] < 0 else 'gain'}** at an assumed 1.00 pp reduction in 90-day churn.

## What past campaigns earned against their holdouts

The v7 audit retained **{len(audited)}** owned campaigns with case-documented holdouts and complete 30-day windows. **{positives}** net point estimates were positive and **{negatives}** negative. The audit supplied a revenue interval for **{intervals}** campaigns. Sparse outcomes limit precision. Figures are reported per campaign because a single purchase may receive credit from multiple campaigns.

| Campaign | Treatment conversions / assigned lines | Holdout conversions / assigned lines | Attributed ROAS | Estimated incremental net contribution | Approximate 95% net interval |
| --- | ---: | ---: | ---: | ---: | --- |
{chr(10).join(historical_rows)}

Net contribution is 60% of the treatment-minus-holdout difference in six-month credited revenue per assigned line, multiplied by the campaign's whole-base treatment sends, then reduced by all recorded campaign costs. This expansion assumes the sample represents the contacted audience. The audit keeps paid campaigns as attributed and excludes comparisons that fail the documented assignment, maturity, or data checks. The case has no historical data-boost retention experiment.

![Observed treatment versus holdout conversion-rate differences](historical_holdout_lift.png)

## Who enters the test and what it costs

The clean 1 July 2026 sample contains **{costs['eligibleSample']:,}** lines that pass the structured screen for active basic or premium postpaid, known limited allowance, and no billing-category contact in the past 60 days. Applying the case's scale factor and general SMS consent share gives a planning ceiling of **{costs['smsReachCeiling']:,} lines**. Validate fresh account status, individual consent, and complaint clearance before randomization. The allowance records plan capacity. Check offer fit with the available support context and approved review process.

| Incremental cost | Planning case | Budget reservation |
| --- | ---: | ---: |
| Creative and brand review allowance from comparable SMS production | {twd(costs['creativeTwd'])} | {twd(costs['creativeTwd'])} |
| One SMS per 5,000 treated lines at NT${costs['smsTwd']:.2f} per send | {twd(sms_total)} | {twd(sms_total)} |
| Approved offer at {twd(costs['offerTwd'])} per taker | {twd(500 * costs['offerTwd'])} at 10% take-up | {twd(5000 * costs['offerTwd'])} at 100% take-up |
| **Total** | **{twd(selected['expectedCost'])}** | **{twd(selected['ceilingCost'])}** |

The creative allowance is the median for {references}, the three most recent SMS Data add-on campaigns. They provide a production-cost reference for similar SMS creative. The Data boost has no observed take-up. The SMS cost is the historical spend-weighted sending ratio. The proposal reuses existing systems and budgets no new license or proactive pilot calls. Both arms retain ordinary care. Check with care that connected conversations, including any requested callbacks, stay within the **2,000 per month** capacity. Pause enrollment if finance identifies incremental costs that the reservation cannot cover within the **NT$2.5M cap**.

## Scenario results and break-even

The central planning assumptions are **5.50%** 90-day usual-care churn, **10%** offer take-up, and **NT${costs['billTwd']:,.2f} per active line-month** from the eligible sample's mix of fact-sheet plan averages. The case-wide monthly postpaid churn of about 1.8% provides context for the 90-day assumption. The proposed cohort's baseline is unobserved. Each row below uses those assumptions and 5,000 lines per arm. Positive lift means fewer cancellations per 100 assigned lines. The figures are scenario outputs. None estimates the actual effect of the offer.

| Assumed churn reduction | Incremental lines active at day 90 | Expected six-month net | Simulated net, 10th to 90th percentile | Trials with positive net | Expected payback |
| ---: | ---: | ---: | ---: | ---: | --- |
{chr(10).join(scenario_rows)}

Expected break-even is **{pp(selected['breakEvenBp'])}** under the central assumptions. At that baseline, the balanced design has approximately 80% power to detect a favorable change of **{pp(selected['mdeBp'])}** using a two-sided 5% test. The original 5,000 / 1,250 split needs **{pp(original['mdeBp'])}** at the same modeled cost. At the assumed 1.00 pp effect, the favorable test result appears in **{selected['detectionChance']:.0%}** of the simulated balanced trials. A statistically detectable change can still fall short of break-even.

The simulation uses {bundle['trials']:,} seeded binomial trials per scenario. It varies offer take-up independently of the assumed intention-to-treat effect. Both arms use the same monthly churn hazard after month three. Credit uses the treatment-minus-control difference in active line-months over six billing months, with month-end status as the billing approximation. Subtract all incremental creative, send, and redemption costs from the 60% service margin. The simulated range describes repeated trials under these inputs. Recompute from actual line bills and cancellation dates after the pilot.

## How Vivian will measure and decide

| When | Action and readout |
| --- | --- |
| Days 1–14 | Confirm creative cost, consent, eligibility, care capacity and the approved legal footer. Freeze assignment and analysis rules before launching. Randomize within enrollment wave and plan tier. |
| Days 15 and 22 | Enroll two waves. Send one SMS to treatment and retain ordinary care in both arms. Exclude both arms from overlapping promotional sends during the outcome window. Keep consent withdrawals and delivery failures in their original assigned arm for analysis. |
| Days 15–90 | Track eligibility, assigned lines, sends, delivery, redemption, complaints, cancellation dates and incurred plus committed spend. Use the day-90 review for operations and early results by follow-up time. |
| Day 112 | After the last wave completes 90 days, compare all-cause cancellations per 100 assigned lines in the two arms. Report both numerators and denominators, the absolute percentage-point difference, and a 95% confidence interval. The case data do not separate voluntary churn from non-payment. |
| After six billing months per wave | Reconcile incremental booked credit by month, ending each line's credit on cancellation. Apply the 60% margin, subtract actual incremental costs and report net contribution, ROI, break-even and payback. Use the latest completed wave for the final finance read. |

**Pause and review.** Stop promotional sends after a confirmed consent or legal breach, a projected budget breach, or a forecast breach of call capacity. Pre-register an additional complaint review trigger of a 0.50 pp increase in pilot-related complaints against holdout after at least 1,000 lines per arm have seven days of follow-up. Correct billing errors through ordinary care regardless of assignment.

**Scale decision.** Seek scale approval only after the complete 90-day read shows a positive effect with a 95% interval above zero, the later finance read supports positive net contribution after incremental costs, and the complaint and capacity checks pass. If the effect remains uncertain or below break-even, report what the pilot learned and keep the offer at test scale.

Sources include the case fact sheet, the Round 2 FAQ, the v7 campaign incrementality audit, and the cleaned campaign and customer outputs. The aggregate simulation is reproducible offline from `run_pilot.py`.
"""
