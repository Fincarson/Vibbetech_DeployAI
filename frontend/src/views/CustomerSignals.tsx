import { useState } from "react";
import { ArrowRight, ShieldCheck } from "lucide-react";
import type { AudienceSegment, WorkspaceSnapshot } from "../data/contracts";
import { number } from "../lib/analysis";
import Dialog from "../components/Dialog";
import SupportSentiment from "./SupportSentiment";

function segmentUnit(
  segment: AudienceSegment,
  mode: WorkspaceSnapshot["mode"],
) {
  if (
    segment.unit === "notes" ||
    ["LOCAL-UNKNOWN", "LOCAL-AI", "SEG-04"].includes(segment.id)
  )
    return "support notes";
  if (
    segment.unit === "customers" ||
    ["LOCAL-CARE", "LOCAL-BOOST"].includes(segment.id)
  )
    return mode === "analysis" ? "sample customers" : "example customers";
  return "records";
}

const stateNames: Record<AudienceSegment["state"], string> = {
  Review: "Needs review",
  Eligible: "Can receive offers",
  Suppressed: "Held from offers",
};

export default function Customers({
  snapshot,
}: {
  snapshot: WorkspaceSnapshot;
}) {
  const [filter, setFilter] = useState("All");
  const [selected, setSelected] = useState<string | null>(null);
  const segment = snapshot.segments.find((item) => item.id === selected);
  const shown = snapshot.segments.filter(
    (s) => filter === "All" || s.state === filter,
  );
  return (
    <>
      {snapshot.analysis?.sentiment && (
        <SupportSentiment summary={snapshot.analysis.sentiment} />
      )}
      <div className="section-toolbar">
        <div className="segmented" role="group" aria-label="Filter by status">
          {["All", "Review", "Eligible", "Suppressed"].map((s) => (
            <button
              key={s}
              aria-pressed={filter === s}
              className={filter === s ? "active" : ""}
              onClick={() => setFilter(s)}
            >
              {s === "All"
                ? "All groups"
                : stateNames[s as AudienceSegment["state"]]}
            </button>
          ))}
        </div>
        <span className="muted small">
          {snapshot.mode === "analysis"
            ? "Groups can overlap. Each count names its unit."
            : "Example counts, not real customers"}
        </span>
      </div>
      {shown.length ? (
        <ul className="signal-list" aria-label="Customer review groups">
          {shown.map((s) => (
            <li key={s.id}>
              <button onClick={() => setSelected(s.id)}>
                <span className="signal-list-copy">
                  <strong>{s.name}</strong>
                  <small>{s.signal}</small>
                </span>
                <span className={`status ${s.state.toLowerCase()}`}>
                  {stateNames[s.state]}
                </span>
                <span className="signal-list-count">
                  <strong className="sensitive">{number(s.count)}</strong>
                  <small>{segmentUnit(s, snapshot.mode)}</small>
                </span>
                <ArrowRight size={16} />
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="ledger-context">
          No groups have this status. Choose another status.
        </p>
      )}
      {segment && (
        <Dialog title={segment.name} onClose={() => setSelected(null)}>
          <div className="dialog-body">
            <span className="data-flag">
              {snapshot.mode === "analysis"
                ? "Case analysis"
                : "Demo data (synthetic)"}
            </span>
            <p className="body-copy">
              {segment.action}.
              {snapshot.mode === "analysis"
                ? " This view shows totals only. Check the audience and note files, consent and policy before acting."
                : " Individual customers, note excerpts and AI labels are not connected in this demo."}
            </p>
            <div className="notice">
              <ShieldCheck size={18} />
              <p>
                Check current eligibility and consent before any send. An open
                billing concern stays open until care resolves it, however much
                time has passed.
              </p>
            </div>
            <button
              className="button primary"
              onClick={() => setSelected(null)}
            >
              Back to customers
            </button>
          </div>
        </Dialog>
      )}
    </>
  );
}
