import { useState } from "react";
import { ArrowRight } from "lucide-react";
import demoBundle from "../data/pilot-demo.json";
import type { Campaign, Goal, View } from "../data/contracts";
import type { PilotSimulation } from "../data/pilot";
import { goalNames, money, number } from "../lib/analysis";
import { campaignCertainty, certaintyNames } from "../lib/briefing";
import { findScenario, initialSelection, per100 } from "../lib/pilotScenario";

const pct = (v: number) => `${Math.round(v * 100)}%`;

/** A single ratio as a ring meter: the track is a lighter step of the fill. */
function Ring({
  value,
  label,
  caption,
}: {
  value: number;
  label: string;
  caption: string;
}) {
  const r = 30;
  const c = 2 * Math.PI * r;
  const v = Math.min(1, Math.max(0, value));
  return (
    <div className="ring">
      <svg viewBox="0 0 76 76" aria-hidden="true">
        <circle className="ring-track" cx="38" cy="38" r={r} />
        <circle
          className="ring-fill"
          cx="38"
          cy="38"
          r={r}
          style={{
            strokeDasharray: `${c} ${c}`,
            ["--ring-offset" as string]: `${c * (1 - v)}`,
          }}
          transform="rotate(-90 38 38)"
        />
      </svg>
      <strong className="ring-value sensitive">{pct(v)}</strong>
      <span className="ring-label">{label}</span>
      <span className="ring-caption">{caption}</span>
    </div>
  );
}

