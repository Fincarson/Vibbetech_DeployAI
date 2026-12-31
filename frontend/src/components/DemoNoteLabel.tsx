import { useEffect, useRef, useState } from "react";
import { parseNotesCsv, type DemoConnection } from "../lib/notes";

export type DemoLabel = { customer: number; date: string; leave_signal: string; reasons: string[] };
type NoteRecord = {
  model: string;
  label: Pick<DemoLabel, "leave_signal" | "reasons"> & { confidence: string; evidence: { label: string; quote: string }[] };
};

const sample = "ticket_id,sub_id,date,category,free_text_note\n" +
  "EXAMPLE_1,EXAMPLE_A,2026-06-25,Data,Customer may switch carriers because their data runs out every month.\n" +
  "EXAMPLE_2,EXAMPLE_B,2026-06-26,Billing,Customer asked when their next bill is due.\n";
const signals: Record<string, string> = {
  decided: "Decided to leave", considering: "Considering leaving", none: "No leave signal", unclear: "Needs human review",
};
const reasonNames: Record<string, string> = {
  price_value: "Price or value", competitor: "Competitor offer", contract_renewal: "Contract renewal",
  bill_problem: "Billing problem", billing_admin: "Billing administration", network: "Network issue",
  device_fault: "Device or SIM fault", device_upgrade: "Device upgrade", more_data: "Needs more data",
  prepaid_to_postpaid: "Move to a monthly plan", extra_line: "Extra line", travel: "Travel or roaming",
  cheaper_plan: "Wants a cheaper plan", life_event: "Life event", other: "Other reason",
};
const maxNotes = 25;

function download(name: string, text: string, type: string) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function DemoNoteLabel({ onLabels, onContinue, connection }: {
  onLabels: (labels: DemoLabel[]) => void; onContinue: () => void; connection?: DemoConnection | null;
}) {
  const [file, setFile] = useState<File>();
  const [progress, setProgress] = useState("");
  const [error, setError] = useState("");
  const [results, setResults] = useState<{ row: number; record?: NoteRecord }[]>([]);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  async function label(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file || request.current) return;
    const controller = new AbortController();
    request.current = controller;
    const { signal } = controller;
    setError("");
    setProgress("Reading the CSV…");
    setResults([]);
    onLabels([]);
    const accepted: DemoLabel[] = [];
    try {
      if (!file.name.toLowerCase().endsWith(".csv") || file.size > 128 * 1024) {
        throw new Error("Choose a CSV file up to 128 KB.");
      }
      const notes = parseNotesCsv(await file.text());
      if (!notes.length || notes.length > maxNotes) throw new Error(`Include 1 to ${maxNotes} fictional notes in the CSV.`);
      const tickets = new Set<string>();
      const customers = new Map<string, number>();
      const rows = notes.map((note, index) => {
        const date = new Date(note.date);
        if (!note.ticket_id || tickets.has(note.ticket_id) || !note.sub_id ||
            !Number.isFinite(+date) || date.toISOString().slice(0, 10) !== note.date ||
            !note.free_text_note || note.free_text_note.length > 600) {
          throw new Error(`Data row ${index + 1} needs a unique ticket ID, a customer ID, a YYYY-MM-DD date, and a note up to 600 characters.`);
        }
        tickets.add(note.ticket_id);
        if (!customers.has(note.sub_id)) customers.set(note.sub_id, customers.size);
        return { date: note.date, text: note.free_text_note, customer: customers.get(note.sub_id)! };
      });
      const statusResponse = await fetch("/api/engine/status", { signal });
      if (!statusResponse.ok) throw new Error("Live AI is unavailable in this preview.");
      const status = await statusResponse.json();
      if (!status.aiAvailable && !connection) throw new Error("Add an API key in Connectors to label this CSV.");
      for (const [index, row] of rows.entries()) {
        setProgress(`Labeling note ${index + 1} of ${rows.length}…`);
        const response = await fetch("/api/engine", {
          method: "POST", signal, headers: { "Content-Type": "application/json", "X-Campaign-Token": status.token },
          body: JSON.stringify({ note: row.text, connection: connection ?? undefined }),
        });
        const result = await response.json();
        if (!response.ok && response.status !== 422) throw new Error(result.error || "Could not finish labeling the CSV.");
        const record = result.record as NoteRecord | undefined;
        if (record) accepted.push({ customer: row.customer, date: row.date, leave_signal: record.label.leave_signal, reasons: record.label.reasons });
        setResults(previous => [...previous, { row: index + 1, record }]);
      }
    } catch (failure) {
      if (!signal.aborted) setError((failure as Error).message);
    } finally {
      if (!signal.aborted) {
        onLabels(accepted);
        setProgress("");
      }
      request.current = null;
    }
  }

  const records = results.flatMap(result => result.record ? [result.record] : []);
  return <form onSubmit={label} className="submit-typed">
    <label>Support notes CSV
      <input type="file" accept=".csv,text/csv" required disabled={!!progress} onChange={event => {
        setFile(event.target.files?.[0]);
        setResults([]);
        setError("");
        onLabels([]);
      }} />
    </label>
    <p className="hint">Upload up to {maxNotes} fictional notes. Only note text is sent for AI labeling. Use the offline app for real customer data.</p>
    <button className="button secondary" type="button" onClick={() => download("DEMO-support-notes.csv", sample, "text/csv")}>Download sample CSV</button>
    <button type="submit" className="button primary" disabled={!file || !!progress}>Label CSV with AI</button>
    {progress && <p role="status">{progress}</p>}
    {error && <p role="alert" className="form-error">{error}</p>}
    {results.length > 0 && <div>
      <p role="status">{records.length} labeled · {results.length - records.length} need review</p>
      <ul>{results.map(({ row, record }) => <li key={row}>Row {row} · {record ? signals[record.label.leave_signal] : "Unknown"}{record?.label.evidence.map(({ label, quote }) => <div key={label}>{label === "leave_signal" ? "Leave signal" : reasonNames[label]} · “{quote}”</div>)}</li>)}</ul>
      {records.length > 0 && !progress && <div className="card-actions">
        <button className="button primary" type="button" onClick={onContinue}>Continue to create campaign</button>
        <button className="button secondary" type="button" onClick={() => download("DEMO-note-labels.jsonl", records.map(record => JSON.stringify(record)).join("\n") + "\n", "application/x-ndjson")}>Download saved AI labels</button>
      </div>}
    </div>}
  </form>;
}
