import { useCallback, useEffect, useRef, useState } from "react";
import type { AnalysisSummary, Campaign, WorkspaceSnapshot } from "../data/contracts";
import { parseCampaignsCsv } from "./campaignImport";
import { parseLocalAnalysis } from "../data/local";
import { demoNotes, demoSavedOutputs } from "../data/demoNotes";
import { demoSnapshot } from "../data/demo";
import { analysisRequest, localAnalysisStatus, type AnalysisStatus } from "./localAnalysisBackend";
import {
  identify,
  interpretLive,
  mergeNotes,
  parseNotesCsv,
  parseSavedOutputs,
  type LiveSettings,
  type NotesRun,
  type SavedRecord,
  type SupportNote,
} from "./notes";

export type SourceKind = "notes" | "ai" | "campaigns" | "workspace";
export type NotesOrigin = "demo" | "mixed" | "submitted" | "case";
type LocalCaseNotes = { notes: SupportNote[]; records: SavedRecord[] };
export interface Source {
  id: string;
  name: string;
  kind: SourceKind;
  url: string;
  status: "new" | "ok" | "error";
  message?: string;
  pulledAt?: string;
}

export const refreshSteps = [
  "Restore the original demo data",
] as const;

export const rebuildSteps = [
  "Read the case files and submitted support notes",
  "Rebuild customer, campaign and audience outputs",
  "Open the rebuilt dashboard snapshot",
] as const;

export interface RefreshState {
  running: boolean;
  step: number;
  errors: string[];
  done?: { at: Date } & (
    { run: NotesRun; output?: never; analysis?: never } |
    { run?: never; output: string; analysis: AnalysisSummary }
  );
}

const SOURCES_KEY = "formosa-connected-sources";

function loadSources(): Source[] {
  try {
    const saved = JSON.parse(localStorage.getItem(SOURCES_KEY) ?? "[]");
    return Array.isArray(saved)
      ? saved.map((s) => ({ ...s, status: "new" as const, message: undefined }))
      : [];
  } catch {
    return [];
  }
}

/**
 * Notes, saved AI labels, connected sources and the refresh process.
 * Note text stays in memory and is never written to browser storage;
 * only connector names and links are remembered on this browser.
 */
