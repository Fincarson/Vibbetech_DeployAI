import { useState } from "react";
import { ArrowRight, ChevronDown } from "lucide-react";
import demoBundle from "../data/pilot-demo.json";
import type { PilotScenario, PilotSimulation } from "../data/pilot";
import { money, number } from "../lib/analysis";
import {
  initialSelection,
  pilotStorageKey,
  type PilotSelection,
} from "../lib/pilotScenario";
import "./pilot.css";

type Selection = PilotSelection;

const storageKey = pilotStorageKey;
const percentage = (value: number) => `${(100 * value).toFixed(0)}%`;
const points = (value: number | null) =>
  value === null
    ? "Outside modeled range"
    : `${(value / 100).toFixed(2)} per 100`;

function FinanceChart({ scenario }: { scenario: PilotScenario }) {
  const [month, setMonth] = useState(6);
  const values = scenario.monthlyMargin;
  const cost = scenario.expectedCost;
  const low = Math.min(0, ...values);
  const high = Math.max(1, cost, ...values);
  const span = high - low;
  const x = (i: number) => 30 + 104 * i;
  const y = (value: number) => 125 - (110 * (value - low)) / span;
  const selected = values[month - 1];
  return (
    <section
      className="panel pilot-panel pilot-credit"
      aria-labelledby="finance-heading"
    >
      <h2 id="finance-heading">Six-month margin and payback</h2>
      <p>
        Expected cumulative service margin against the expected cost of the
        pilot.
      </p>
      <div className="pilot-chart-readout" aria-live="polite">
        <strong>Month {month}</strong>
        <span className="sensitive">
          {money(selected, true)} in cumulative margin
        </span>
        <span className="sensitive">
          {money(Math.abs(selected - cost), true)}{" "}
          {selected >= cost ? "above" : "short of"} cost
        </span>
      </div>
      <svg
        viewBox="0 0 580 140"
        role="img"
        aria-label="Projected cumulative service margin and expected pilot cost. Use the month buttons to inspect each value."
      >
        <line
          x1="30"
          x2="550"
          y1={y(0)}
          y2={y(0)}
          className="pilot-zero-line"
        />
        <line
          x1="30"
          x2="550"
          y1={y(cost)}
          y2={y(cost)}
          className="pilot-cost-line"
        />
        <polyline
          points={values.map((value, i) => `${x(i)},${y(value)}`).join(" ")}
          className="pilot-margin-line"
        />
        {values.map((value, i) => (
          <circle key={i} cx={x(i)} cy={y(value)} r={i + 1 === month ? 6 : 3} />
        ))}
      </svg>
      <div
        className="pilot-months"
        role="group"
        aria-label="Inspect a billing month"
      >
        {values.map((_, i) => (
          <button
            key={i}
            aria-pressed={month === i + 1}
            onClick={() => setMonth(i + 1)}
          >
            <span aria-hidden="true">M{i + 1}</span>
            <span className="sr-only">Month {i + 1}</span>
          </button>
        ))}
      </div>
      <div className="pilot-chart-legend">
        <span>
          <i aria-hidden="true" />
          Expected service margin
        </span>
        <span>
          <i aria-hidden="true" />
          Expected cost · <b className="sensitive">{money(cost, true)}</b>
        </span>
      </div>
    </section>
  );
}