export function ForecastSlide({
  simulation,
  openPilot,
}: {
  simulation?: PilotSimulation;
  openPilot: () => void;
}) {
  const bundle = simulation ?? (demoBundle as PilotSimulation);
  const selection = initialSelection(bundle);
  const scenario = findScenario(bundle, selection);
  const design = bundle.designs.find((d) => d.id === selection.design);
  const [month, setMonth] = useState(6);
  if (!scenario || !design)
    return (
      <p className="empty-row">
        This workspace has no matching pilot scenario.
      </p>
    );
  const values = scenario.monthlyMargin;
  const cost = scenario.expectedCost;
  const low = Math.min(0, ...values);
  const high = Math.max(cost, ...values) * 1.12;
  const span = high - low || 1;
  const at = (v: number) => ((v - low) / span) * 100;
  const zero = at(0);
  const shown = Math.min(month, values.length);
  const current = values[shown - 1];
  const net = scenario.expectedNet;
  return (
    <>
      <h2 id="headline" className="headline sensitive">
        {net >= 0
          ? `The pilot is forecast to earn ${money(net, true)} after six months`
          : `The pilot is forecast to cost ${money(-net, true)} more than it earns in six months`}
      </h2>
      <p className="slide-sub">
        Scenario from the pilot plan: {design.label} design ·{" "}
        {(selection.baselineBp / 100).toFixed(2)}% churn without the offer ·{" "}
        {selection.uptakePct}% take the offer · {per100(selection.liftBp)} fewer
        leaving. Simulated, not measured.
      </p>
      <div className="forecast-grid">
        <figure className="viz forecast-chart">
          <figcaption className="viz-title">
            Expected margin so far, by month
          </figcaption>
          <p className="viz-readout sensitive" aria-live="polite">
            <b>Month {shown}</b>
            {money(current, true)} so far ·{" "}
            {current >= cost
              ? `${money(current - cost, true)} above the pilot cost`
              : `${money(cost - current, true)} short of the pilot cost`}
          </p>
          <div className="cols" role="group" aria-label="Choose a month">
            <span className="cols-zero" style={{ bottom: `${zero}%` }} />
            <span className="cols-cost" style={{ bottom: `${at(cost)}%` }}>
              <em className="sensitive">Pilot cost {money(cost, true)}</em>
            </span>
            {values.map((v, i) => {
              const bottom = Math.min(at(v), zero);
              const height = Math.max(0.6, Math.abs(at(v) - zero));
              return (
                <button
                  key={i}
                  className={`col ${i + 1 === shown ? "on" : ""} ${v < 0 ? "neg" : ""}`}
                  aria-pressed={i + 1 === shown}
                  aria-label={`Month ${i + 1}: ${money(v)} expected margin so far`}
                  onClick={() => setMonth(i + 1)}
                  onMouseEnter={() => setMonth(i + 1)}
                  onFocus={() => setMonth(i + 1)}
                >
                  <span
                    className="col-bar"
                    style={{ bottom: `${bottom}%`, height: `${height}%` }}
                  />
                  {i + 1 === shown && (
                    <span
                      className="col-value sensitive"
                      style={{ bottom: `${Math.max(at(v), zero)}%` }}
                    >
                      {money(v, true)}
                    </span>
                  )}
                  <span className="col-month">M{i + 1}</span>
                </button>
              );
            })}
          </div>
        </figure>
        <div className="forecast-side">
          <div className="rings">
            <Ring
              value={scenario.profitChance}
              label="Chance it pays off"
              caption={`of ${number(bundle.trials)} simulated runs ended in profit`}
            />
            <Ring
              value={scenario.detectionChance}
              label="Chance the test spots it"
              caption="spotted a real drop in churn"
            />
          </div>
          <dl className="forecast-facts">
            <div>
              <dt>Expected cost</dt>
              <dd className="sensitive">{money(cost, true)}</dd>
            </div>
            <div>
              <dt>Pays back</dt>
              <dd>
                {scenario.paybackMonth
                  ? `Month ${scenario.paybackMonth}`
                  : "Not within six months"}
              </dd>
            </div>
          </dl>
        </div>
      </div>
      <table className="sr-only">
        <caption>Expected margin so far, by month</caption>
        <tbody>
          {values.map((v, i) => (
            <tr key={i}>
              <th scope="row">Month {i + 1}</th>
              <td>{money(v)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <button className="button secondary pill" onClick={openPilot}>
        Change the scenario <ArrowRight size={15} />
      </button>
    </>
  );
}

const goalOrder: Goal[] = ["retention", "upsell", "acquisition"];

export function BudgetSlide({
  campaigns,
  openCampaign,
  openView,
}: {
  campaigns: Campaign[];
  openCampaign: (c: Campaign) => void;
  openView: (v: View) => void;
}) {
  const total = campaigns.reduce((s, c) => s + c.spend, 0);
  const byGoal = goalOrder
    .map((goal) => ({
      goal,
      spend: campaigns
        .filter((c) => c.goal === goal)
        .reduce((s, c) => s + c.spend, 0),
    }))
    .filter((g) => g.spend > 0);
  const tested = campaigns
    .filter((c) => campaignCertainty(c) === "tested")
    .sort((a, b) => (b.incrementalMargin ?? 0) - (a.incrementalMargin ?? 0));
  const other = campaigns.filter((c) => campaignCertainty(c) !== "tested");
  const winners = tested.filter((c) => (c.incrementalMargin ?? 0) > 0).length;
  const reach = Math.max(
    1,
    ...tested.map((c) => Math.abs(c.incrementalMargin ?? 0)),
  );
  const hasNeg = tested.some((c) => (c.incrementalMargin ?? 0) < 0);
  const zero = hasNeg ? 35 : 0; // percent of the track left of zero
  return (
    <>
      <h2 id="headline" className="headline">
        {tested.length
          ? `${winners} of ${tested.length} tested campaigns made money after costs`
          : "No campaign has a fair test yet"}
      </h2>
      <p className="slide-sub sensitive">
        {money(total, true)} spent across {campaigns.length} campaigns.{" "}
        {other.length} {other.length === 1 ? "has" : "have"} no comparison
        group, so their result is unknown.
      </p>
      <div className="budget-grid">
        <figure className="viz">
          <figcaption className="viz-title">Where the spend went</figcaption>
          <div className="seg" aria-hidden="true">
            {byGoal.map((g) => (
              <span
                key={g.goal}
                className={`seg-part goal-${g.goal}`}
                style={{ flexGrow: g.spend }}
                title={`${goalNames[g.goal]}: ${money(g.spend)}`}
              />
            ))}
          </div>
          <ul className="seg-legend">
            {byGoal.map((g) => (
              <li key={g.goal}>
                <i className={`swatch goal-${g.goal}`} aria-hidden="true" />
                <span>{goalNames[g.goal]}</span>
                <b className="sensitive">{money(g.spend, true)}</b>
                <small>{pct(g.spend / (total || 1))}</small>
              </li>
            ))}
          </ul>
        </figure>
        <figure className="viz">
          <figcaption className="viz-title">
            Profit after costs, tested campaigns
          </figcaption>
          <ul className="hbars">
            {tested.map((c) => {
              const v = c.incrementalMargin ?? 0;
              const w = (Math.abs(v) / reach) * (100 - zero) * 0.64;
              return (
                <li key={c.id}>
                  <button
                    className="hbar-row"
                    onClick={() => openCampaign(c)}
                    aria-label={`${c.name}: ${v >= 0 ? "made" : "lost"} ${money(Math.abs(v))} after costs. Open the campaign.`}
                  >
                    <span className="hbar-name">{c.name}</span>
                    <span className="hbar-track">
                      {hasNeg && (
                        <span
                          className="hbar-zero"
                          style={{ left: `${zero}%` }}
                        />
                      )}
                      <span
                        className={`hbar ${v >= 0 ? "good" : "bad"}`}
                        style={
                          v >= 0
                            ? { left: `${zero}%`, width: `${w}%` }
                            : { right: `${100 - zero}%`, width: `${w}%` }
                        }
                      />
                      <span
                        className="hbar-value sensitive"
                        style={
                          v >= 0
                            ? { left: `calc(${zero + w}% + 6px)` }
                            : { right: `calc(${100 - zero + w}% + 6px)` }
                        }
                      >
                        {v >= 0 ? "+" : "−"}
                        {money(Math.abs(v), true).replace("−", "")}
                      </span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
          {other.length > 0 && (
            <p className="hbar-untested">
              Not tested:{" "}
              {other.map((c, i) => (
                <span key={c.id}>
                  {i > 0 && ", "}
                  <button className="text-link" onClick={() => openCampaign(c)}>
                    {c.name}
                  </button>{" "}
                  <small>
                    ({certaintyNames[campaignCertainty(c)].toLowerCase()})
                  </small>
                </span>
              ))}
            </p>
          )}
        </figure>
      </div>
      <button
        className="button secondary pill"
        onClick={() => openView("campaigns")}
      >
        See all campaigns <ArrowRight size={15} />
      </button>
    </>
  );
}

export default function OverviewSlide(
  props:
    | ({ which: "forecast" } & Parameters<typeof ForecastSlide>[0])
    | ({ which: "budget" } & Parameters<typeof BudgetSlide>[0]),
) {
  return props.which === "forecast" ? (
    <ForecastSlide {...props} />
  ) : (
    <BudgetSlide {...props} />
  );
}