export function useNotesData(
  onWorkspace: (s: WorkspaceSnapshot) => void,
  onCampaigns: (c: Campaign[]) => void,
) {
  const [notes, setNotes] = useState<SupportNote[]>(demoNotes);
  const [saved, setSaved] = useState<SavedRecord[]>([]);
  const [run, setRun] = useState<NotesRun | null>(null);
  const [live, setLive] = useState<LiveSettings | null>(null);
  const [localAnalysis, setLocalAnalysis] = useState(false);
  const [deepseekReady, setDeepseekReady] = useState(false);
  const [openrouterReady, setOpenrouterReady] = useState(false);
  const [analysisError, setAnalysisError] = useState("");
  const backend = useRef<Promise<AnalysisStatus | null> | null>(null);
  const [sources, setSources] = useState<Source[]>(loadSources);
  const [refresh, setRefresh] = useState<RefreshState>({
    running: false,
    step: -1,
    errors: [],
  });
  const quarantined = useRef(0);
  const demoReady = useRef<Promise<void> | null>(null);
  const caseNotes = useRef(new Set<SupportNote>());
  const state = useRef({ notes, saved });
  state.current = { notes, saved };

  useEffect(() => {
    try {
      localStorage.setItem(
        SOURCES_KEY,
        JSON.stringify(
          sources.map(({ id, name, kind, url }) => ({ id, name, kind, url })),
        ),
      );
    } catch {
      /* Sources still work for this visit without storage. */
    }
  }, [sources]);

  const applyNotes = useCallback(
    (incoming: SupportNote[], keepExamples = false) => {
      const current = state.current.notes;
      const base = keepExamples ? current : current.filter((note) => !demoNotes.includes(note));
      const merged = mergeNotes(base, incoming);
      quarantined.current = merged.quarantined;
      setNotes(merged.notes);
      state.current.notes = merged.notes;
      return merged;
    },
    [],
  );

  const addSaved = useCallback((records: SavedRecord[]) => {
    const key = (r: SavedRecord) => `${r.ticket_id}|${r.input_sha256}`;
    const map = new Map(state.current.saved.map((r) => [key(r), r]));
    for (const r of records) map.set(key(r), r);
    const next = [...map.values()];
    setSaved(next);
    state.current.saved = next;
    return records.length;
  }, []);

  const reidentify = useCallback(async () => {
    await demoReady.current;
    const { notes, saved } = state.current;
    const next = await identify(notes, saved, quarantined.current);
    if (notes === state.current.notes && saved === state.current.saved) setRun(next);
    return next;
  }, []);

  useEffect(() => {
    let alive = true;
    demoReady.current = demoSavedOutputs().then((records) => {
      if (alive) addSaved([...records, ...state.current.saved]);
    });
    void demoReady.current.then(() => {
      if (alive) void reidentify();
    });
    return () => {
      alive = false;
    };
  }, [addSaved, reidentify]);

  const resetNotes = useCallback(async (status?: AnalysisStatus) => {
    await demoReady.current;
    let local: LocalCaseNotes | undefined;
    let demoLabels: SavedRecord[] = [];
    if (status?.localNotes) {
      local = await analysisRequest<LocalCaseNotes>(status, "case-notes");
    } else if (status) {
      try {
        demoLabels = await analysisRequest<SavedRecord[]>(status, "demo-labels");
      } catch (error) {
        setAnalysisError((error as Error).message);
      }
    }
    const restored = local?.notes ?? demoNotes;
    const records = local?.records ?? [...await demoSavedOutputs(), ...demoLabels];
    caseNotes.current = new Set(local?.notes);
    quarantined.current = 0;
    setNotes(restored);
    setSaved(records);
    state.current = { notes: restored, saved: records };
    return reidentify();
  }, [reidentify]);

  useEffect(() => {
    let alive = true;
    backend.current = localAnalysisStatus().then(async (status) => {
      if (!alive || !status) return status;
      setLocalAnalysis(true);
      setDeepseekReady(status.deepseekReady === true);
      setOpenrouterReady(status.openrouterReady === true);
      try {
        if (status.ready) await analysisRequest(status, "reset-notes", {});
        if (alive) await resetNotes(status);
      } catch (error) {
        if (alive) setAnalysisError((error as Error).message);
      }
      return status;
    });
    return () => { alive = false; };
  }, [resetNotes]);

  const addNotes = useCallback(async (incoming: SupportNote[], keepExamples = false) => {
    const status = await backend.current;
    if (status) {
      const valid = mergeNotes([], incoming).notes;
      if (valid.length) await analysisRequest(status, "notes", valid);
    }
    return applyNotes(incoming, keepExamples);
  }, [applyNotes]);

  const addTypedNote = useCallback(async (text: string, label?: SavedRecord) => {
    const ticket_id = `TYPED-${crypto.randomUUID()}`;
    await addNotes([{
      ticket_id,
      sub_id: "",
      date: new Date().toISOString().slice(0, 10),
      category: "typed",
      free_text_note: text,
    }], true);
    if (label) addSaved([{ ...label, ticket_id }]);
    await reidentify();
  }, [addNotes, addSaved, reidentify]);

  const pull = useCallback(
    async (source: Source) => {
      const response = await fetch(source.url, { cache: "no-store" });
      if (!response.ok)
        throw new Error(
          `The link answered with an error (${response.status}).`,
        );
      const text = await response.text();
      if (source.kind === "notes")
        return (await addNotes(parseNotesCsv(text))).notes.length;
      if (source.kind === "ai")
        return addSaved(parseSavedOutputs(text).records);
      if (source.kind === "campaigns") {
        const campaigns = parseCampaignsCsv(text);
        onCampaigns(campaigns);
        return campaigns.length;
      }
      onWorkspace(parseLocalAnalysis(text));
      return 1;
    },
    [addNotes, addSaved, onWorkspace, onCampaigns],
  );

  const runRefresh = useCallback(async () => {
    const errors: string[] = [];
    setRefresh({ running: true, step: 0, errors });
    const status = await backend.current;
    if (status) {
      setRefresh({ running: true, step: 1, errors });
      try {
        const result = await analysisRequest<{ workspace: unknown; output: string }>(status, "refresh", {});
        const workspace = parseLocalAnalysis(JSON.stringify(result.workspace));
        if (!workspace.analysis) throw new Error("The rebuilt snapshot is missing its analysis summary.");
        setAnalysisError("");
        await resetNotes(status);
        onWorkspace(workspace);
        setRefresh({ running: false, step: rebuildSteps.length, errors,
          done: { at: new Date(), output: result.output, analysis: workspace.analysis } });
      } catch (error) {
        setRefresh({ running: false, step: 1, errors: [(error as Error).message] });
      }
      return;
    }
    const next = await resetNotes();
    onWorkspace(demoSnapshot);
    setRefresh({
      running: false,
      step: refreshSteps.length,
      errors,
      done: { at: new Date(), run: next },
    });
    return next;
  }, [resetNotes, onWorkspace]);

  const interpretNote = useCallback(async (note: SupportNote) => {
    const status = await backend.current;
    if (status) {
      const provider = live?.provider ?? (status.openrouterReady ? "openrouter" : "deepseek");
      if (provider === "anthropic") throw new Error("Choose OpenRouter or DeepSeek in the local dashboard.");
      return analysisRequest<SavedRecord>(status, "label-note", {
        ticket_id: note.ticket_id, text: note.free_text_note, provider,
        key: live?.key ?? "", model: live?.model ?? "",
      });
    }
    if (!live) throw new Error("Turn on live AI first.");
    return interpretLive(note, live);
  }, [live]);

  const labelLive = useCallback(
    async (note: SupportNote) => {
      const record = await interpretNote(note);
      addSaved([record]);
      await reidentify();
      return record;
    },
    [interpretNote, addSaved, reidentify],
  );

  const labelUnknown = useCallback(async (onProgress: (checked: number, total: number) => void, stopped: () => boolean) => {
    const startingNotes = state.current.notes;
    const pending = (run?.results ?? []).filter((row) => row.status === "unknown" && row.note.free_text_note.trim());
    const labelled: SavedRecord[] = [];
    onProgress(0, pending.length);
    try {
      for (const { note } of pending) {
        if (stopped() || state.current.notes !== startingNotes) break;
        labelled.push(await interpretNote(note));
        onProgress(labelled.length, pending.length);
      }
    } finally {
      if (labelled.length && state.current.notes === startingNotes) {
        addSaved(labelled);
        await reidentify();
      }
    }
  }, [run, interpretNote, addSaved, reidentify]);

  const resetDemo = useCallback(async () => {
    await resetNotes();
    setRefresh({ running: false, step: -1, errors: [] });
  }, [resetNotes]);

  const submittedNotes = notes.filter((note) => !demoNotes.includes(note));
  const origin: NotesOrigin = notes.some((note) => caseNotes.current.has(note)) ? "case"
    : submittedNotes.length === notes.length
    ? "submitted"
    : submittedNotes.length ? "mixed" : "demo";

  return {
    notes,
    localAnalysis,
    canLabel: localAnalysis ? (live ? live.provider !== "anthropic" : openrouterReady || deepseekReady) : !!live,
    analysisError,
    saved,
    origin,
    run,
    live,
    setLive,
    sources,
    setSources,
    refresh,
    runRefresh,
    addNotes,
    addTypedNote,
    addSaved,
    reidentify,
    labelLive,
    interpretNote,
    labelUnknown,
    resetDemo,
    pull,
  };
}

export type NotesData = ReturnType<typeof useNotesData>;
