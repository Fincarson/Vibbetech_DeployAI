import { ChevronDown } from "lucide-react";
import type { SentimentCounts, SentimentSummary } from "../data/contracts";
import { number } from "../lib/analysis";

const columns = [
  ["negative", "Negative"],
  ["neutral", "Neutral"],
  ["positive", "Positive"],
  ["unknown", "Needs review"],
] as const;

function Breakdown({
  label,
  rows,
}: {
  label: string;
  rows: (SentimentCounts & { name: string })[];
}) {
  return (
    <div className="table-scroll">
      <table className="sentiment-table">
        <caption>{label}</caption>
        <thead>
          <tr>
            <th scope="col">{label}</th>
            {columns.map(([key, heading]) => (
              <th key={key} scope="col">
                {heading}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.name}>
              <th scope="row">{row.name}</th>
              {columns.map(([key]) => (
                <td key={key} className="sensitive">
                  {number(row[key])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function SupportSentiment({
  summary,
}: {
  summary: SentimentSummary;
}) {
  return (
    <section className="sentiment-overview" aria-labelledby="sentiment-title">
      <h2 id="sentiment-title">Support-note sentiment</h2>
      <p>
        <span className="sensitive">
          {number(summary.total - summary.unknown)} of {number(summary.total)}
        </span>{" "}
        support notes classified by the models. Human validation pending.
      </p>
      <dl>
        {columns.map(([key, label]) => (
          <div key={key}>
            <dt>{label}</dt>
            <dd>
              <span className="sensitive">{number(summary[key])}</span> notes
            </dd>
          </div>
        ))}
      </dl>
      <details className="executive-disclosure">
        <summary>
          Breakdown by month and support category <ChevronDown size={14} />
        </summary>
        <p>
          Counts reflect support notes. Blank and uncertain notes stay in
          review. Notes without a valid date appear only in the total and
          category counts. Sentiment and cancellation-intent tags are separate.
        </p>
        <Breakdown
          label="Month"
          rows={summary.byMonth.map((row) => ({ ...row, name: row.month }))}
        />
        <Breakdown
          label="Support category"
          rows={summary.byCategory.map((row) => ({
            ...row,
            name: row.category.replaceAll("_", " "),
          }))}
        />
        <p>
          Model {summary.model} · revision {summary.revision} · score cutoff{" "}
          {summary.minimumScore}
        </p>
      </details>
    </section>
  );
}
