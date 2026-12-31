import { useEffect, useRef, useState } from "react";
import type { Campaign, CampaignCopyPreview } from "../data/contracts";
import { parseCampaignProposals } from "../lib/campaignProposals";
import CampaignPreview from "./CampaignPreview";
import type { DemoLabel } from "./DemoNoteLabel";
import type { DemoConnection } from "../lib/notes";

const demoChannels = { retention: "Outbound Call", upsell: "SMS", winback: "SMS", acquire: "Google Search" };
type DemoGoal = keyof typeof demoChannels;
const demoIdeas: Record<DemoGoal, string> = {
  retention: "Check data needs before they switch",
  upsell: "Make room for weekend streaming",
  winback: "Help former customers bring their number back",
  acquire: "Move your number when starting a line",
};

type Result = { copySource?: "ai" | "template"; message?: string; verdict?: string; questions?: string[]; needsLiveRun?: boolean; error?: string;
  appliedNoteLabels?: number; preview?: CampaignCopyPreview | null; proposals?: unknown; files: { id: string; name: string; content?: string }[] };

export default function CampaignEngine({ onCampaigns, onOpenCampaigns, demo = false, demoLabels, connection }: {
  onCampaigns: (c: Campaign[]) => void; onOpenCampaigns: () => void; demo?: boolean; demoLabels?: DemoLabel[]; connection?: DemoConnection | null;
}) {
  const [setup, setSetup] = useState({ ready: false, token: "", savedAI: false, aiAvailable: false, aiProvider: "", message: "Checking the campaign engine…" });
  const [useAI, setUseAI] = useState(true);
  const [goal, setGoal] = useState<DemoGoal>("retention");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef({ body: "", id: "" });
  const [recentFiles, setRecentFiles] = useState<Result["files"]>([]);
  const [result, setResult] = useState<Result | null>(null);
  const aiAvailable = setup.aiAvailable || !!connection;
  const aiProvider = connection?.model ?? setup.aiProvider;
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/engine/status", { signal: controller.signal }).then(r => {
      if (!r.ok) throw new Error();
      return r.json();
    }).then(value => { setSetup(value); setRecentFiles(value.recentFiles || []); if (value.proposals) onCampaigns(parseCampaignProposals(JSON.stringify(value.proposals))); }).catch(() => setSetup(s => ({ ...s, message: "Open the combined offline app or sign in to the hosted campaign app. This static website can display exported proposals." })));
    return () => controller.abort();
  }, [onCampaigns]);
  const run = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setBusy(true); setError(""); setResult(null);
    const brief = Object.fromEntries(new FormData(event.currentTarget));
    const ai = aiAvailable && useAI;
    const body = JSON.stringify(demo ? { brief, ai, noteLabels: demoLabels, connection: ai ? connection ?? undefined : undefined } : brief);
    if (pending.current.body !== body) pending.current = { body, id: crypto.randomUUID().replaceAll("-", "") };
    try {
      const response = await fetch("/api/engine/brief", { method: "POST", headers: { "Content-Type": "application/json", "X-Campaign-Token": setup.token, "X-Campaign-Operation": pending.current.id }, body });
      const value: Result = await response.json();
      if (!response.ok || value.error) throw new Error(value.error || "The engine could not finish this brief.");
      if (value.proposals) {
        const plans = parseCampaignProposals(JSON.stringify(value.proposals));
        const plan = plans[0];
        if (plans.length === 1 && plan.proposal?.verdict === "pass" && value.verdict === "pass" && value.preview) {
          plan.copyPreview = value.preview;
        }
        onCampaigns(plans);
      }
      setResult(value);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  };
  const download = async (file: Result["files"][number]) => {
    try {
      let blob: Blob;
      if (demo && file.content) {
        const type = file.name.endsWith(".xlsx")
          ? "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          : file.name.endsWith(".json") ? "application/json" : "text/markdown";
        blob = new Blob([Uint8Array.from(atob(file.content), char => char.charCodeAt(0))], { type });
      } else {
        const response = await fetch(`/api/engine/files/${encodeURIComponent(file.id)}`, { headers: { "X-Campaign-Token": setup.token } });
        if (!response.ok) throw new Error("Reopen the saved pack from the campaign output folder printed by the Python launcher.");
        blob = await response.blob();
      }
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a"); a.href = url; a.download = file.name; a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) { setError((e as Error).message); }
  };
  return <div className="submit-typed">
    <p role="status">{setup.message}</p>
    {demo && <p className="hint">Demo only. Each run uses fictional customers and starts a fresh plan.</p>}
    {setup.ready && !demo && !setup.savedAI && <p>Saved AI interpretations are missing. Notes stay unknown and some audiences may be unavailable.</p>}
    <form onSubmit={run} className="submit-typed">
      <fieldset disabled={!setup.ready || busy} className="engine-fields">
        <label>Campaign ID<input name="brief_id" required pattern="[A-Za-z0-9_]{1,100}" maxLength={demo ? 95 : 100} defaultValue={demo ? "Demo_01" : undefined} placeholder="Care_pilot_01" /></label>
        <label>{demo ? "Demo brief date" : "Case brief date"}<input name="brief_date" type="date" required defaultValue="2026-07-01" /></label>
        <label>Goal<select name="objective" value={goal} onChange={event => setGoal(event.target.value as DemoGoal)}><option value="retention">Keep customers</option><option value="upsell">Offer an upgrade</option><option value="winback">Bring customers back</option><option value="acquire">Find new customers</option></select></label>
        <label>Channel{demo ? <input name="channel" value={demoChannels[goal]} readOnly /> : <select name="channel" defaultValue="Outbound Call">{["SMS", "LINE", "Email", "App Push", "Outbound Call", "Google Search", "Meta Ads", "LINE Ads", "Retail Promotion"].map(c => <option key={c}>{c}</option>)}</select>}</label>
        <label>Budget cap (NT$)<input name="budget_cap_twd" type="number" min="1" max="2500000" step="1" required defaultValue="500000" /></label>
        {demo && goal !== "acquire" ? <input name="media_spend_twd" type="hidden" value="" /> :
          <label>Paid media budget (NT$, paid channels only)<input name="media_spend_twd" type="number" min="0" max="2500000" step="1" defaultValue={demo ? 25000 : undefined} required={demo} /></label>}
        {demo ? <input type="hidden" name="single_minded_idea" value={demoIdeas[goal]} /> :
          <label>One campaign idea (eight words or fewer)<input name="single_minded_idea" required maxLength={200} placeholder="More data for customers who need it" /></label>}
        {demo && aiAvailable && <label className="check-label"><input type="checkbox" checked={useAI} onChange={event => setUseAI(event.target.checked)} /> Draft campaign wording with live AI{aiProvider ? ` (${aiProvider})` : ""}</label>}
        {demo && setup.ready && !aiAvailable && <p>Add a key in Connectors to draft with live AI. Template wording is available.</p>}
        {demo && !!demoLabels?.length && <p>{demoLabels.length} CSV labels will be considered for the demo audience, using the campaign date.</p>}
        <button type="submit" className="button primary">{busy ? "Checking the campaign…" : "Create campaign pack"}</button>
      </fieldset>
    </form>
    {!demo && <p className="hint">The case pilot uses July–September 2026. Offers and audiences follow the engine’s approved rules. Packs and shared reservations stay on the computer or private server running this app. Nothing is sent.</p>}
    {!busy && !result && <p className="hint">Once the brief passes its checks, Campaign preview appears here below the form.</p>}
    {busy && <p role="status">The first check can take a few minutes. Keep this app open.</p>}
    {result?.verdict === "pass" && result.preview && <CampaignPreview preview={result.preview} focusOnMount />}
    {result?.verdict === "pass" && result.proposals != null && (
      <button className="button secondary" onClick={onOpenCampaigns}>Open Campaigns</button>
    )}
    {result && <div role="status"><strong>{result.verdict === "pass" ? (demo ? "Demo plan added to Campaigns." : "Plan added to Campaigns. Review before sending.") : "This brief needs attention."}</strong><p>{result.message}</p>{demo && !!demoLabels?.length && <p>{result.appliedNoteLabels ?? 0} CSV labels dated before the brief were applied to the demo data.</p>}{result.copySource === "ai" && <p>The model drafted the wording. The engine checked it against the campaign rules.</p>}{result.questions?.map(q => <p key={q}>{q}</p>)}{result.needsLiveRun && <p>Template wording was used. Review the copy before approval.</p>}{result.files.map(f => <button key={f.id} className="button secondary" onClick={() => download(f)}>Download {f.name}</button>)}</div>}
    {recentFiles.length > 0 && <div><p>Recent saved packs. Review each pack’s checks.</p>{recentFiles.map(f => <button key={f.id} className="button secondary" onClick={() => download(f)}>Download {f.name}</button>)}</div>}
    {error && <p role="alert" className="form-error">{error}</p>}
  </div>;
}
