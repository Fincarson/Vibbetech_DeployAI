import { useRef, useState } from "react";
import { ArrowUpFromLine, Check, FileCheck2, ShieldCheck } from "lucide-react";
import type { WorkspaceSnapshot } from "../data/contracts";
import { parseLocalAnalysis } from "../data/local";
import { money, number } from "../lib/analysis";
import "./local-analysis.css";

export default function LocalAnalysis({
  snapshot,
  onImport,
  onDemo,
}: {
  snapshot: WorkspaceSnapshot;
  onImport: (s: WorkspaceSnapshot) => void;
  onDemo: () => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const a = snapshot.analysis;
  return (
    <section className="local-analysis">
      <div className="local-import">
        <div>
          <h2>
            {a
              ? "Your local analysis is connected."
              : "Bring the evidence into the workspace."}
          </h2>
          <p>
            Open the workspace.json produced by the Python pipeline. The file
            stays in this browser and is cleared when you reload.
          </p>
        </div>
        <div className="local-import-actions">
          <input
            ref={input}
            type="file"
            accept=".json,application/json"
            aria-label="Choose local analysis JSON"
            hidden
            onChange={async (e) => {
              const file = e.target.files?.[0];
              if (!file) return;
              setError("");
              setLoading(true);
              try {
                if (file.size > 10_000_000)
                  throw new Error(
                    "Choose an aggregated workspace file smaller than 10 MB.",
                  );
                onImport(parseLocalAnalysis(await file.text()));
              } catch (err) {
                setError(
                  err instanceof Error
                    ? err.message
                    : "The analysis could not be read. Choose workspace.json from the pipeline.",
                );
              } finally {
                setLoading(false);
                e.target.value = "";
              }
            }}
          />
          <button
            className="button primary"
            disabled={loading}
            onClick={() => input.current?.click()}
          >
            <ArrowUpFromLine size={15} />
            {loading
              ? "Reading local file…"
              : a
                ? "Replace local analysis"
                : "Open local analysis"}
          </button>
          {a && (
            <button className="text-button" onClick={onDemo}>
              Return to demo
            </button>
          )}
        </div>
      </div>
      {error && (
        <p className="local-import-error" role="alert">
          {error}
        </p>
      )}
      {!a ? (
        <div className="local-privacy">
          <ShieldCheck size={17} />
          <p>
            No upload, cloud connection or customer records are required by this
            view. Open the aggregate file locally after running the analysis.
          </p>
        </div>
      ) : (
        <>
          {a.processor && (
            <section className="notice" aria-label="Processor verification">
              <ShieldCheck size={18} />
              <div>
                <h3>Vincent Samuel cleaner · cleaning verified</h3>
                <p>
                  Input hashes unchanged. Database integrity passed. {a.processor.auditChecks} audit checks,
                  {" "}{a.processor.checksWithFindings} with findings to review. Recommendations still require review.
                </p>
                <small>Source version {a.processor.sourceCommit.slice(0, 12)} · local processing</small>
              </div>
            </section>
          )}
          <div className="local-summary">
            <div>
              <span>Active sample customers</span>
              <strong>{number(a.activeCustomers)}</strong>
              <small>{number(a.activePostpaid)} active postpaid</small>
            </div>
            <div>
              <span>Complete-window comparisons</span>
              <strong>{a.matureComparisons}</strong>
              <small>Owned campaigns, within campaign</small>
            </div>
            <div>
              <span>Notes awaiting interpretation</span>
              <strong>{number(a.notesUnknown)}</strong>
              <small>
                {a.notesInterpreted} AI interpretations, {a.notesHumanValidated}{" "}
                human validated
              </small>
            </div>
            <div>
              <span>Past copy needing review</span>
              <strong>{a.copyAuditCount}</strong>
              <small>Mechanical checks, not legal approval</small>
            </div>
          </div>
          <div className="local-data-grid">
            <section>
              <h3>Data cleaning record</h3>
              <div className="table-scroll">
                <table className="local-table">
                  <thead>
                    <tr>
                      <th>Source</th>
                      <th>Raw rows</th>
                      <th>Clean rows</th>
                    </tr>
                  </thead>
                  <tbody>
                    {a.inventory.map((i) => (
                      <tr key={i.file}>
                        <td>
                          <FileCheck2 size={13} />
                          {i.file}
                        </td>
                        <td>{number(i.raw_rows)}</td>
                        <td>{number(i.clean_rows)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="local-caption">
                Outcomes recorded through {a.outcomesThrough}. Source
                fingerprints and row-level logs are saved by the pipeline.
              </p>
            </section>
            <section>
              <h3>Monthly postpaid churn</h3>
              <div className="table-scroll">
                <table className="local-table">
                  <thead>
                    <tr>
                      <th>Month</th>
                      <th>At risk</th>
                      <th>Left</th>
                      <th>Rate</th>
                    </tr>
                  </thead>
                  <tbody>
                    {a.monthlyChurn.map((r) => (
                      <tr key={r.month}>
                        <td>{r.month}</td>
                        <td>{number(r.postpaid_at_risk_sample)}</td>
                        <td>{number(r.left_sample)}</td>
                        <td>
                          {r.rate === null
                            ? "Unknown"
                            : `${(r.rate * 100).toFixed(2)}%`}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="local-caption">
                FAQ denominator; latest known plan is a proxy. No
                voluntary-churn split is available.
              </p>
            </section>
          </div>
          <section className="local-paid">
            <h3>Paid acquisition: attributed economics</h3>
            <p>
              Whole-base campaign records over 24 months. These are not causal
              channel effects or annual forecasts.
            </p>
            <div className="table-scroll">
              <table className="local-table">
                <thead>
                  <tr>
                    <th>Channel</th>
                    <th>Spend</th>
                    <th>Credited revenue</th>
                    <th>Attributed ROAS</th>
                    <th>60% margin less costs</th>
                  </tr>
                </thead>
                <tbody>
                  {a.paidChannels.map((r) => (
                    <tr key={r.channel}>
                      <td>{r.channel}</td>
                      <td>{money(r.spend_twd, true)}</td>
                      <td>{money(r.credited_revenue_twd, true)}</td>
                      <td>{r.attributed_roas.toFixed(2)}×</td>
                      <td
                        className={
                          r.attributed_margin_less_cost_twd >= 0
                            ? "positive"
                            : "negative"
                        }
                      >
                        {money(r.attributed_margin_less_cost_twd, true)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <section className="local-model">
            <div>
              <h3>Support-history baseline</h3>
              <p>
                Trained on earlier support categories and evaluated at a later
                cutoff. This is a risk baseline, not an intervention-effect
                model.
              </p>
            </div>
            <div>
              <span>Later-period AUC</span>
              <strong>
                {a.model.auc == null
                  ? "Not established"
                  : a.model.auc.toFixed(3)}
              </strong>
              <small>
                {number(a.model.evaluation_customers ?? 0)} evaluation customers
              </small>
            </div>
            <div>
              <span>Simple cancellation-category rule</span>
              <strong>
                {a.model.cancel_category_rule_auc == null
                  ? "Not established"
                  : a.model.cancel_category_rule_auc.toFixed(3)}
              </strong>
              <small>Same evaluation cohort</small>
            </div>
          </section>
          <details className="local-limitations">
            <summary>
              <Check size={15} />
              Read the evidence limits before deciding
            </summary>
            <ul>
              {a.limitations.map((s) => (
                <li key={s}>{s}</li>
              ))}
            </ul>
            {a.model.limitations && (
              <ul>
                {a.model.limitations.map((s) => (
                  <li key={s}>{s}</li>
                ))}
              </ul>
            )}
          </details>
        </>
      )}
    </section>
  );
}
