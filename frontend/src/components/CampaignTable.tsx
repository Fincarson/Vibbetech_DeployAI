import { ArrowUpRight } from "lucide-react";
import type { Campaign } from "../data/contracts";
import { exposureUnit, goalNames, money, number } from "../lib/analysis";
import { campaignCertainty, certaintyLabel } from "../lib/briefing";

export default function CampaignTable({
  campaigns,
  onSelect,
  sort,
}: {
  campaigns: Campaign[];
  onSelect: (campaign: Campaign) => void;
  sort: "spend" | "margin";
}) {
  const sorted = [...campaigns].sort((a, b) =>
    sort === "spend"
      ? b.spend - a.spend
      : (b.evidence === "holdout"
          ? (b.incrementalMargin ?? -Infinity)
          : -Infinity) -
        (a.evidence === "holdout"
          ? (a.incrementalMargin ?? -Infinity)
          : -Infinity),
  );
  return (
    <section className="panel campaign-panel">
      <div className="panel-heading campaign-heading">
        <div>
          <h2>
            All campaigns <span className="count">{campaigns.length}</span>
          </h2>
          <p>Spend and result after costs, side by side.</p>
        </div>
      </div>
      <div className="table-scroll">
        <table className="campaign-table">
          <thead>
            <tr>
              <th>Campaign and goal</th>
              <th>Channel</th>
              <th>Reach</th>
              <th>Spend / reserved</th>
              <th>Result after costs</th>
              <th>How sure</th>
              <th>
                <span className="sr-only">Details</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((c) => (
              <tr key={c.id}>
                <td>
                  <button className="campaign-link" onClick={() => onSelect(c)}>
                    {c.name}
                  </button>
                  <span className="table-subtitle">
                    <i className={`dot ${c.goal}`} />
                    {goalNames[c.goal]} <span className="row-id">· {c.id}</span>
                  </span>
                </td>
                <td>
                  <span className="channel-tag">{c.channel}</span>
                </td>
                <td className="numeric">
                  <span className="sensitive">{number(c.audience)}</span>
                  <small className="volume-unit">{exposureUnit(c)}</small>
                </td>
                <td className="numeric sensitive">{money(c.proposal?.reserved ?? c.spend, true)}{c.proposal && <small className="volume-unit">Reserved, not spent</small>}</td>
                <td
                  className={`numeric sensitive ${c.evidence === "holdout" && c.incrementalMargin !== null ? (c.incrementalMargin >= 0 ? "positive" : "negative") : "muted"}`}
                >
                  {c.evidence === "holdout"
                    ? money(c.incrementalMargin, true)
                    : "—"}
                </td>
                <td>
                  <span
                    className="certainty"
                    data-certainty={campaignCertainty(c)}
                  >
                    {certaintyLabel(c)}
                  </span>
                </td>
                <td>
                  <button
                    className="row-open"
                    onClick={() => onSelect(c)}
                    aria-label={`Open ${c.name}`}
                  >
                    <ArrowUpRight size={16} />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="table-footer">
        <span>
          {campaigns.some((c) => c.origin === "analysis")
            ? "Reach is the reported campaign volume; a customer can appear in several campaigns. Results after costs come from tested campaigns only."
            : "All rows are synthetic. Plans and sales credit never count as results after costs."}
        </span>
      </div>
    </section>
  );
}
