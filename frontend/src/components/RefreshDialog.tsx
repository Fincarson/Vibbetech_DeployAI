import { useEffect, useRef } from "react";
import {
  Check,
  LoaderCircle,
  TriangleAlert,
} from "lucide-react";
import Dialog from "./Dialog";
import { rebuildSteps, refreshSteps, type NotesData } from "../lib/useNotesData";
import { number } from "../lib/analysis";

export default function RefreshDialog({
  data,
  onClose,
}: {
  data: NotesData;
  onClose: () => void;
}) {
  const started = useRef(false);
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    data.runRefresh();
  }, [data]);
  const { refresh } = data;
  const done = refresh.done;
  const steps = data.localAnalysis ? rebuildSteps : refreshSteps;

  return (
    <Dialog title="Run the refresh" onClose={onClose}>
      <div className="refresh">
        <p className="refresh-lede">
          {data.localAnalysis
            ? "Rebuild from the case files and the submitted notes CSV. The upload is cleared after a successful refresh."
            : "Restore the original demo data and clear submitted support notes in this tab."}
        </p>
        <ol className="refresh-steps">
          {steps.map((label, i) => {
            const state =
              !refresh.running && refresh.errors.length > 0 && refresh.step === i
                ? "error"
                : refresh.step > i
                ? "done"
                : refresh.step === i
                  ? "active"
                  : "todo";
            return (
              <li key={label} data-state={state}>
                <span className="refresh-dot" aria-hidden="true">
                  {state === "done" ? (
                    <Check size={14} />
                  ) : state === "error" ? (
                    <TriangleAlert size={14} />
                  ) : state === "active" ? (
                    <LoaderCircle size={14} className="spinner" />
                  ) : (
                    i + 1
                  )}
                </span>
                <span>{label}</span>
              </li>
            );
          })}
        </ol>
        {refresh.errors.map((e) => (
          <p className="form-error" role="alert" key={e}>
            <TriangleAlert size={15} aria-hidden="true" /> {e}
          </p>
        ))}
        {done && (!data.localAnalysis || done.output) && (
          <div className="refresh-result" role="status">
            <div>
              <strong>{number(done.analysis?.notesTotal ?? done.run?.total ?? 0)}</strong>
              <span>notes checked</span>
            </div>
            <div>
              <strong>{number(done.analysis?.notesInterpreted ?? done.run?.interpreted ?? 0)}</strong>
              <span>have AI labels</span>
            </div>
            <div>
              <strong>{number(done.analysis?.notesUnknown ?? done.run?.unknown ?? 0)}</strong>
              <span>need a person</span>
            </div>
            {done.run && <div>
              <strong>{number(done.run.explicit + done.run.possible)}</strong>
              <span>may leave</span>
            </div>}
          </div>
        )}
        {done?.output && <p role="status">Rebuild complete. Results saved in <code>{done.output}</code>.</p>}
        <div className="dialog-actions">
          <button
            className="button primary"
            onClick={onClose}
            disabled={refresh.running}
          >
            {refresh.running ? "Refreshing…" : "Done"}
          </button>
        </div>
      </div>
    </Dialog>
  );
}