export default function PilotPlanner({
  simulation,
  openWorkspace,
}: {
  simulation?: PilotSimulation;
  openWorkspace: () => void;
}) {
  const bundle = simulation ?? (demoBundle as PilotSimulation);
  const [selection, setSelection] = useState(() => initialSelection(bundle));
  const [saveStatus, setSaveStatus] = useState<"saved" | "blocked" | null>(
    null,
  );
  const update = (changes: Partial<Selection>) => {
    setSelection((current) => ({ ...current, ...changes }));
    setSaveStatus(null);
  };
  const design = bundle.designs.find((item) => item.id === selection.design);
  const scenario = bundle.scenarios.find(
    (row) =>
      row.design === selection.design &&
      row.baselineBp === selection.baselineBp &&
      row.uptakePct === selection.uptakePct &&
      row.liftBp === selection.liftBp,
  );
  if (!design || !scenario)
    return <p>This workspace has no matching pilot scenario.</p>;
  const { costs } = bundle;
  const withinCap = scenario.ceilingCost <= costs.capTwd;
  const withinReach =
    costs.smsReachCeiling === null ||
    design.treated + design.control <= costs.smsReachCeiling;

  return (
    <div className="pilot-simulator">
      <section
        className="executive-recommendation"
        aria-labelledby="pilot-hypothesis"
      >
        <div>
          <h2 id="pilot-hypothesis">Test one Data boost offer</h2>
          <p>
            Compare usual care plus one SMS offer against usual care. Measure
            cancellations per 100 assigned postpaid lines.
          </p>
          <span>
            {bundle.source === "case"
              ? "Case-derived costs · simulated outcomes"
              : "Illustrative costs · simulated outcomes"}{" "}
            · 90-day test
          </span>
        </div>
        {!simulation && (
          <button className="button secondary" onClick={openWorkspace}>
            Load pilot workspace <ArrowRight size={15} />
          </button>
        )}
      </section>

      <div className="pilot-scenario-grid">
        <section className="panel pilot-panel">
          <h2>Set the scenario</h2>
          <p>
            Change the size and assumptions to see how the case for the pilot
            moves.
          </p>
          <div className="pilot-controls">
            <label>
              Experiment size
              <select
                value={selection.design}
                onChange={(e) => update({ design: e.target.value })}
              >
                {bundle.designs.map((option) => (
                  <option key={option.id} value={option.id}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Churn without the offer, day 90
              <select
                value={selection.baselineBp}
                onChange={(e) => update({ baselineBp: Number(e.target.value) })}
              >
                {bundle.baselines.map((value) => (
                  <option key={value} value={value}>
                    {(value / 100).toFixed(2)}%
                  </option>
                ))}
              </select>
            </label>
            <label>
              Offer take-up
              <select
                value={selection.uptakePct}
                onChange={(e) => update({ uptakePct: Number(e.target.value) })}
              >
                {bundle.uptakes.map((value) => (
                  <option key={value} value={value}>
                    {value}% of treated lines
                  </option>
                ))}
              </select>
            </label>
            <label>
              Expected drop in churn
              <select
                value={selection.liftBp}
                onChange={(e) => update({ liftBp: Number(e.target.value) })}
              >
                {bundle.lifts.map((value) => (
                  <option key={value} value={value}>
                    {points(value)}
                    {value === 0 ? " · no effect" : value < 0 ? " · harm" : ""}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <p className="pilot-assignment">
            <strong className="sensitive">{number(design.treated)}</strong>{" "}
            lines receive usual care and SMS ·{" "}
            <strong className="sensitive">{number(design.control)}</strong>{" "}
            lines receive usual care
          </p>
          <details className="executive-disclosure">
            <summary>
              Cost and eligibility basis <ChevronDown size={14} />
            </summary>
            <dl className="pilot-cost-list">
              <div>
                <dt>Creative allowance</dt>
                <dd className="sensitive">{money(costs.creativeTwd)}</dd>
              </div>
              <div>
                <dt>SMS per treated line</dt>
                <dd className="sensitive">NT${costs.smsTwd.toFixed(2)}</dd>
              </div>
              <div>
                <dt>Offer per taker</dt>
                <dd className="sensitive">{money(costs.offerTwd)}</dd>
              </div>
              <div>
                <dt>Bill per active line-month</dt>
                <dd className="sensitive">NT${costs.billTwd.toFixed(2)}</dd>
              </div>
            </dl>
            {costs.creativeReferences.length > 0 && (
              <p>
                Comparable SMS creative · {costs.creativeReferences.join(", ")}
              </p>
            )}
            {costs.eligibleSample !== null && (
              <p>
                <span className="sensitive">
                  {number(costs.eligibleSample)}
                </span>{" "}
                lines pass the sample screen. Check current consent and
                complaint clearance before enrollment.
              </p>
            )}
          </details>
          {bundle.source === "demo" && (
            <div className="pilot-save">
              <button
                className="button secondary"
                onClick={() => {
                  try {
                    localStorage.setItem(
                      storageKey,
                      JSON.stringify({ ...selection, source: "demo" }),
                    );
                    setSaveStatus("saved");
                  } catch {
                    setSaveStatus("blocked");
                  }
                }}
              >
                {saveStatus === "saved"
                  ? "Scenario saved in this browser"
                  : "Save demo scenario"}
              </button>
              {saveStatus === "blocked" && (
                <p role="status">
                  Browser storage is unavailable. Your scenario has not been
                  saved.
                </p>
              )}
            </div>
          )}
        </section>

        <section className="panel pilot-panel" aria-labelledby="pilot-result">
          <h2 id="pilot-result">What this test can show</h2>
          <dl className="pilot-result">
            <div>
              <dt>Expected result after six months</dt>
              <dd className="sensitive">{money(scenario.expectedNet, true)}</dd>
            </div>
            <div>
              <dt>Drop in churn needed to break even</dt>
              <dd className="sensitive">{points(scenario.breakEvenBp)}</dd>
            </div>
            <div>
              <dt>Smallest drop the test can reliably spot</dt>
              <dd className="sensitive">{points(scenario.mdeBp)}</dd>
            </div>
          </dl>
          <p className="pilot-result-caption">
            “Per 100” means fewer cancellations for every 100 customers in the
            test. “Reliably spot” means an 80% chance of seeing a real drop of
            that size.
          </p>
          <dl className="pilot-cost-list pilot-budget">
            <div>
              <dt>Expected extra cost</dt>
              <dd className="sensitive">
                {money(scenario.expectedCost, true)}
              </dd>
            </div>
            <div>
              <dt>Budget to reserve if everyone takes the offer</dt>
              <dd className="sensitive">{money(scenario.ceilingCost, true)}</dd>
            </div>
          </dl>
          <p
            className={
              withinCap && withinReach
                ? "pilot-budget-ok"
                : "pilot-budget-alert"
            }
          >
            {withinCap && withinReach
              ? "Within the modeled budget ceiling"
              : !withinCap
                ? "Above the NT$2.5M budget cap"
                : "Enrollment exceeds the SMS reach ceiling"}
          </p>
          <details className="executive-disclosure">
            <summary>
              See the simulated range <ChevronDown size={14} />
            </summary>
            <p>
              <span className="sensitive">
                {money(scenario.netP10)} to {money(scenario.netP90)}
              </span>{" "}
              in the middle 80% of {number(bundle.trials)} trials.
            </p>
            <p>
              <span className="sensitive">
                {percentage(scenario.profitChance)}
              </span>{" "}
              of trials had positive net.{" "}
              <span className="sensitive">
                {percentage(scenario.detectionChance)}
              </span>{" "}
              detected a favorable churn change.
            </p>
            <p>
              Results depend on the selected assumptions. Finance credit stops
              when a line closes.
            </p>
          </details>
        </section>
      </div>

      <div className="pilot-scenario-grid pilot-followup">
        <FinanceChart scenario={scenario} />
        <section className="panel pilot-panel">
          <h2>Read results in stages</h2>
          <dl className="pilot-timeline">
            <div>
              <dt>Day 90</dt>
              <dd>
                Check costs, consent and early outcomes by time since
                enrollment.
              </dd>
            </div>
            <div>
              <dt>Day 112</dt>
              <dd>
                Compare 90-day churn after the last wave completes follow-up.
              </dd>
            </div>
            <div>
              <dt>After six billing months</dt>
              <dd>Reconcile credit, incremental margin and actual costs.</dd>
            </div>
          </dl>
          <p className={scenario.paybackMonth ? "pilot-budget-ok" : undefined}>
            Expected payback ·{" "}
            <span className="sensitive">
              {scenario.paybackMonth
                ? `Month ${scenario.paybackMonth}`
                : "No payback within six months"}
            </span>
          </p>
        </section>
      </div>
    </div>
  );
}
