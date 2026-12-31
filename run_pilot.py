"""Build a reproducible, offline Part 6 pilot simulation from aggregate case inputs."""

import argparse
import csv
import itertools
import json
import math
import random
import shutil
import statistics
from pathlib import Path

from case_paths import OUTPUT_DIR, existing_analysis_output
from run import csv_write, json_write

SEED = 20260701
CAP = 2_500_000
OFFER_COST = 300
SERVICE_MARGIN = 0.60
Z_95 = statistics.NormalDist().inv_cdf(0.975)
DESIGNS = [
    {"id": "lean", "label": "Lean", "treated": 2500, "control": 2500},
    {"id": "original", "label": "Original 80:20", "treated": 5000, "control": 1250},
    {"id": "balanced", "label": "Balanced", "treated": 5000, "control": 5000},
    {"id": "large", "label": "Large stress test", "treated": 10000, "control": 10000},
]
BASELINES = (400, 550, 700)
UPTAKES = (5, 10, 20)
LIFTS = (-50, 0, 50, 100, 200, 300, 400)


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def case_costs(run_dir):
    customers = read_csv(run_dir / "customer_table.csv")
    bills = {"postpaid_basic": 551, "postpaid_premium": 950}
    eligible = [bills[row["plan_type"]] for row in customers if row["data_boost_rule_eligible"] == "True"]
    sms = [row for row in read_csv(run_dir / "clean/campaigns.csv") if row["channel"] == "SMS"]
    comparable = sorted(
        (row for row in sms if row["offer"] == "Data add-on"),
        key=lambda row: (row["month"], row["campaign_id"]),
        reverse=True,
    )[:3]
    sends = math.fsum(float(row["sent"] or 0) for row in sms)
    if not eligible or sends <= 0 or len(comparable) < 3:
        raise ValueError("The clean run must contain eligible lines and three comparable SMS campaigns.")
    return {
        "creativeTwd": statistics.median(float(row["creative_twd"]) for row in comparable),
        "smsTwd": math.fsum(float(row["messaging_twd"] or 0) for row in sms) / sends,
        "billTwd": statistics.mean(eligible),
        "offerTwd": OFFER_COST,
        "capTwd": CAP,
        "eligibleSample": len(eligible),
        "smsReachCeiling": int(len(eligible) * 130 * 0.74),
        "creativeReferences": [row["campaign_id"] for row in comparable],
    }


def monthly_credit(treated, baseline, lift, bill):
    """Expected cumulative credit from additional active line-months."""
    control_month = (1 - baseline) ** (1 / 3)
    treated_month = (1 - baseline + lift) ** (1 / 3)
    active_control = active_treated = 1.0
    cumulative = 0.0
    for month in range(1, 7):
        active_control *= control_month
        active_treated *= treated_month if month <= 3 else control_month
        cumulative += treated * (active_treated - active_control) * bill
        yield cumulative


def power(treated, control, baseline, lift):
    treated_rate = baseline - lift
    pooled = (treated * treated_rate + control * baseline) / (treated + control)
    critical = Z_95 * math.sqrt(pooled * (1 - pooled) * (1 / treated + 1 / control))
    alt_se = math.sqrt(treated_rate * (1 - treated_rate) / treated + baseline * (1 - baseline) / control)
    return statistics.NormalDist().cdf((lift - critical) / alt_se)


def minimum_lift(baseline, meets_target):
    if not meets_target(baseline):
        return None
    low, high = 0.0, baseline
    for _ in range(28):
        middle = (low + high) / 2
        if meets_target(middle):
            high = middle
        else:
            low = middle
    return round(high * 10_000, 2)


def simulation(treated, control, baseline, uptake, lift, costs, trials, seed):
    rng = random.Random(seed)
    control_month = 1 - (1 - baseline) ** (1 / 3)
    treated_month = 1 - (1 - baseline + lift) ** (1 / 3)
    fixed = costs["creativeTwd"] + treated * costs["smsTwd"]
    net_draws = []
    favorable = 0
    for _ in range(trials):
        t, c = treated, control
        line_months = 0
        for month in range(1, 7):
            t -= rng.binomialvariate(t, treated_month if month <= 3 else control_month)
            c -= rng.binomialvariate(c, control_month)
            line_months += t - c * treated / control
            if month == 3:
                pooled = 1 - (t + c) / (treated + control)
                se = math.sqrt(pooled * (1 - pooled) * (1 / treated + 1 / control))
                favorable += t / treated - c / control > Z_95 * se
        redeemed = rng.binomialvariate(treated, uptake)
        net_draws.append(line_months * costs["billTwd"] * SERVICE_MARGIN - fixed - redeemed * costs["offerTwd"])
    net_draws.sort()
    return {
        "netP10": round(net_draws[int(0.10 * (trials - 1))], 2),
        "netP90": round(net_draws[int(0.90 * (trials - 1))], 2),
        "profitChance": round(sum(value > 0 for value in net_draws) / trials, 4),
        "detectionChance": round(favorable / trials, 4),
    }


