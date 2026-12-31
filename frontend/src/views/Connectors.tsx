import { useState } from "react";
import {
  CircleCheck,
  CircleAlert,
  CircleDashed,
  FolderInput,
  Headset,
  KeyRound,
  Link2,
  LoaderCircle,
  Mail,
  Megaphone,
  MessageCircle,
  MessageSquareText,
  ReceiptText,
  RefreshCw,
  Search,
  Trash2,
} from "lucide-react";
import type { Source, SourceKind, NotesData } from "../lib/useNotesData";
import { defaultModels, type DemoConnection, type Provider } from "../lib/notes";

const kindNames: Record<SourceKind, string> = {
  notes: "Support notes (.csv)",
  ai: "Saved AI labels (.json)",
  campaigns: "Campaign results (.csv)",
  workspace: "Pipeline snapshot (.json)",
};

const channels = [
  {
    name: "Google Ads",
    icon: Search,
    brings: "Spend, clicks and conversions per campaign",
    lands: "Campaigns",
  },
  {
    name: "Meta Ads",
    icon: Megaphone,
    brings: "Spend, reach and conversions per campaign",
    lands: "Campaigns",
  },
  {
    name: "LINE Official Account",
    icon: MessageCircle,
    brings: "Messages sent, opens and clicks",
    lands: "Campaigns",
  },
  {
    name: "SMS gateway",
    icon: MessageSquareText,
    brings: "Messages sent and delivered",
    lands: "Campaigns",
  },
  {
    name: "Email platform",
    icon: Mail,
    brings: "Sends, opens and clicks",
    lands: "Campaigns",
  },
  {
    name: "Customer care desk",
    icon: Headset,
    brings: "The daily support-notes export",
    lands: "Support notes",
  },
  {
    name: "Billing and CRM",
    icon: ReceiptText,
    brings: "Plans, bills, churn dates and consent",
    lands: "Customers, Pilot plan",
  },
];

type HostedSettings = { connection: DemoConnection | null; setConnection: (value: DemoConnection | null) => void };

function AiConnection({ data, hosted, onStartDemo }: { data: NotesData; hosted?: HostedSettings; onStartDemo?: () => void }) {
  const [provider, setProvider] = useState<Provider>(data.live?.provider ?? "openrouter");
  const [model, setModel] = useState(data.live?.model ?? defaultModels.openrouter);
  const [modelChoice, setModelChoice] = useState(defaultModels.openrouter);
  const [key, setKey] = useState("");
  const mismatch = key.trim().startsWith("sk-or-") && provider !== "openrouter";
  const invalidHostedKey = !!hosted && !!key.trim() && !/^sk-or-v1-[A-Za-z0-9]{32,128}$/.test(key.trim());
  const active = hosted ? hosted.connection : data.live;
  const selectedModel = hosted && modelChoice !== "custom" ? modelChoice : model.trim();

  return (
    <section className="card" aria-labelledby="ai-connection-heading">
      <div className="card-head">
        <h2 id="ai-connection-heading"><KeyRound size={18} aria-hidden="true" /> AI connection</h2>
      </div>
      {active ? (
        <>
          <p className="card-lede">Selected model: {active.model}. The key stays in memory for this tab.</p>
          <button className="button secondary" onClick={() => hosted ? hosted.setConnection(null) : data.setLive(null)}>Turn off</button>
        </>
      ) : (
        <form onSubmit={event => {
          event.preventDefault();
          if (mismatch || invalidHostedKey || !key.trim() || !selectedModel) return;
          const connection = { key: key.trim(), model: selectedModel };
          if (hosted) hosted.setConnection(connection);
          else data.setLive({ provider, ...connection });
          setKey("");
        }}>
          <p className="card-lede">{hosted ? "Use your OpenRouter key for fictional notes and campaign drafts. The key stays in memory for this tab." : "Connect a provider to label new support notes. Saved labels work offline. Your key stays in memory for this visit."}</p>
          <div className="live-form">
            {!hosted && <label>
              Service
              <select value={provider} onChange={event => {
                const next = event.target.value as Provider;
                setProvider(next);
                setModel(defaultModels[next]);
              }}>
                {!data.localAnalysis && <option value="anthropic">Claude (Anthropic)</option>}
                <option value="deepseek">DeepSeek</option>
                <option value="openrouter">OpenRouter</option>
              </select>
            </label>}
            {hosted && <label>Model
              <select value={modelChoice} onChange={event => setModelChoice(event.target.value)}>
                <option value={defaultModels.openrouter}>DeepSeek V4.1 Flash</option>
                <option value="deepseek/deepseek-v3.2">DeepSeek V3.2</option>
                <option value="custom">Custom OpenRouter model</option>
              </select>
            </label>}
            {(!hosted || modelChoice === "custom") && <label>{hosted ? "Model ID" : "Model"}
              <input value={model} onChange={event => setModel(event.target.value)} required />
            </label>}
            <label className="wide">
              API key
              <input type="password" autoComplete="off" value={key} onChange={event => setKey(event.target.value)} required />
            </label>
          </div>
          {mismatch && <p role="alert" className="form-error">Choose OpenRouter for this key.</p>}
          {invalidHostedKey && <p role="alert" className="form-error">Enter an OpenRouter API key.</p>}
          <button className="button secondary" disabled={mismatch || invalidHostedKey || !key.trim() || !selectedModel}>{hosted ? "Use API key" : "Enable live labeling"}</button>
        </form>
      )}
      {onStartDemo && <div className="card-actions"><button className="button secondary" onClick={onStartDemo}>Open AI walkthrough</button></div>}
    </section>
  );
}

