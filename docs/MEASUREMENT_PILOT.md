# Part 6 measurement and pilot

The Part 6 runner reuses the v7 audit for historical evidence and the standard-library pipeline for cost and audience inputs. The browser presents the same precomputed simulation as the report. The outcome assumptions and all measured inputs remain separate.

## Reproduce the report and planner

Use Python 3.12. Run from the repository root with the case pack and the notebook dependencies set up.

```sh
python3.12 run.py --data "/path/to/Case pack/Data"
python3.12 run_notebook.py --data "/path/to/Case pack/Data" --offline
python3.12 run_pilot.py --trials 4000
```

The first two commands default to `Output/formosa/` and `Output/formosa-notebook/`. If you used a different output path, pass it to the third command with `--run-dir` or `--notebook-dir`. To preserve sentiment, pass `--workspace Output/formosa-sentiment/workspace.json` from the same clean run. No API key or AI provider is used by the pilot simulation.

Open `Output/formosa-part6/workspace.json` through **Connectors → Open analysis files**, then select **Pilot planner**. Change the experiment size, 90-day usual-care churn, offer take-up, or assumed churn reduction. Select a billing month to inspect the cumulative margin against cost. Without the Part 6 snapshot, the planner uses a labeled example with synthetic costs.

The output folder contains `part6.md`, its `historical_holdout_lift.png`, `historical_holdouts.csv`, and the scenario grid in JSON and CSV. Keep the chart with the report draft. The workspace contains aggregate evidence, costs, and scenario results. It carries no row-level pilot data.

## What the simulation checks

- Costs use the historical SMS sending rate, the median creative cost of three recent SMS Data add-on campaigns, and the approved Data boost cost per taker. The budget ceiling reserves the full offer cost if every treated line redeems. The proposed test uses existing tooling and ordinary care in both arms.
- The baseline, take-up, and offer effect are explicit assumptions. The case never ran a Data boost campaign. Each trial samples cancellations by billing month and redemptions. After month three, both arms use the same monthly churn hazard. The six-month credit is based on extra active line-months, using month-end active status as a billing proxy. The 60% service margin and incremental cost determine net.
- The 90-day outcome is the difference in all-cause cancellations per assigned line. The simulated detection share uses a favorable result from a two-sided 5% pooled z test. The smallest detectable effect uses an approximate 80% power calculation. Profit shares and the 10th-to-90th percentile range apply only to the selected scenario. [Two-proportion power calculation](https://www.statsmodels.org/stable/generated/statsmodels.stats.proportion.power_proportions_2indep.html)
- The report supplies the enrollment waves, follow-up windows, budget and harm checks, and decision gates. Before launch, confirm the 90-day baseline, individual consent, current account status, SMS and creative prices, and available call capacity.

The Python generator also creates the optional browser example with `run_pilot.py --demo --output work/pilot-demo`. This uses synthetic costs and keeps the same seeded model and scenario controls.
