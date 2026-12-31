import { useState } from "react";
import {
  Activity,
  BookOpen,
  Database,
  FolderInput,
  FileText,
} from "lucide-react";
import Dialog from "../components/Dialog";
import LocalAnalysis from "../components/LocalAnalysis";
import type { WorkspaceSnapshot } from "../data/contracts";

export default function DataWorkspace({
  onEmpty,
  onRestore,
  empty,
  snapshot,
  onImport,
  onDemo,
}: {
  onEmpty: () => void;
  onRestore: () => void;
  empty: boolean;
  snapshot: WorkspaceSnapshot;
  onImport: (s: WorkspaceSnapshot) => void;
  onDemo: () => void;
}) {
  const [showContract, setShowContract] = useState(false);
  return (
    <>
      <LocalAnalysis snapshot={snapshot} onImport={onImport} onDemo={onDemo} />
      <details className="local-limitations">
        <summary>Technical connection notes</summary>
        <section className="panel contract-panel">
          <div>
            <h2>Vincent’s processor</h2>
            <p>
              Run the verified cleaner locally, then open Output/processor/workspace.json above.
              The cleaner’s database and customer exports stay on your computer. Saved note
              interpretations are optional; unmatched notes remain unknown.
            </p>
          </div>
          <pre><code>{`python -m pip install -r requirements-processor.txt\npython run_processor.py --data "/path/to/Case_Pack/Data"`}</code></pre>
        </section>
        <div className="workspace-intro">
          <div className="workspace-symbol">
            <Database size={30} />
          </div>
          <div>
            <span className="eyebrow">READY FOR YOUR TEAM</span>
            <h2>Good analysis starts with a clear boundary.</h2>
            <p>
              {snapshot.mode === "analysis"
                ? "A validated aggregate snapshot is active. Raw customer records remain in the local analysis outputs."
                : "Demonstration data is active. Open a pipeline workspace file to inspect computed results."}{" "}
              No files are sent to an external service.
            </p>
          </div>
        </div>
        <div className="connection-grid">
          {[
            {
              title: "Analysis outputs",
              icon: FolderInput,
              description: "Campaign economics, evidence, and uncertainty.",
              contract: "AnalysisRepository → WorkspaceSnapshot",
            },
            {
              title: "AI note outputs",
              icon: FileText,
              description: "Saved tags, evidence excerpts, and review status.",
              contract: "Saved interpretations · human review required",
            },
            {
              title: "Model evaluation",
              icon: Activity,
              description:
                "Cutoff backtests, baselines, and policy validation.",
              contract: "Dated support-category baseline",
            },
          ].map((c) => (
            <section className="panel connection-card" key={c.title}>
              <c.icon size={23} />
              <span className="connection-state">
                <i />
                {snapshot.mode === "analysis" ? "Local snapshot" : "Demo data"}
              </span>
              <h3>{c.title}</h3>
              <p>{c.description}</p>
              <code>{c.contract}</code>
            </section>
          ))}
        </div>
        <section className="panel contract-panel">
          <div>
            <span className="eyebrow">DEVELOPER HANDOFF</span>
            <h2>One adapter. Explicit provenance.</h2>
            <p>
              Keep analysis out of presentation components. Supply numeric NT$
              amounts, fractional rates, and null for estimates that are not
              established.
            </p>
            <button
              className="button secondary"
              onClick={() => setShowContract(true)}
            >
              <BookOpen size={15} />
              View the connection contract
            </button>
          </div>
          <pre>
            <code>{`interface AnalysisRepository {\n  load(signal?: AbortSignal)\n    : Promise<WorkspaceSnapshot>;\n}\n\n// UI fixtures are always labeled.\n// Unknown ≠ zero.\n// Attribution ≠ incrementality.`}</code>
          </pre>
        </section>
        <section className="panel data-states">
          <div>
            <h2>Preview data states</h2>
            <p>
              Check the presentation before a real connection is introduced.
            </p>
          </div>
          <button
            className="button secondary"
            onClick={empty ? onRestore : onEmpty}
          >
            {empty ? "Restore demo fixtures" : "Preview empty overview"}
          </button>
        </section>
      </details>
      {showContract && (
        <Dialog
          title="Connect the analysis layer"
          onClose={() => setShowContract(false)}
        >
          <div className="dialog-body">
            <p className="body-copy">
              Your team’s integration points are documented in{" "}
              <code>frontend/DATA_CONTRACT.md</code>.
            </p>
            <ol className="numbered-list">
              <li>
                Run the offline Python pipeline using the supplied case pack.
              </li>
              <li>
                Open its workspace.json in Analysis files. The local adapter
                validates the snapshot and labels its origin.
              </li>
              <li>Keep planned, attributed, and measured outcomes distinct.</li>
              <li>
                Add source references, outcome windows, and uncertainty before
                using real estimates.
              </li>
            </ol>
            <div className="notice">
              <Database size={18} />
              <p>
                Local analysis files stay in browser memory. Reloading restores
                the demonstration workspace; no file is uploaded.
              </p>
            </div>
          </div>
        </Dialog>
      )}
    </>
  );
}
