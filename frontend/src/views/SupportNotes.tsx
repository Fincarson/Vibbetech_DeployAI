import { useEffect, useMemo, useRef, useState } from "react";
import {
  Download,
  LoaderCircle,
  Quote,
  RefreshCw,
  Sparkles,
  Upload,
} from "lucide-react";
import {
  intentNames,
  normalizeReason,
  reasonNames,
  savedOutputsFile,
  sha256,
  validInterpretation,
  type Intent,
  type NoteResult,
  type Reason,
  type SavedRecord,
} from "../lib/notes";
import type { NotesData } from "../lib/useNotesData";
import { number } from "../lib/analysis";

type Filter = "all" | "leaving" | "review" | Reason;

interface Check {
  status: "saved" | "live" | "unknown";
  reason: Reason;
  intent: Intent;
  evidence: string;
  note: string;
  detail: string;
  label?: SavedRecord;
}

function IntentBadge({ intent }: { intent: Intent }) {
  return (
    <span className="intent" data-intent={intent}>
      {intentNames[intent]}
    </span>
  );
}

function download(name: string, content: string) {
  const url = URL.createObjectURL(
    new Blob([content], { type: "application/json" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

export default function SupportNotes({
  data,
  onRefresh,
  onSubmit,
  onConnect,
}: {
  data: NotesData;
  onRefresh: () => void;
  onSubmit: () => void;
  onConnect: () => void;
}) {
  const run = data.run;
  const [filter, setFilter] = useState<Filter>("all");
  const [shown, setShown] = useState(100);
  const [draft, setDraft] = useState("");
  const [check, setCheck] = useState<Check | null>(null);
  const [checking, setChecking] = useState(false);
  const [saving, setSaving] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [batch, setBatch] = useState<{ checked: number; total: number; running: boolean } | null>(null);
  const stopBatch = useRef(false);
  useEffect(() => () => { stopBatch.current = true; }, []);

  const rows = useMemo(() => {
    const all = run?.results ?? [];
    return all.filter((r) =>
      filter === "all"
        ? true
        : filter === "leaving"
          ? r.intent === "explicit" || r.intent === "possible"
          : filter === "review"
            ? r.status === "unknown"
            : r.reason === filter,
    );
  }, [run, filter]);

  const identifyDraft = async () => {
    const text = draft.trim();
    setError("");
    if (!text) {
      setError("Type or paste a note first.");
      return;
    }
    setChecking(true);
    try {
      const hash = await sha256(text);
      const savedMatch = data.saved.find(
        (r) => r.input_sha256 === hash && validInterpretation(r, text),
      );
      if (savedMatch) {
        setCheck({
          status: "saved",
          label: savedMatch,
          reason: normalizeReason(savedMatch.reason),
          intent: savedMatch.cancel_intent as Intent,
          evidence: savedMatch.evidence,
          note: text,
          detail: `Matched a saved AI label (ticket ${savedMatch.ticket_id}). No AI call was needed.`,
        });
      } else if (data.canLabel) {
        const record = await data.interpretNote(
          {
            ticket_id: "CHECK",
            sub_id: "",
            date: "",
            category: "typed",
            free_text_note: text,
          },
        );
        const unknown = record.reason === "unknown" && record.cancel_intent === "unknown";
        setCheck({
          status: unknown ? "unknown" : "live",
          label: unknown ? undefined : record,
          reason: normalizeReason(record.reason),
          intent: record.cancel_intent as Intent,
          evidence: record.evidence,
          note: text,
          detail: unknown ? "The AI could not identify this note. You can add it to the review queue." : `Labelled live by ${record.model}. A person should still review it.`,
        });
      } else {
        setCheck({
          status: "unknown",
          reason: "unknown",
          intent: "unknown",
          evidence: "",
          note: text,
          detail:
            "No saved AI label matches this note, so it stays unknown. Turn on live AI to label it now, or add it to the review queue.",
        });
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setChecking(false);
    }
  };

  const labelRow = async (row: NoteResult) => {
    setError("");
    setBusyId(row.note.ticket_id);
    try {
      await data.labelLive(row.note);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusyId(null);
    }
  };

  const pending = run?.results.filter((row) => row.status === "unknown" && row.note.free_text_note.trim()).length ?? 0;
  const canBatch = data.canLabel;
  const identifyUnknown = async () => {
    stopBatch.current = false;
    setError("");
    setBatch({ checked: 0, total: pending, running: true });
    try {
      await data.labelUnknown((checked, total) => setBatch({ checked, total, running: true }), () => stopBatch.current);
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setBatch((previous) => previous && { ...previous, running: false });
    }
  };

  const filters: { id: Filter; label: string; count?: number }[] = [
    { id: "all", label: "All notes", count: run?.total },
    {
      id: "leaving",
      label: "May leave",
      count: run ? run.explicit + run.possible : undefined,
    },
    { id: "review", label: "Needs a person", count: run?.unknown },
    ...(run?.byReason ?? []).map((r) => ({
      id: r.reason as Filter,
      label: reasonNames[r.reason],
      count: r.count,
    })),
  ];

  const top = Math.max(1, ...(run?.byReason.map((r) => r.count) ?? [1]));

  return (
    <div className="notes-view">
      <div className="kpi-strip static" aria-label="Notes summary">
        <div>
          <span>Notes checked</span>
          <strong>{run ? number(run.total) : "…"}</strong>
          <small>
            {data.origin === "demo"
              ? "Example notes (synthetic)"
              : data.origin === "mixed"
                ? "Synthetic examples and your notes"
                : data.origin === "case"
                  ? "From the local case workspace"
                  : "From your submitted data"}
          </small>
        </div>
        <div>
          <span>Have AI labels</span>
          <strong>{run ? number(run.interpreted) : "…"}</strong>
          <small>Not yet checked by a person</small>
        </div>
        <div>
          <span>May leave</span>
          <strong className="kpi-alert">
            {run ? number(run.explicit + run.possible) : "…"}
          </strong>
          <small>
            {run ? `${run.explicit} say so, ${run.possible} might` : ""}
          </small>
        </div>
        <div>
          <span>Need a person</span>
          <strong>{run ? number(run.unknown) : "…"}</strong>
          <small>No saved AI label yet</small>
        </div>
      </div>

      <div className="notes-grid">
        <section className="card" aria-labelledby="check-heading">
          <div className="card-head">
            <h2 id="check-heading">
              <Sparkles size={18} aria-hidden="true" /> Identify a note
            </h2>
          </div>
          <label className="sr-only" htmlFor="check-note">
            Support note to identify
          </label>
          <textarea
            id="check-note"
            rows={4}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Paste a support note. Example: Customer asked how to move her number to another carrier."
          />
          <div className="card-actions">
            <button
              className="button primary"
              onClick={identifyDraft}
              disabled={checking || saving}
            >
              {checking ? (
                <LoaderCircle size={16} className="spinner" />
              ) : (
                <Sparkles size={16} />
              )}
              Identify
            </button>
            {check && (
              <button
                className="button secondary"
                disabled={saving}
                onClick={async () => {
                  setError("");
                  setSaving(true);
                  try {
                    await data.addTypedNote(check.note, check.label);
                    setCheck(null);
                    setDraft("");
                  } catch (error) {
                    setError((error as Error).message);
                  } finally {
                    setSaving(false);
                  }
                }}
              >
                Add to notes
              </button>
            )}
          </div>
          {check && (
            <div className="check-result" data-status={check.status}>
              <div className="check-labels">
                <span className="reason-chip">{reasonNames[check.reason]}</span>
                <IntentBadge intent={check.intent} />
              </div>
              {check.evidence && (
                <blockquote>
                  <Quote size={14} aria-hidden="true" />
                  {check.evidence}
                </blockquote>
              )}
              <p>{check.detail}</p>
            </div>
          )}
          {(error || data.analysisError) && (
            <p className="form-error" role="alert">
              {error || data.analysisError}
            </p>
          )}
        </section>

        <section className="card" aria-labelledby="reasons-heading">
          <div className="card-head">
            <h2 id="reasons-heading">Why customers got in touch</h2>
          </div>
          {run?.byReason.length ? (
            <ul className="bars">
              {run.byReason.map((r) => (
                <li key={r.reason}>
                  <button onClick={() => setFilter(r.reason)}>
                    <span>{reasonNames[r.reason]}</span>
                    <span className="bar">
                      <i style={{ width: `${(r.count / top) * 100}%` }} />
                    </span>
                    <b>{r.count}</b>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted-copy">No labelled notes yet.</p>
          )}
          <div className="live-ai">
            <h3>Review unknown notes</h3>
            <div className="card-actions">
              <button className="button primary" disabled={!canBatch || !pending || !!batch?.running || !!busyId}
                onClick={identifyUnknown}>
                <Sparkles size={16} aria-hidden="true" /> Identify all unknown
              </button>
              {batch?.running && <button className="button secondary" onClick={() => { stopBatch.current = true; }}>
                Stop batch
              </button>}
            </div>
            <p>
              {canBatch
                ? `${number(pending)} unknown notes with text. The batch may send one paid API request per note.`
                : "Saved labels stay available. Open Connectors for live AI options."}
            </p>
            {!canBatch && <button className="button secondary" onClick={onConnect}>Manage AI connection</button>}
            {batch && <p role="status">{number(batch.checked)} of {number(batch.total)} unknown notes checked.</p>}
            {data.localAnalysis && <p>Valid results are saved to <code>AI_Output/notes.json</code> and SQLite.</p>}
          </div>
        </section>
      </div>

      <section
        className="card notes-table-card"
        aria-labelledby="notes-heading"
      >
        <div className="card-head">
          <h2 id="notes-heading">All support notes</h2>
          <div className="card-head-actions">
            <button className="button secondary" onClick={onSubmit}>
              <Upload size={15} /> Submit notes
            </button>
            <button className="button secondary" onClick={onRefresh}>
              <RefreshCw size={15} /> Run refresh
            </button>
            <button
              className="button secondary"
              onClick={async () =>
                download("notes.json", await savedOutputsFile(data.saved))
              }
            >
              <Download size={15} /> Saved AI labels
            </button>
          </div>
        </div>
        <div className="chips" role="group" aria-label="Filter notes">
          {filters.map((f) => (
            <button
              key={f.id}
              aria-pressed={filter === f.id}
              onClick={() => { setFilter(f.id); setShown(100); }}
            >
              {f.label}
              {f.count !== undefined && <span>{f.count}</span>}
            </button>
          ))}
        </div>
        <div className="table-scroll">
          <table className="notes-table">
            <thead>
              <tr>
                <th>Note</th>
                <th>Reason</th>
                <th>Leaving?</th>
                <th>AI evidence</th>
                <th>
                  <span className="sr-only">Action</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.slice(0, shown).map((r) => (
                <tr key={r.note.ticket_id} data-status={r.status}>
                  <td>
                    <span className="note-text">
                      {r.note.free_text_note || <em>Empty note</em>}
                    </span>
                    <span className="note-meta">
                      {r.note.ticket_id} · {r.note.date || "No date"} ·{" "}
                      {r.note.category || "No category"}
                    </span>
                  </td>
                  <td>
                    <span className="reason-chip">{reasonNames[r.reason]}</span>
                  </td>
                  <td>
                    <IntentBadge intent={r.intent} />
                  </td>
                  <td className="evidence-cell">
                    {r.evidence ? (
                      <q>{r.evidence}</q>
                    ) : (
                      <span className="queue">{r.status === "unknown" ? "In the review queue" : "No excerpt needed"}</span>
                    )}
                    {r.source && (
                      <small>
                        {r.source === "live" ? "Live AI" : "Saved AI label"}
                        {r.model ? ` · ${r.model}` : ""}
                      </small>
                    )}
                  </td>
                  <td>
                    {r.status === "unknown" &&
                      data.canLabel &&
                      r.note.free_text_note && (
                        <button
                          className="text-button"
                          onClick={() => labelRow(r)}
                          disabled={busyId === r.note.ticket_id || !!batch?.running}
                        >
                          {busyId === r.note.ticket_id ? (
                            <LoaderCircle size={14} className="spinner" />
                          ) : (
                            <Sparkles size={14} />
                          )}
                          Label with AI
                        </button>
                      )}
                  </td>
                </tr>
              ))}
              {!rows.length && (
                <tr>
                  <td colSpan={5} className="empty-row">
                    No notes match this filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        {shown < rows.length && (
          <button className="button secondary" onClick={() => setShown(shown + 100)}>
            Show more notes
          </button>
        )}
      </section>
    </div>
  );
}
