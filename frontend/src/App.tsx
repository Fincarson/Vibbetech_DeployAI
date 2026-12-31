import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import {
  ArrowDown,
  ArrowDownToLine,
  ArrowRight,
  BarChart3,
  Cable,
  Check,
  CircleHelp,
  Command,
  Database,
  FlaskConical,
  Info,
  Link2,
  LayoutDashboard,
  LoaderCircle,
  Menu,
  MessageSquareText,
  Moon,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Sun,
  Upload,
  Users,
  X,
} from "lucide-react";
import type {
  Campaign,
  GoalFilter,
  View,
  WorkspaceSnapshot,
} from "./data/contracts";
import { demoRepository } from "./data/demo";
import { applyTheme, initialTheme } from "./data/theme";
import {
  campaignCsv,
  exposureUnit,
  filterCampaigns,
  goalNames,
  money,
  number,
  summarize,
} from "./lib/analysis";
import CampaignBoard from "./components/CampaignBoard";
import CampaignPreview from "./components/CampaignPreview";
import { campaignLane } from "./lib/campaignPerformance";
import CampaignTable from "./components/CampaignTable";
import {
  campaignCertainty,
  certaintyHelp,
  certaintyLabel,
} from "./lib/briefing";
import Dialog from "./components/Dialog";
import MarketingOverview from "./views/MarketingOverview";
import SupportNotes from "./views/SupportNotes";
import PixelBackdrop from "./components/PixelBackdrop";
import Connectors from "./views/Connectors";
import SubmitData from "./components/SubmitData";
import RefreshDialog from "./components/RefreshDialog";
import { useNotesData } from "./lib/useNotesData";
import type { DemoConnection } from "./lib/notes";
import { mergeCampaigns } from "./lib/campaignImport";
import Customers from "./views/CustomerSignals";
const DataWorkspace = lazy(() => import("./views/DataWorkspace"));
const PilotPlanner = lazy(() => import("./views/PilotPlanner"));
const campaignViewer = import.meta.env.VITE_CAMPAIGN_VIEWER === "1";

const nav = [
  {
    id: "overview",
    label: "Dashboard",
    icon: LayoutDashboard,
    group: "marketing",
  },
  { id: "campaigns", label: "Campaigns", icon: BarChart3, group: "marketing" },
  { id: "customers", label: "Customers", icon: Users, group: "marketing" },
  {
    id: "notes",
    label: "Support notes",
    icon: MessageSquareText,
    group: "marketing",
  },
  {
    id: "experiments",
    label: "Pilot plan",
    icon: FlaskConical,
    group: "marketing",
  },
  { id: "connectors", label: "Connectors", icon: Cable, group: "data" },
] as const;
/** Labels under the icons when the sidebar is collapsed. */
const shortLabels: Partial<Record<View, string>> = {
  notes: "Notes",
  experiments: "Pilot",
};
const groups = [
  { id: "marketing", label: "Marketing" },
  { id: "data", label: "Setup" },
] as const;
const titles: Record<View, [string, string]> = {
  overview: [
    "Marketing analytics",
    "How retention and campaigns are doing, and what to do next.",
  ],
  campaigns: [
    "Campaigns",
    "Which campaigns made money after their costs, which lost money, and which have not been tested yet.",
  ],
  customers: [
    "Customers",
    "Groups of customers who need a decision: who to help, who to offer more, and who to leave alone.",
  ],
  notes: [
    "Support notes",
    "AI reads each note for why the customer got in touch and whether they may leave. Notes without a saved label wait for a person.",
  ],
  experiments: [
    "Pilot plan",
    "Design the 90-day retention test: what it costs, when it pays back, and whether it can show a real effect.",
  ],
  connectors: [
    "Connectors",
    "Manage your AI connection, data sources, and optional analysis files.",
  ],
  workspace: [
    "Analysis files",
    "Open the Python pipeline’s workspace.json to see the results behind the dashboard.",
  ],
};
function initialView(): View {
  const route = window.location.hash.slice(1);
  return route === "workspace" || nav.some((n) => n.id === route) ? (route as View) : "overview";
}