def build_simulation(costs, source, trials=2000):
    scenarios = []
    for index, (design, baseline_bp, uptake_pct, lift_bp) in enumerate(
        itertools.product(DESIGNS, BASELINES, UPTAKES, LIFTS)
    ):
        treated, control = design["treated"], design["control"]
        baseline, uptake, lift = baseline_bp / 10_000, uptake_pct / 100, lift_bp / 10_000
        fixed = costs["creativeTwd"] + treated * costs["smsTwd"]
        expected_cost = fixed + treated * uptake * costs["offerTwd"]
        credit = list(monthly_credit(treated, baseline, lift, costs["billTwd"]))
        margin = [value * SERVICE_MARGIN for value in credit]
        break_even = minimum_lift(baseline, lambda effect: (
            list(monthly_credit(treated, baseline, effect, costs["billTwd"]))[-1]
            * SERVICE_MARGIN >= expected_cost
        ))
        detectable = minimum_lift(baseline, lambda effect: power(treated, control, baseline, effect) >= 0.8)
        scenarios.append({
            "design": design["id"],
            "baselineBp": baseline_bp,
            "uptakePct": uptake_pct,
            "liftBp": lift_bp,
            "expectedCost": round(expected_cost, 2),
            "ceilingCost": round(fixed + treated * costs["offerTwd"], 2),
            "expectedCredit": round(credit[-1], 2),
            "expectedNet": round(margin[-1] - expected_cost, 2),
            "breakEvenBp": break_even,
            "mdeBp": detectable,
            "paybackMonth": next((month for month, value in enumerate(margin, 1) if value >= expected_cost), None),
            "savedAt90": round(treated * lift, 2),
            "monthlyMargin": [round(value, 2) for value in margin],
            **simulation(treated, control, baseline, uptake, lift, costs, trials, SEED + index),
        })
    return {
        "version": 1,
        "source": source,
        "trials": trials,
        "seed": SEED,
        "costs": costs,
        "designs": DESIGNS,
        "baselines": BASELINES,
        "uptakes": UPTAKES,
        "lifts": LIFTS,
        "scenarios": scenarios,
    }


def historical_evidence(audit_path):
    rows = read_csv(audit_path)
    eligible = [row for row in rows if row["incrementality_status"] == "CASE_DOCUMENTED_HOLDOUT"]
    if not eligible:
        raise ValueError("Run v7 to produce the historical holdout audit before generating Part 6.")
    return sorted(eligible, key=lambda row: float(row["incremental_net_contribution_twd"]))


def write_report(output, bundle, audited):
    from pilot_report import render_report

    (output / "part6.md").write_text(render_report(bundle, audited), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=existing_analysis_output("formosa"))
    parser.add_argument("--notebook-dir", type=Path, default=existing_analysis_output("formosa-notebook"))
    parser.add_argument("--workspace", type=Path, help="Optional aggregate workspace with sentiment")
    parser.add_argument("--output", type=Path, default=OUTPUT_DIR / "formosa-part6")
    parser.add_argument("--trials", type=int, default=2000)
    parser.add_argument("--demo", action="store_true", help="Write an illustrative simulator JSON with synthetic costs")
    args = parser.parse_args()
    if not hasattr(random.Random, "binomialvariate"):
        parser.error("Use Python 3.12 or newer for binomial sampling.")
    if not 100 <= args.trials <= 50_000:
        parser.error("Choose between 100 and 50,000 trials per scenario.")
    if args.demo:
        costs = {
            "creativeTwd": 25000, "smsTwd": 0.30, "billTwd": 650,
            "offerTwd": OFFER_COST, "capTwd": CAP, "eligibleSample": None,
            "smsReachCeiling": None, "creativeReferences": [],
        }
        json_write(args.output / "pilot_simulation.json", build_simulation(costs, "demo", args.trials))
        return

    base_workspace_path = args.run_dir / "workspace.json"
    workspace_path = args.workspace or base_workspace_path
    if args.output.resolve() in {args.run_dir.resolve(), args.notebook_dir.resolve(), workspace_path.parent.resolve()}:
        parser.error("Use a separate output folder to preserve the input snapshot.")
    try:
        workspace = json.loads(workspace_path.read_text(encoding="utf-8"))
        if workspace.get("mode") != "analysis" or workspace.get("schemaVersion") != 2 or not isinstance(workspace.get("analysis"), dict):
            raise ValueError("Open a schema-2 workspace produced by the case pipeline.")
        if args.workspace:
            base_workspace = json.loads(base_workspace_path.read_text(encoding="utf-8"))
            if workspace["analysis"]["inventory"] != base_workspace["analysis"]["inventory"]:
                raise ValueError("The optional workspace must come from the same cleaned case run.")
        audit_path = args.notebook_dir / "campaign_incrementality_audit.csv"
        chart_path = args.notebook_dir / "campaign_treatment_vs_holdout_lift_ci.png"
        if not chart_path.is_file():
            raise ValueError("Run v7 to produce the historical holdout chart before generating Part 6.")
        audited = historical_evidence(audit_path)
        costs = case_costs(args.run_dir)
        audience = next((s for s in workspace["segments"] if s["id"] == "LOCAL-BOOST"), None)
        if audience is None or audience["count"] != costs["eligibleSample"]:
            raise ValueError("The aggregate snapshot and clean customer table have different eligibility counts.")
        bundle = build_simulation(costs, "case", args.trials)
        json_write(args.output / "pilot_simulation.json", bundle)
        workspace["analysis"]["pilot"] = bundle
        csv_write(args.output / "pilot_scenarios.csv", bundle["scenarios"])
        csv_write(args.output / "historical_holdouts.csv", audited)
        shutil.copyfile(chart_path, args.output / "historical_holdout_lift.png")
        write_report(args.output, bundle, audited)
        json_write(args.output / "workspace.json", workspace)
        print(f"Wrote {len(bundle['scenarios'])} scenarios and Part 6 to {args.output}")
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
