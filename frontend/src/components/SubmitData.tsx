import { useRef, useState } from "react";
import {
  BarChart3,
  Braces,
  FileSpreadsheet,
  FileUp,
  MessageSquarePlus,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import Dialog from "./Dialog";
import CampaignEngine from "./CampaignEngine";
import DemoNoteLabel, { type DemoLabel } from "./DemoNoteLabel";
import type { DemoConnection } from "../lib/notes";
import { parseLocalAnalysis } from "../data/local";
import type { WorkspaceSnapshot } from "../data/contracts";
import { parseNotesCsv, parseSavedOutputs } from "../lib/notes";
import { parseCampaignProposals } from "../lib/campaignProposals";
import { parseCampaignsCsv } from "../lib/campaignImport";
import type { Campaign } from "../data/contracts";
import type { NotesData } from "../lib/useNotesData";

type Kind = "notes" | "ai" | "campaigns" | "workspace" | "proposals" | "typed" | "engine" | "demo-note";

const kinds: {
  id: Kind;
  label: string;
  hint: string;
  accept?: string;
  icon: typeof FileUp;
}[] = [
  { id: "demo-note", label: "Upload support notes", hint: "Use live AI to label a CSV of fictional support notes.", icon: MessageSquarePlus },
  { id: "engine", label: "Create campaign", hint: "Run the Python engine on this computer. Passing plans appear in Campaigns; review the Excel pack before any send.", icon: Sparkles },
  {
    id: "notes",
    label: "Support notes export",
    hint: "The daily .csv export with ticket_id, sub_id, date, category and free_text_note.",
    accept: ".csv,text/csv",
    icon: FileSpreadsheet,
  },
  {
    id: "ai",
    label: "Saved AI labels",
    hint: "notes.json from the notebook or this dashboard. Notes it covers get labels without calling an AI.",
    accept: ".json,application/json",
    icon: Sparkles,
  },
  {
    id: "campaigns",
    label: "Campaign results",
    hint: "A .csv with campaign_id, month, channel, offer, objective, spend_twd, sent and revenue_twd (the campaigns.csv columns). Counts as credited only until tested.",
    accept: ".csv,text/csv",
    icon: BarChart3,
  },
  {
    id: "proposals",
    label: "Campaign proposals",
    hint: "proposals.json from the offline engine. Forecasts and reserved budgets stay separate from measured results.",
    accept: ".json,application/json",
    icon: FileSpreadsheet,
  },
  {
    id: "workspace",
    label: "Pipeline snapshot",
    hint: "workspace.json from run.py. Replaces the demo numbers with the case analysis.",
    accept: ".json,application/json",
    icon: Braces,
  },
  {
    id: "typed",
    label: "Type a note",
    hint: "Paste one support note to check it.",
    icon: MessageSquarePlus,
  },
];

const viewer = import.meta.env.VITE_CAMPAIGN_VIEWER === "1";
const availableKinds = viewer
  ? kinds.filter(k => k.id === "engine" || k.id === "proposals" || k.id === "demo-note").map(k =>
    k.id === "engine" ? { ...k, hint: "Run the campaign engine online using invented data." } : k)
  : kinds.filter(k => k.id !== "demo-note");

export default function SubmitData({
  data,
  demoConnection,
  onWorkspace,
  onCampaigns,
  onClose,
  onDone,
  initial = "notes",
}: {
  data: NotesData;
  demoConnection?: DemoConnection | null;
  onWorkspace: (s: WorkspaceSnapshot) => void;
  onCampaigns: (c: Campaign[]) => void;
  onClose: () => void;
  onDone: (message: string, goTo?: "notes" | "overview" | "campaigns") => void;
  initial?: Kind;
}) {
  const [kind, setKind] = useState<Kind>(viewer ? "demo-note" : initial);
  const [demoLabels, setDemoLabels] = useState<DemoLabel[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState("");
  const [drag, setDrag] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const current = availableKinds.find((k) => k.id === kind)!;

  const accept = async (file: File) => {
    setError("");
    setBusy(true);
    try {
      if (file.size > 10 * 1024 * 1024) throw new Error("Choose a file smaller than 10 MB.");
      const content = await file.text();
      if (kind === "notes") {
        const { notes, quarantined } = await data.addNotes(parseNotesCsv(content));
        await data.reidentify();
        onDone(
          `${notes.length} notes ready${quarantined ? `, ${quarantined} with duplicate IDs set aside` : ""}. Review them in Support notes.`,
          "notes",
        );
      } else if (kind === "ai") {
        const count = data.addSaved(parseSavedOutputs(content).records);
        await data.reidentify();
        onDone(`${count} saved AI labels added.`, "notes");
      } else if (kind === "proposals") {
        const campaigns = parseCampaignProposals(content);
        onCampaigns(campaigns);
        onDone(`${campaigns.length} proposals added. No campaigns were sent.`, "campaigns");
      } else if (kind === "campaigns") {
        const campaigns = parseCampaignsCsv(content);
        onCampaigns(campaigns);
        onDone(
          `${campaigns.length} campaigns added as credited only.`,
          "campaigns",
        );
      } else {
        onWorkspace(parseLocalAnalysis(content));
        onDone(
          "Pipeline snapshot opened. The numbers now come from it.",
          "overview",
        );
      }
    } catch (e) {
      setError(
        e instanceof SyntaxError
          ? "This file could not be read. Check that it is the right type."
          : (e as Error).message,
      );
    } finally {
      setBusy(false);
    }
  };

  const submitTyped = async () => {
    const note = text.trim();
    if (!note) {
      setError("Type or paste a note first.");
      return;
    }
    setError("");
    setBusy(true);
    try {
      await data.addTypedNote(note);
      onDone(
        data.live
          ? "Note added. Use Label with AI to identify it."
          : "Note added. It is in the review queue until it has an AI label.",
        "notes",
      );
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog title={viewer ? "Try an AI campaign" : "Submit data"} onClose={onClose}>
      <div className="submit">
        {viewer && <p className="submit-hint">1. Upload a support-notes CSV · 2. Create a campaign pack · 3. Review the campaign preview.</p>}
        <div
          className="submit-kinds"
          role="tablist"
          aria-label="What are you adding?"
        >
          {availableKinds.map((k) => (
            <button
              key={k.id}
              role="tab"
              aria-selected={kind === k.id}
              className={kind === k.id ? "active" : ""}
              onClick={() => {
                setKind(k.id);
                setError("");
              }}
            >
              <k.icon size={20} aria-hidden="true" />
              <span>{k.label}</span>
            </button>
          ))}
        </div>
        <p className="submit-hint">{viewer && kind === "engine" ? "Choose a goal and budget for the demo campaign." : current.hint}</p>
        {viewer && kind === "proposals" && <p className="submit-hint">Your aggregate proposal file stays in this browser.</p>}
        {kind === "engine" ? <CampaignEngine onCampaigns={onCampaigns} onOpenCampaigns={() => onDone("Campaign draft added.", "campaigns")} demo={viewer} demoLabels={demoLabels} connection={demoConnection} /> :
          kind === "demo-note" ? <DemoNoteLabel onLabels={setDemoLabels} onContinue={() => setKind("engine")} connection={demoConnection} /> : kind === "typed" ? (
          <div className="submit-typed">
            <label className="sr-only" htmlFor="typed-note">
              Support note
            </label>
            <textarea
              id="typed-note"
              rows={5}
              value={text}
              placeholder="Example: Customer asked how to move her number to another carrier."
              onChange={(e) => setText(e.target.value)}
            />
            <button className="button primary" onClick={submitTyped}>
              Add note
            </button>
          </div>
        ) : (
          <button
            type="button"
            className={`dropzone ${drag ? "drag" : ""}`}
            onClick={() => input.current?.click()}
            onDragOver={(e) => {
              e.preventDefault();
              setDrag(true);
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDrag(false);
              const file = e.dataTransfer.files[0];
              if (file) accept(file);
            }}
            disabled={busy}
          >
            {busy ? (
              <RefreshCw className="spinner" size={28} aria-hidden="true" />
            ) : (
              <FileUp size={28} aria-hidden="true" />
            )}
            <strong>
              {busy ? "Reading the file…" : "Drop a file here or choose one"}
            </strong>
            <span>The file stays in this browser. Nothing is uploaded.</span>
          </button>
        )}
        <input
          ref={input}
          type="file"
          hidden
          accept={current.accept}
          aria-label={`Choose ${current.label}`}
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) accept(file);
            e.target.value = "";
          }}
        />
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
      </div>
    </Dialog>
  );
}