function GettingStarted({ onStart }: { onStart: () => void }) {
  const steps = campaignViewer ? [
    ["Label support notes", "Upload a CSV and review the evidence behind its labels."],
    ["Create a campaign pack", "Use the accepted labels as campaign context and let AI draft the wording."],
    ["Review the campaign", "Check the target, offer, and exact message before deciding whether to test it."],
  ] : [
    ["Upload support notes", "Choose the latest support-notes CSV export."],
    ["Review and refresh", "Review saved labels and unknown notes, then run the refresh."],
    ["Review a campaign", "Open Create campaign and check the audience, offer and wording."],
  ];
  return (
    <section className="getting-started" aria-labelledby="getting-started-heading">
      <div className="getting-started-head">
        <div>
          <span className="eyebrow">Start here</span>
          <h2 id="getting-started-heading">Review a retention campaign</h2>
          <p>{campaignViewer ? "Upload a fictional support-notes CSV, then use AI to label it and draft a campaign." : "Import the latest support notes and review which customers need attention."}</p>
        </div>
        <button className="button primary" onClick={onStart}>
          {campaignViewer ? "Start walkthrough" : "Upload support notes"} <ArrowRight size={16} aria-hidden="true" />
        </button>
      </div>
      <ol role="list">
        {steps.map(([title, detail], index) => (
          <li key={title}>
            <span aria-hidden="true">{index + 1}</span>
            <div><strong>{title}</strong><p>{detail}</p></div>
          </li>
        ))}
      </ol>
    </section>
  );
}

function Allocation({ campaigns }: { campaigns: Campaign[] }) {
  const total = summarize(campaigns).spend;
  const items = (["retention", "upsell", "acquisition"] as const).map(
    (goal) => ({
      goal,
      amount: campaigns
        .filter((c) => c.goal === goal)
        .reduce((sum, c) => sum + c.spend, 0),
    }),
  );
  return (
    <section className="panel allocation-panel">
      <div className="panel-heading">
        <div>
          <h2>Budget allocation</h2>
          <p>
            {campaigns.some((c) => c.origin === "analysis")
              ? "Historical spend by objective"
              : "Illustrative spend by objective"}
          </p>
        </div>
      </div>
      <div className="allocation-total">
        <span>Total allocated</span>
        <strong className="sensitive">{money(total, true)}</strong>
      </div>
      <div className="allocation-list">
        {items.map((i) => (
          <div key={i.goal}>
            <span>
              <i className={`dot ${i.goal}`} />
              {goalNames[i.goal]}
            </span>
            <strong className="sensitive">
              {money(i.amount, true)}
              <small>{total ? Math.round((i.amount / total) * 100) : 0}%</small>
            </strong>
            <div className="allocation-track">
              <i
                className={i.goal}
                style={{ width: `${total ? (i.amount / total) * 100 : 0}%` }}
              />
            </div>
          </div>
        ))}
      </div>
      <p className="allocation-scope">
        Amounts include offers, sending, media and creative.
      </p>
    </section>
  );
}