export default function Connectors({
  data,
  onRefresh,
  onOpenAnalysis,
  onStartDemo,
  hosted,
}: {
  data: NotesData;
  onRefresh: () => void;
  onOpenAnalysis: () => void;
  onStartDemo?: () => void;
  hosted?: HostedSettings;
}) {
  const [name, setName] = useState("");
  const [kind, setKind] = useState<SourceKind>("notes");
  const [url, setUrl] = useState("");
  const [testing, setTesting] = useState(false);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  const connect = async () => {
    setError("");
    let parsed: URL;
    try {
      parsed = new URL(url.trim());
    } catch {
      setError("Paste a full link that starts with https://");
      return;
    }
    if (parsed.protocol !== "https:") {
      setError("Use an https:// link.");
      return;
    }
    const source: Source = {
      id: `src-${Date.now().toString(36)}`,
      name: name.trim() || kindNames[kind],
      kind,
      url: parsed.toString(),
      status: "new",
    };
    setTesting(true);
    try {
      await data.pull(source);
      await data.reidentify();
      data.setSources([
        ...data.sources,
        { ...source, status: "ok", pulledAt: new Date().toISOString() },
      ]);
      setName("");
      setUrl("");
    } catch (e) {
      setError(
        e instanceof TypeError
          ? "The link could not be read from the browser. It must be public and allow downloads (for Google Sheets: File, Share, Publish to web, CSV)."
          : (e as Error).message,
      );
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="connectors">
      <AiConnection data={data} hosted={hosted} onStartDemo={onStartDemo} />
      <section className="card" aria-labelledby="analysis-files-heading">
        <div className="card-head">
          <h2 id="analysis-files-heading"><FolderInput size={18} aria-hidden="true" /> Analysis files</h2>
        </div>
        <p className="card-lede">Optional. Open the team's workspace.json to load Python results and see where the dashboard figures came from.</p>
        <button className="button secondary" onClick={onOpenAnalysis}>Open analysis files</button>
      </section>
      <section className="card" aria-labelledby="link-heading">
        <div className="card-head">
          <h2 id="link-heading">
            <Link2 size={18} aria-hidden="true" /> Connect by link
          </h2>
          {data.sources.length > 0 && (
            <button className="button secondary" onClick={onRefresh}>
              <RefreshCw size={15} /> Pull all now
            </button>
          )}
        </div>
        <p className="card-lede">
          Point the dashboard at a file that updates itself, such as a Google
          Sheet published as CSV or a daily export link. Every refresh pulls the
          latest version.
        </p>
        <div className="connect-form">
          <label>
            Name
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Daily care notes"
            />
          </label>
          <label>
            What it contains
            <select
              value={kind}
              onChange={(e) => setKind(e.target.value as SourceKind)}
            >
              {(Object.keys(kindNames) as SourceKind[]).map((k) => (
                <option key={k} value={k}>
                  {kindNames[k]}
                </option>
              ))}
            </select>
          </label>
          <label className="wide">
            Link
            <input
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://docs.google.com/spreadsheets/d/e/…/pub?output=csv"
              inputMode="url"
            />
          </label>
          <button
            className="button primary"
            onClick={connect}
            disabled={testing || !url.trim()}
          >
            {testing ? <LoaderCircle size={16} className="spinner" /> : null}
            {testing ? "Checking…" : "Connect"}
          </button>
        </div>
        <p className="fine-print">
          Links are remembered on this browser only. Don't paste links that
          contain passwords or private keys.
        </p>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        {data.sources.length > 0 && (
          <ul className="source-list">
            {data.sources.map((s) => (
              <li key={s.id} data-status={s.status}>
                {s.status === "ok" ? (
                  <CircleCheck size={18} aria-hidden="true" />
                ) : s.status === "error" ? (
                  <CircleAlert size={18} aria-hidden="true" />
                ) : (
                  <CircleDashed size={18} aria-hidden="true" />
                )}
                <div>
                  <strong>{s.name}</strong>
                  <span>
                    {kindNames[s.kind]} ·{" "}
                    {s.status === "ok" && s.pulledAt
                      ? `Pulled ${new Date(s.pulledAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`
                      : s.status === "error"
                        ? s.message
                        : "Pulls on the next refresh"}
                  </span>
                </div>
                <button
                  className="icon-button"
                  aria-label={`Remove ${s.name}`}
                  onClick={() =>
                    data.setSources(data.sources.filter((x) => x.id !== s.id))
                  }
                >
                  <Trash2 size={16} />
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="channels-heading">
        <div className="section-head">
          <h2 id="channels-heading">Marketing channels</h2>
          <p>
            Direct connections need a private login for each service, which this
            website can't keep safe on its own. Each one needs a small server
            connector. Until then, export the report to a sheet and connect it
            by link.
          </p>
        </div>
        <div className="channel-grid">
          {channels.map((c) => (
            <article className="card channel" key={c.name}>
              <div className="channel-top">
                <span className="channel-icon" aria-hidden="true">
                  <c.icon size={20} />
                </span>
                <span className="channel-status">Needs a server connector</span>
              </div>
              <h3>{c.name}</h3>
              <p>{c.brings}</p>
              <span className="channel-lands">Shows up in {c.lands}</span>
              <button
                className="text-button"
                aria-expanded={open === c.name}
                onClick={() => setOpen(open === c.name ? null : c.name)}
              >
                How to connect
              </button>
              {open === c.name && (
                <ol className="channel-steps">
                  <li>
                    Today: schedule a daily export of {c.name} into a Google
                    Sheet, publish it as CSV and connect the link above.
                  </li>
                  <li>
                    Later: a developer adds a server connector that signs in to{" "}
                    {c.name} and writes the same columns automatically.
                  </li>
                </ol>
              )}
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}