function CampaignDetail({
  campaign,
  close,
}: {
  campaign: Campaign;
  close: () => void;
}) {
  const certainty = campaignCertainty(campaign);
  const isCase = campaign.origin === "analysis";
  return (
    <Dialog title="Campaign record" onClose={close} drawer>
      <div className="drawer-content">
        <h3 className="drawer-title">{campaign.name}</h3>
        <p className="drawer-meta">
          {goalNames[campaign.goal]} · {campaign.channel} · {campaign.id}
        </p>
        <div className="drawer-tags">
          <span className="certainty" data-certainty={certainty}>
            {certaintyLabel(campaign)}
          </span>
          <span className="data-flag">
            {campaign.copyPreview?.demo ? "Demo proposal" : campaign.proposal ? "Offline proposal" : isCase ? "Case analysis" : "Demo data (synthetic)"}
          </span>
        </div>
        {campaign.copyPreview && <CampaignPreview preview={campaign.copyPreview} />}
        <p className="drawer-lede">{certaintyHelp[certainty]}</p>
        <div className="detail-pair">
          <div>
            <span>
              {exposureUnit(campaign).replace(/^./, (letter) =>
                letter.toUpperCase(),
              )}
            </span>
            <strong className="sensitive">{number(campaign.audience)}</strong>
          </div>
          <div>
            <span>{campaign.proposal ? "Budget reserved (not spent)" : "Campaign cost"}</span>
            <strong className="sensitive">{money(campaign.proposal?.reserved ?? campaign.spend)}</strong>
          </div>
        </div>
        <div className="detail-pair">
          <div>
            <span>Result after costs</span>
            <strong className="sensitive">
              {certainty === "tested"
                ? money(campaign.incrementalMargin)
                : "Not measured yet"}
            </strong>
          </div>
          <div>
            <span>Extra conversions vs. held-back group</span>
            <strong className="sensitive">
              {certainty === "tested" && campaign.lift !== null
                ? `${(campaign.lift * 100).toFixed(1)} per 100`
                : "Not measured yet"}
            </strong>
          </div>
        </div>
        {campaign.proposal && (
          <div className="connection-note">
            <div>
              <strong>Forecast after costs: {money(campaign.proposal.base)}</strong>
              <p>Low {money(campaign.proposal.low)} · High {money(campaign.proposal.high)}. Assumptions, not measured profit.</p>
              <p>Engine checks reported: {campaign.proposal.verdict}. Review the Excel pack before any send.</p>
              <p>Planned sends: {campaign.proposal.firstSend} to {campaign.proposal.lastSend}.</p>
            </div>
          </div>
        )}
        {campaign.holdout?.interval && (
          <div className="connection-note">
            <Info size={17} />
            <div>
              <strong>Likely range (95%)</strong>
              <p className="sensitive">
                {money(campaign.holdout.interval[0])} to{" "}
                {money(campaign.holdout.interval[1])}
              </p>
              {campaign.holdout.sparse && (
                <p>Few customers responded, so this range is a rough guide.</p>
              )}
            </div>
          </div>
        )}
        <div className="notice">
          <Info size={17} />
          <p>
            {campaign.proposal
              ? "This proposal uses historical inputs and planning assumptions. Its forecast is not a measured campaign result."
              : isCase
              ? "Computed from synthetic case records over complete 30-day windows. These estimates do not prove a retention effect or pick an offer for any one customer."
              : "This is an interface example. These are not measured results and not a recommendation to launch."}
          </p>
        </div>
        <h4>What to look into</h4>
        <p className="body-copy">{campaign.note}</p>
        <h4>Before deciding, check</h4>
        <ul className="check-list">
          <li>
            <Check size={15} />
            Who was meant to receive it, decided before sending
          </li>
          <li>
            <Check size={15} />A fair comparison group and a complete results
            window
          </li>
          <li>
            <Check size={15} />
            Offer, sending and creative costs
          </li>
          <li>
            <Check size={15} />
            How uncertain the result is, and gaps in past data
          </li>
        </ul>
        <div className="connection-note">
          <Database size={18} />
          <div>
            <strong>
              {isCase ? "Where this comes from" : "Not connected yet"}
            </strong>
            <p>
              {campaign.proposal
                ? "Aggregate proposal export from the offline engine. Read its Excel pack for assumptions, checks and approval."
                : isCase
                ? "campaign_economics.csv holds the test and comparison counts, ranges and low-response warnings. No customer records appear here."
                : "The team's analysis will supply real estimates, ranges and sources."}
            </p>
          </div>
        </div>
      </div>
    </Dialog>
  );
}

export default function App() {
  const [theme, setTheme] = useState(initialTheme);
  useEffect(() => applyTheme(theme), [theme]);
  const [view, setView] = useState<View>(initialView);
  const [snapshot, setSnapshot] = useState<WorkspaceSnapshot | null>(null);
  const [error, setError] = useState(false);
  const [goal, setGoal] = useState<GoalFilter>("all");
  const [search, setSearch] = useState("");
  const [campaignChannel, setCampaignChannel] = useState("");
  const [campaignView, setCampaignView] = useState<"board" | "table">("board");
  const [sort, setSort] = useState<"spend" | "margin">("spend");
  const [selected, setSelected] = useState<Campaign | null>(null);
  const [guide, setGuide] = useState(false);
  const [command, setCommand] = useState(false);
  const [commandQuery, setCommandQuery] = useState("");
  const [mobileMenu, setMobileMenu] = useState(false);
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem("formosa-sidebar") === "collapsed";
    } catch {
      return false;
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem("formosa-sidebar", collapsed ? "collapsed" : "open");
    } catch {
      /* The choice still applies for this visit. */
    }
  }, [collapsed]);
  const [small, setSmall] = useState(
    () =>
      typeof window.matchMedia === "function" &&
      window.matchMedia("(max-width: 900px)").matches,
  );
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const query = window.matchMedia("(max-width: 900px)");
    const update = () => setSmall(query.matches);
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);
  const toggleMenu = () =>
    small ? setMobileMenu(!mobileMenu) : setCollapsed(!collapsed);
  const menuLabel = small
    ? "Open navigation"
    : collapsed
      ? "Expand navigation"
      : "Collapse navigation";
  const [empty, setEmpty] = useState(false);
  const [toast, setToast] = useState("");
  const [submit, setSubmit] = useState<null | "notes" | "typed">(null);
  const [refreshing, setRefreshing] = useState(false);
  const [demoConnection, setDemoConnection] = useState<DemoConnection | null>(null);
  const onWorkspace = useCallback((next: WorkspaceSnapshot) => {
    setSnapshot(next);
    setEmpty(false);
  }, []);
  const onCampaigns = useCallback((incoming: Campaign[]) => {
    const preview = import.meta.env.VITE_CAMPAIGN_VIEWER === "1";
    if (preview) {
      setGoal("all");
      setCampaignChannel("");
      setSearch("");
    }
    setSnapshot((current) =>
      current
        ? { ...current, campaigns: mergeCampaigns(preview ? current.campaigns.filter(c => c.proposal) : current.campaigns, incoming) }
        : current,
    );
  }, []);
  const notesData = useNotesData(onWorkspace, onCampaigns);
  const mainRef = useRef<HTMLElement>(null);
  const navigate = (next: View) => {
    setView(next);
    window.location.hash = next;
    setMobileMenu(false);
    window.scrollTo(0, 0);
  };
  useEffect(() => {
    const controller = new AbortController();
    demoRepository
      .load(controller.signal)
      .then(setSnapshot)
      .catch((e) => {
        if (e.name !== "AbortError") setError(true);
      });
    return () => controller.abort();
  }, []);
  useEffect(() => {
    const onHash = () => setView(initialView());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "k") {
        e.preventDefault();
        setCommand((v) => !v);
      } else if (
        e.key === "/" &&
        !["INPUT", "TEXTAREA", "SELECT"].includes(
          (e.target as HTMLElement).tagName,
        ) &&
        !document.querySelector("dialog[open]")
      ) {
        e.preventDefault();
        const field = document.querySelector<HTMLInputElement>(
          '[aria-label="Search campaigns"]',
        );
        field?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(""), 3500);
    return () => window.clearTimeout(timer);
  }, [toast]);
  useEffect(() => {
    document.title = `${nav.find((n) => n.id === view)?.label} · Formosa`;
  }, [view]);
  const campaigns = filterCampaigns(
    snapshot?.campaigns ?? [],
    goal,
    search,
  ).filter(
    (campaign) => !campaignChannel || campaign.channel === campaignChannel,
  );
  const channels = [
    ...new Set(snapshot?.campaigns.map((campaign) => campaign.channel)),
  ].sort();
  const metrics = summarize(campaigns);
  const isAnalysis = snapshot?.mode === "analysis";
  const exportView = () => {
    const url = URL.createObjectURL(
      new Blob([campaignCsv(campaigns, snapshot?.mode)], {
        type: "text/csv;charset=utf-8;",
      }),
    );
    const a = document.createElement("a");
    a.href = url;
    a.download = isAnalysis
      ? "formosa-local-analysis-campaigns.csv"
      : "formosa-DEMO-campaigns.csv";
    a.click();
    URL.revokeObjectURL(url);
    setToast(
      isAnalysis
        ? "Local analysis exported with source labels."
        : "Demo CSV exported. Every row includes its synthetic origin.",
    );
  };
  const lanes = { positive: 0, negative: 0, unmeasured: 0 };
  for (const campaign of campaigns) lanes[campaignLane(campaign)] += 1;
  const dataLabel = isAnalysis ? "Case analysis" : "Demo data (synthetic)";
  const dataNote = isAnalysis
    ? `Cutoff ${snapshot?.analysis?.cutoff ?? snapshot?.provenance.generatedAt}`
    : "Example figures, not measured results";
  const navList = (
    <>
      {groups.map((group) => (
        <div className="side-group" key={group.id}>
          <span className="side-group-label" id={`nav-${group.id}`}>
            {group.label}
          </span>
          <ul aria-labelledby={`nav-${group.id}`}>
            {nav
              .filter((n) => n.group === group.id)
              .map((n) => (
                <li key={n.id}>
                  <button
                    className={`side-link ${view === n.id ? "active" : ""}`}
                    title={collapsed && !small ? n.label : undefined}
                    aria-label={collapsed && !small ? n.label : undefined}
                    onClick={() => navigate(n.id)}
                    aria-current={view === n.id ? "page" : undefined}
                  >
                    <n.icon size={20} strokeWidth={1.75} aria-hidden="true" />
                    <span>
                      {collapsed && !small
                        ? (shortLabels[n.id] ?? n.label)
                        : n.label}
                    </span>
                    {n.id === "notes" &&
                      notesData.run &&
                      notesData.run.unknown > 0 && (
                        <span
                          className="side-count"
                          aria-label={`${notesData.run.unknown} need review`}
                        >
                          {notesData.run.unknown}
                        </span>
                      )}
                  </button>
                </li>
              ))}
          </ul>
        </div>
      ))}
    </>
  );
  const openSubmit = (kind: "notes" | "typed" = "notes") => setSubmit(kind);
  return (
    <div className={`app ${collapsed && !small ? "side-collapsed" : ""}`}>
      <PixelBackdrop theme={theme} />
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <header className="topbar">
        <div className="topbar-left">
          <button
            className="icon-button menu-button"
            onClick={toggleMenu}
            aria-label={menuLabel}
            title={menuLabel}
            aria-expanded={small ? mobileMenu : !collapsed}
          >
            <Menu size={22} />
          </button>
          <a
            className="logo"
            href="#overview"
            onClick={() => navigate("overview")}
            aria-label="Formosa dashboard"
          >
            <img className="logo-mark" src="/favicon.svg" alt="" width={28} height={28} />
            <span className="logo-word">formosa</span>
          </a>
        </div>
        <button
          className="search-pill"
          aria-label="Jump to a view"
          onClick={() => setCommand(true)}
        >
          <Search size={19} aria-hidden="true" />
          <span>Search pages and tools</span>
          <kbd>
            <Command size={11} />K
          </kbd>
        </button>
        <div className="topbar-right">
          <button
            className="button secondary pill topbar-refresh"
            aria-label="Run refresh"
            onClick={() => setRefreshing(true)}
          >
            <RefreshCw size={16} />
            <span>Run refresh</span>
          </button>
          <button className="button create pill" aria-label={campaignViewer ? "Try AI campaign" : "Submit data"} onClick={() => openSubmit()}>
            <Upload size={16} />
            <span>{campaignViewer ? "Try AI campaign" : "Submit data"}</span>
          </button>
          <button
            className="icon-button"
            aria-label={
              theme === "dark" ? "Switch to light mode" : "Switch to dark mode"
            }
            title={
              theme === "dark" ? "Switch to light mode" : "Switch to dark mode"
            }
            onClick={() =>
              setTheme((value) => (value === "dark" ? "light" : "dark"))
            }
          >
            {theme === "dark" ? <Sun size={19} /> : <Moon size={19} />}
          </button>
          <button
            className="icon-button"
            aria-label="Workspace guide"
            title="Workspace guide"
            onClick={() => setGuide(true)}
          >
            <CircleHelp size={19} />
          </button>
          <span className="avatar small" aria-hidden="true">
            VH
          </span>
        </div>
      </header>
      {mobileMenu && (
        <button
          className="side-scrim"
          aria-label="Close navigation"
          onClick={() => setMobileMenu(false)}
        />
      )}
      <aside
        className={`side ${mobileMenu ? "open" : ""}`}
        aria-label="Primary navigation"
      >
        <div className="side-profile">
          <span className="avatar" aria-hidden="true">
            VH
          </span>
          <strong>Your workspace</strong>
          <span>Vivian Hsu · CMO</span>
        </div>
        <nav aria-label="Workspace views">{navList}</nav>
        <div className="side-data">
          <span className="data-flag">{dataLabel}</span>
          <span>{dataNote}</span>
        </div>
      </aside>
      <div className="desk">
        <main id="main-content" tabIndex={-1} ref={mainRef}>
          <header className="page-head">
            <div>
              <h1>{titles[view][0]}</h1>
              <p>{titles[view][1]}</p>
            </div>
            <div className="page-actions">
              {view !== "workspace" && (
                <span className="data-flag">{dataLabel}</span>
              )}
              {view === "campaigns" && (
                <button
                  className="button secondary pill"
                  onClick={exportView}
                  disabled={!snapshot || empty}
                >
                  <ArrowDownToLine size={15} />
                  <span>{isAnalysis ? "Export analysis" : "Export demo"}</span>
                </button>
              )}
            </div>
          </header>
          {!snapshot ? (
            <section className="sheet loading-state">
              {error ? (
                <>
                  <CircleHelp size={25} />
                  <h2>The workspace could not load</h2>
                  <p>Reload to try the demo again.</p>
                  <button
                    className="button secondary"
                    onClick={() => window.location.reload()}
                  >
                    Reload workspace
                  </button>
                </>
              ) : (
                <>
                  <LoaderCircle className="spinner" size={25} />
                  <p>Loading the dashboard…</p>
                </>
              )}
            </section>
          ) : (
            <>
              {(view === "overview" || view === "campaigns") &&
                (empty ? (
                  <section className="sheet large-empty">
                    <Database size={32} aria-hidden="true" />
                    <h2>Your next decision starts with evidence.</h2>
                    <p>
                      Open the team’s analysis file through Connectors, or
                      restore the demo workspace.
                    </p>
                    <button
                      className="button primary"
                      onClick={() => setEmpty(false)}
                    >
                      Restore demo workspace
                    </button>
                  </section>
                ) : view === "overview" ? (
                  <>
                    <GettingStarted onStart={() => openSubmit()} />
                    <MarketingOverview
                      snapshot={snapshot}
                      notes={notesData.run}
                      notesOrigin={notesData.origin}
                      lastRefresh={notesData.refresh.done?.at}
                      openPilot={() => navigate("experiments")}
                      openCampaign={setSelected}
                      openView={navigate}
                      onRefresh={() => setRefreshing(true)}
                      onSubmit={() => openSubmit()}
                    />
                  </>
                ) : (
                  <>
                    <div className="filter-bar">
                      <div
                        className="segmented objective-tabs"
                        role="group"
                        aria-label="Filter campaign objective"
                      >
                        {(
                          ["all", "retention", "upsell", "acquisition"] as const
                        ).map((g) => (
                          <button
                            key={g}
                            className={goal === g ? "active" : ""}
                            aria-pressed={goal === g}
                            onClick={() => setGoal(g)}
                          >
                            {g === "all" ? "All goals" : goalNames[g]}
                          </button>
                        ))}
                      </div>
                      <div className="filter-tools">
                        <label className="search-field">
                          <Search size={15} aria-hidden="true" />
                          <input
                            aria-label="Search campaigns"
                            placeholder="Find a campaign"
                            value={search}
                            onChange={(e) => setSearch(e.target.value)}
                          />
                          <kbd>/</kbd>
                        </label>
                        <label className="select-field">
                          <select
                            aria-label="Filter campaign channel"
                            value={campaignChannel}
                            onChange={(e) => setCampaignChannel(e.target.value)}
                          >
                            <option value="">All channels</option>
                            {channels.map((channel) => (
                              <option key={channel}>{channel}</option>
                            ))}
                          </select>
                          <ArrowDown size={12} aria-hidden="true" />
                        </label>
                        {campaignView === "table" && (
                          <label className="select-field">
                            <SlidersHorizontal size={14} aria-hidden="true" />
                            <select
                              aria-label="Sort campaigns"
                              value={sort}
                              onChange={(e) =>
                                setSort(e.target.value as "spend" | "margin")
                              }
                            >
                              <option value="spend">Sort by spend</option>
                              <option value="margin">
                                Sort by result after costs
                              </option>
                            </select>
                            <ArrowDown size={12} aria-hidden="true" />
                          </label>
                        )}
                        <div
                          className="segmented view-switch"
                          role="group"
                          aria-label="Campaign view"
                        >
                          <button
                            type="button"
                            className={campaignView === "board" ? "active" : ""}
                            aria-pressed={campaignView === "board"}
                            onClick={() => setCampaignView("board")}
                          >
                            Board
                          </button>
                          <button
                            type="button"
                            className={campaignView === "table" ? "active" : ""}
                            aria-pressed={campaignView === "table"}
                            onClick={() => setCampaignView("table")}
                          >
                            Table
                          </button>
                        </div>
                      </div>
                    </div>
                    <p className="summary-line sensitive">
                      <strong>{lanes.positive}</strong> made money after costs ·{" "}
                      <strong>{lanes.negative}</strong> lost money ·{" "}
                      <strong>{lanes.unmeasured}</strong> not tested yet ·{" "}
                      {money(metrics.spend, true)} spent across {metrics.count}{" "}
                      {metrics.count === 1 ? "campaign" : "campaigns"}
                    </p>
                    {campaigns.length === 0 ? (
                      <section className="sheet empty-state">
                        <Search size={24} aria-hidden="true" />
                        <h3>No campaigns match</h3>
                        <p>Try another goal, channel or search term.</p>
                        <button
                          className="text-button"
                          onClick={() => {
                            if (search) setSearch("");
                            else {
                              setGoal("all");
                              setCampaignChannel("");
                            }
                          }}
                        >
                          {search ? "Clear search" : "Reset filters"}
                        </button>
                      </section>
                    ) : campaignView === "board" ? (
                      <CampaignBoard
                        key={JSON.stringify([goal, campaignChannel, search])}
                        campaigns={campaigns}
                        onSelect={setSelected}
                      />
                    ) : (
                      <CampaignTable
                        campaigns={campaigns}
                        onSelect={setSelected}
                        sort={sort}
                      />
                    )}
                    <details className="quiet-disclosure">
                      <summary>Budget split across all goals</summary>
                      <Allocation campaigns={snapshot.campaigns} />
                    </details>
                  </>
                ))}
              {view === "customers" && <Customers snapshot={snapshot} />}
              {view === "notes" && (
                <SupportNotes
                  key={notesData.refresh.done?.at.getTime()}
                  data={notesData}
                  onRefresh={() => setRefreshing(true)}
                  onSubmit={() => openSubmit()}
                  onConnect={() => navigate("connectors")}
                />
              )}
              {view === "connectors" && (
                <Connectors
                  data={notesData}
                  onRefresh={() => setRefreshing(true)}
                  onOpenAnalysis={() => navigate("workspace")}
                  onStartDemo={campaignViewer ? () => openSubmit() : undefined}
                  hosted={campaignViewer ? { connection: demoConnection, setConnection: setDemoConnection } : undefined}
                />
              )}
              {view === "experiments" && (
                <Suspense
                  fallback={
                    <section className="sheet loading-state">
                      Opening the pilot plan…
                    </section>
                  }
                >
                  <PilotPlanner
                    key={snapshot.analysis?.pilot ? "case" : "demo"}
                    simulation={snapshot.analysis?.pilot}
                    openWorkspace={() => navigate("workspace")}
                  />
                </Suspense>
              )}
              {view === "workspace" && (
                <Suspense fallback={<p role="status">Opening analysis files…</p>}>
                  <DataWorkspace
                    snapshot={snapshot}
                    onImport={(s) => {
                      setSnapshot(s);
                      setEmpty(false);
                      setGoal("all");
                      setSearch("");
                      setCampaignChannel("");
                    }}
                    onDemo={() => {
                      demoRepository.load().then(setSnapshot);
                      setEmpty(false);
                      setGoal("all");
                      setSearch("");
                      setCampaignChannel("");
                    }}
                    empty={empty}
                    onEmpty={() => {
                      setEmpty(true);
                      navigate("overview");
                    }}
                    onRestore={() => {
                      setEmpty(false);
                      navigate("overview");
                    }}
                  />
                </Suspense>
              )}
            </>
          )}
        </main>
      </div>
      <nav className="tab-bar" aria-label="Mobile navigation">
        {nav
          .filter((n) =>
            ["overview", "campaigns", "notes", "experiments"].includes(n.id),
          )
          .map((n) => (
            <button
              key={n.id}
              onClick={() => navigate(n.id)}
              aria-current={view === n.id ? "page" : undefined}
              className={view === n.id ? "active" : ""}
            >
              <n.icon size={20} strokeWidth={1.75} aria-hidden="true" />
              <span>{n.id === "notes" ? "Notes" : n.label}</span>
            </button>
          ))}
        <button
          onClick={() => setMobileMenu(true)}
          className={
            !["overview", "campaigns", "notes", "experiments"].includes(view)
              ? "active"
              : ""
          }
        >
          <Menu size={20} strokeWidth={1.75} aria-hidden="true" />
          <span>More</span>
        </button>
      </nav>
      {submit && snapshot && (
        <SubmitData
          data={notesData}
          demoConnection={demoConnection}
          initial={submit}
          onWorkspace={onWorkspace}
          onCampaigns={onCampaigns}
          onClose={() => setSubmit(null)}
          onDone={(message, goTo) => {
            setSubmit(null);
            setToast(message);
            if (goTo) navigate(goTo);
          }}
        />
      )}
      {refreshing && (
        <RefreshDialog data={notesData} onClose={() => setRefreshing(false)} />
      )}
      {selected && (
        <CampaignDetail campaign={selected} close={() => setSelected(null)} />
      )}
      {guide && (
        <Dialog
          title="How this workspace works"
          onClose={() => setGuide(false)}
        >
          <div className="dialog-body">
            <h3 className="guide-title">Start on the dashboard</h3>
            <p className="body-copy">
              Follow the steps in Start here to review a retention campaign.
              Open Connectors for setup and Analysis files.
            </p>
            <div className="guide-rows">
              <div>
                <Search size={17} />
                <span>Jump between views</span>
                <kbd>⌘ / Ctrl K</kbd>
              </div>
              <div>
                <SlidersHorizontal size={17} />
                <span>Filter and open campaigns</span>
                <span>Campaigns</span>
              </div>
              <div>
                <Link2 size={17} />
                <span>Connect a live data link</span>
                <span>Connectors</span>
              </div>
            </div>
            <p className="hint">
              Use the fictional example in the online walkthrough. Live AI reads the example you submit.
            </p>
            <button
              className="button primary"
              onClick={() => {
                setGuide(false);
                navigate("overview");
              }}
            >
              Go to the dashboard <ArrowRight size={15} />
            </button>
          </div>
        </Dialog>
      )}
      {command && (
        <Dialog
          title="Jump to a view"
          onClose={() => {
            setCommand(false);
            setCommandQuery("");
          }}
        >
          <div className="command-body">
            <label className="command-search">
              <Search size={19} />
              <input
                autoFocus
                aria-label="Find a workspace view"
                placeholder="Where would you like to go?"
                value={commandQuery}
                onChange={(e) => setCommandQuery(e.target.value)}
              />
            </label>
            <div className="command-results">
              {nav
                .filter((n) =>
                  n.label.toLowerCase().includes(commandQuery.toLowerCase()),
                )
                .map((n) => (
                  <button
                    key={n.id}
                    onClick={() => {
                      navigate(n.id);
                      setCommand(false);
                      setCommandQuery("");
                    }}
                  >
                    <n.icon size={18} />
                    <span>{n.label}</span>
                    <ArrowRight size={14} />
                  </button>
                ))}
              {!nav.some((n) =>
                n.label.toLowerCase().includes(commandQuery.toLowerCase()),
              ) && (
                <p className="command-empty">
                  No matching view. Try “campaigns” or “pilot”.
                </p>
              )}
            </div>
          </div>
        </Dialog>
      )}
      {toast && (
        <div role="status" className="toast">
          <Check size={17} />
          <span>{toast}</span>
          <button
            aria-label="Dismiss notification"
            onClick={() => setToast("")}
          >
            <X size={14} />
          </button>
        </div>
      )}
    </div>
  );
}
