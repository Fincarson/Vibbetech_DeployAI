import {
  lazy,
  Suspense,
  useMemo,
  useState,
} from "react";
import {
  ArrowDown,
  ArrowRight,
  ArrowUp,
  Check,
  ChevronDown,
  CircleCheck,
  RefreshCw,
  MessageCircleQuestion,
  Undo2,
  Upload,
  X,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import TrendChart from "../components/TrendChart";
const OverviewSlide = lazy(() => import("../components/OverviewSlides"));

const slides = [
  { id: "today", label: "Churn" },
  { id: "forecast", label: "Pilot forecast" },
  { id: "budget", label: "Budget & results" },
] as const;
import type { Campaign, View, WorkspaceSnapshot } from "../data/contracts";
import {
  buildBriefing,
  campaignCertainty,
  certaintyHelp,
  certaintyLabel,
  type Finding,
} from "../lib/briefing";
import {
  overviewSeries,
  recentPoints,
  type OverviewSeries,
} from "../lib/overview";
import { goalNames, money, number, summarize } from "../lib/analysis";
import { reasonNames, type NotesRun } from "../lib/notes";

type Range = "all" | 6 | 3;
type Question = "leaving" | "losing" | "summary";

const toneWord: Record<Finding["tone"], string> = {
  fix: "Fix",
  test: "Test",
  care: "Protect",
  keep: "Keep",
  review: "Review",
};

const goalTile: Record<Campaign["goal"], string> = {
  retention: "tile-retention",
  upsell: "tile-upsell",
  acquisition: "tile-acquisition",
};

function initials(channel: string) {
  return channel
    .split(/[\s-]+/)
    .map((w) => w[0])
    .join("")
    .slice(0, 3)
    .toUpperCase();
}

const monthOnly = new Intl.DateTimeFormat("en", {
  month: "short",
  timeZone: "UTC",
});

function Delta({
  now,
  before,
  beforeDate,
  goodWhenUp,
  format,
}: {
  now?: number;
  before?: number;
  beforeDate?: string;
  goodWhenUp: boolean | null;
  format: (v: number) => string;
}) {
  if (now === undefined || before === undefined) return null;
  const diff = now - before;
  const label = beforeDate
    ? `vs ${monthOnly.format(new Date(beforeDate))}`
    : "vs last month";
  if (Math.abs(diff) < 1e-9)
    return <span className="delta flat">Same as {label.slice(3)}</span>;
  const up = diff > 0;
  const tone =
    goodWhenUp === null ? "flat" : up === goodWhenUp ? "good" : "bad";
  return (
    <span className={`delta ${tone}`}>
      {up ? (
        <ArrowUp size={13} strokeWidth={2.6} aria-hidden="true" />
      ) : (
        <ArrowDown size={13} strokeWidth={2.6} aria-hidden="true" />
      )}
      <span className="sr-only">{up ? "Up" : "Down"}</span>
      <span>{format(Math.abs(diff))}</span>
      <span className="delta-word">{label}</span>
    </span>
  );
}

function FindingRow({
  finding,
  open,
  onToggle,
  onAction,
  onHandle,
}: {
  finding: Finding;
  open: boolean;
  onToggle: () => void;
  onAction: () => void;
  onHandle: () => void;
}) {
  return (
    <li className="action-row" data-tone={finding.tone} data-open={open}>
      <button
        type="button"
        className="action-head"
        aria-expanded={open}
        onClick={onToggle}
      >
        <span className="action-verb">{toneWord[finding.tone]}</span>
        <span className="action-copy">
          <strong>{finding.title}</strong>
          <span>{finding.reason}</span>
        </span>
        {finding.figure && (
          <span className="action-figure">
            <b className="sensitive">
              <span className="sr-only">{finding.figure.label}: </span>
              {finding.figure.value}
            </b>
            <span className="certainty" data-certainty={finding.certainty}>
              {finding.certaintyLabel}
            </span>
          </span>
        )}
        <ChevronDown className="action-chevron" size={18} aria-hidden="true" />
      </button>
      {open && (
        <div className="action-detail">
          <dl>
            {finding.facts.map((fact) => (
              <div key={fact.label}>
                <dt>{fact.label}</dt>
                <dd className="sensitive">{fact.value}</dd>
              </div>
            ))}
          </dl>
          <p>{certaintyHelp[finding.certainty]}</p>
          <div className="action-buttons">
            <button className="button primary" onClick={onAction}>
              {finding.action.label} <ArrowRight size={15} />
            </button>
            <button className="button secondary" onClick={onHandle}>
              <Check size={15} /> Mark handled
            </button>
          </div>
        </div>
      )}
    </li>
  );
}

export default function MarketingOverview({
  snapshot,
  notes,
  notesOrigin,
  lastRefresh,
  openPilot,
  openCampaign,
  openView,
  onRefresh,
  onSubmit,
}: {
  snapshot: WorkspaceSnapshot;
  notes: NotesRun | null;
  notesOrigin: "demo" | "mixed" | "submitted" | "case";
  lastRefresh?: Date;
  openPilot: () => void;
  openCampaign: (campaign: Campaign) => void;
  openView: (view: View) => void;
  onRefresh: () => void;
  onSubmit: () => void;
}) {
  const briefing = useMemo(
    () => buildBriefing(snapshot, notes),
    [snapshot, notes],
  );
  const allSeries = useMemo(() => overviewSeries(snapshot), [snapshot]);
  const [metric, setMetric] = useState<OverviewSeries["id"]>("churn");
  const [range, setRange] = useState<Range>("all");
  const [question, setQuestion] = useState<Question | null>(null);
  const [handled, setHandled] = useState<string[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [slide, setSlide] = useState(0);
  const [slideDir, setSlideDir] = useState<"next" | "back">("next");
  const goSlide = (i: number) => {
    const n = (i + slides.length) % slides.length;
    setSlideDir(
      n > slide || (slide === slides.length - 1 && n === 0) ? "next" : "back",
    );
    setSlide(n);
  };

  const series =
    allSeries.find((s) => s.id === metric && s.points.length) ??
    allSeries.find((s) => s.points.length) ??
    allSeries[0];
  const points = recentPoints(series.points, range);
  const get = (id: OverviewSeries["id"]) => allSeries.find((s) => s.id === id);
  const churn = get("churn")?.points ?? [];
  const spendPoints = get("spend")?.points ?? [];
  const metrics = summarize(snapshot.campaigns);
  const isCase = snapshot.mode === "analysis";
  const latestChurn = churn.at(-1);
  const churnMonth = latestChurn
    ? new Intl.DateTimeFormat("en", {
        month: "long",
        year: "numeric",
        timeZone: "UTC",
      }).format(new Date(latestChurn.date))
    : "";

  const pending = briefing.findings.filter((f) => !handled.includes(f.id));
  const done = briefing.findings.filter((f) => handled.includes(f.id));
  const visible = showAll ? pending : pending.slice(0, 4);
  const losing = snapshot.campaigns
    .filter(
      (c) =>
        campaignCertainty(c) === "tested" && (c.incrementalMargin ?? 0) < 0,
    )
    .sort((a, b) => (a.incrementalMargin ?? 0) - (b.incrementalMargin ?? 0));
  const untested = snapshot.campaigns.filter(
    (c) => campaignCertainty(c) !== "tested",
  );
  const top = [...snapshot.campaigns]
    .sort((a, b) => b.spend - a.spend)
    .slice(0, 5);
  const leaving = notes ? notes.explicit + notes.possible : 0;
  const topReasons = notes?.byReason.slice(0, 4) ?? [];
  const maxReason = Math.max(1, ...topReasons.map((r) => r.count));
  const run = (f: Finding) =>
    f.action.kind === "campaign"
      ? openCampaign(f.action.campaign)
      : openView(f.action.view);

  const tiles: {
    id: OverviewSeries["id"] | "notes";
    label: string;
    value: string;
    note: React.ReactNode;
  }[] = [
    {
      id: "churn",
      label: "Postpaid churn",
      value: latestChurn ? `${latestChurn.value.toFixed(2)}%` : "—",
      note: (
        <Delta
          now={latestChurn?.value}
          before={churn.at(-2)?.value}
          beforeDate={churn.at(-2)?.date}
          goodWhenUp={false}
          format={(v) => `${v.toFixed(2)} pts`}
        />
      ),
    },
    {
      id: "contribution",
      label: "Earned after costs",
      value: money(metrics.incrementalMargin, true),
      note: `${metrics.comparisons} of ${metrics.count} campaigns tested`,
    },
    {
      id: "spend",
      label: "Campaign spend",
      value: money(metrics.spend, true),
      note: (
        <Delta
          now={spendPoints.at(-1)?.value}
          before={spendPoints.at(-2)?.value}
          beforeDate={spendPoints.at(-2)?.date}
          goodWhenUp={null}
          format={(v) => money(v, true)}
        />
      ),
    },
    {
      id: "notes",
      label: "Customers who may leave",
      value: notes ? number(leaving) : "…",
      note: notes ? `From ${number(notes.total)} support notes` : "",
    },
  ];

  const answers: Record<Question, React.ReactNode> = {
    leaving: notes ? (
      <>
        <p>
          <strong>{number(leaving)}</strong> of {number(notes.total)} support
          notes point to a customer who may leave: {notes.explicit} said so and{" "}
          {notes.possible} might.
          {topReasons[0] &&
            ` The most common reason in labelled notes is ${reasonNames[topReasons[0].reason].toLowerCase()}.`}{" "}
          {notes.unknown} notes still need a person to read them.
        </p>
        <button className="text-button" onClick={() => openView("notes")}>
          Open support notes <ArrowRight size={14} />
        </button>
      </>
    ) : (
      <p>Notes are still loading.</p>
    ),
    losing: (
      <>
        <p>
          {losing.length
            ? `${losing.length} tested ${losing.length === 1 ? "campaign" : "campaigns"} lost money after costs: ${losing
                .slice(0, 3)
                .map((c) => `${c.name} (${money(c.incrementalMargin, true)})`)
                .join(", ")}.`
            : "No tested campaign lost money after costs."}{" "}
          {untested.length} more {untested.length === 1 ? "has" : "have"} no
          test group yet, so their result is unknown.
        </p>
        <button className="text-button" onClick={() => openView("campaigns")}>
          Open campaigns <ArrowRight size={14} />
        </button>
      </>
    ),
    summary: (
      <>
        <p>
          <strong>{briefing.recommendation.title}</strong>{" "}
          {briefing.recommendation.rationale}
        </p>
        <ul>
          {pending.slice(0, 3).map((f) => (
            <li key={f.id}>{f.title}</li>
          ))}
        </ul>
      </>
    ),
  };
  const questions: { id: Question; label: string }[] = [
    { id: "leaving", label: "Who might leave soon?" },
    { id: "losing", label: "Which campaigns lost money?" },
    { id: "summary", label: "Summarize this week for me" },
  ];

  return (
    <div className="studio">
      <div className="studio-head">
        <div
          className="ask-chips"
          role="group"
          aria-label="Ask about your data"
        >
          {questions.map((q) => (
            <button
              key={q.id}
              aria-pressed={question === q.id}
              onClick={() => setQuestion(question === q.id ? null : q.id)}
            >
              <MessageCircleQuestion size={15} aria-hidden="true" />
              {q.label}
            </button>
          ))}
        </div>
        {question && (
          <div className="ask-answer" role="region" aria-label="Answer">
            <button
              className="icon-button ask-close"
              aria-label="Close answer"
              onClick={() => setQuestion(null)}
            >
              <X size={16} />
            </button>
            {answers[question]}
            <small>Built from the data loaded in this workspace.</small>
          </div>
        )}
      </div>

      <div className="studio-grid">
        <div className="studio-main">
          <section
            className="card overview-card"
            aria-roledescription="carousel"
            aria-label="Overview"
          >
            <div className="slide-pager">
              <div
                className="slide-picks"
                role="group"
                aria-label="Choose a view"
              >
                {slides.map((sl, i) => (
                  <button
                    key={sl.id}
                    aria-current={slide === i ? "true" : undefined}
                    className={slide === i ? "on" : ""}
                    onClick={() => goSlide(i)}
                  >
                    {sl.label}
                  </button>
                ))}
              </div>
              <span className="slide-count" aria-hidden="true">
                {slide + 1} / {slides.length}
              </span>
              <button
                className="icon-button slide-arrow"
                aria-label={`Back: ${slides[(slide + slides.length - 1) % slides.length].label}`}
                onClick={() => goSlide(slide - 1)}
              >
                <ChevronLeft size={18} />
              </button>
              <button
                className="icon-button slide-arrow next"
                aria-label={`Next: ${slides[(slide + 1) % slides.length].label}`}
                onClick={() => goSlide(slide + 1)}
              >
                <ChevronRight size={18} />
              </button>
            </div>
            <div
              key={slide}
              className={`slide slide-${slideDir}`}
              role="group"
              aria-roledescription="slide"
              aria-label={`${slide + 1} of ${slides.length}: ${slides[slide].label}`}
            >
              {slide === 0 && (
                <>
                  <h2 id="headline" className="headline sensitive">
                    {latestChurn
                      ? `Postpaid churn was ${latestChurn.value.toFixed(2)}% in ${churnMonth}`
                      : "Your marketing at a glance"}
                  </h2>
                  <div className="kpi-tabs">
                    {tiles.map((t) => {
                      const selected = t.id === series.id;
                      const link = t.id === "notes";
                      return (
                        <button
                          key={t.id}
                          aria-pressed={link ? undefined : selected}
                          className={`${selected ? "active" : ""} ${link ? "kpi-link" : ""}`}
                          onClick={() => {
                            if (link) openView("notes");
                            else {
                              setMetric(t.id as OverviewSeries["id"]);
                              setRange("all");
                            }
                          }}
                        >
                          <span className="kpi-label">{t.label}</span>
                          <strong className="kpi-value sensitive">
                            {t.value}
                          </strong>
                          <span className="kpi-note">{t.note}</span>
                          {link && (
                            <span className="kpi-open">
                              Open support notes <ArrowRight size={13} />
                            </span>
                          )}
                        </button>
                      );
                    })}
                  </div>
                  <div className="chart-wrap">
                    <div className="chart-bar">
                      <span className="chart-title">{series.title}</span>
                      {series.points.length > 1 && (
                        <label className="range-pill">
                          <span className="sr-only">Chart date range</span>
                          <select
                            value={range}
                            onChange={(e) =>
                              setRange(
                                e.target.value === "all"
                                  ? "all"
                                  : (Number(e.target.value) as 6 | 3),
                              )
                            }
                          >
                            <option value="all">All months</option>
                            <option value="6">Last 6 months</option>
                            <option value="3">Last 3 months</option>
                          </select>
                          <ChevronDown size={14} aria-hidden="true" />
                        </label>
                      )}
                    </div>
                    {points.length ? (
                      <TrendChart
                        key={`${series.id}-${range}`}
                        points={points}
                        series={series}
                        showComparison={false}
                        monthly={isCase || series.id !== "contribution"}
                      />
                    ) : (
                      <p className="empty-row">
                        No dated figures for this measure.
                      </p>
                    )}
                  </div>
                  <button
                    className="button secondary pill"
                    onClick={() =>
                      openView(
                        series.id === "churn" ? "customers" : "campaigns",
                      )
                    }
                  >
                    See more
                  </button>
                </>
              )}
              {slide > 0 && (
                <Suspense fallback={<p className="empty-row">Loading…</p>}>
                  {slide === 1 ? (
                    <OverviewSlide
                      which="forecast"
                      simulation={snapshot.analysis?.pilot}
                      openPilot={openPilot}
                    />
                  ) : (
                    <OverviewSlide
                      which="budget"
                      campaigns={snapshot.campaigns}
                      openCampaign={openCampaign}
                      openView={openView}
                    />
                  )}
                </Suspense>
              )}
            </div>
          </section>

          <section className="card" aria-labelledby="actions-heading">
            <div className="card-head">
              <h2 id="actions-heading">Recommended actions</h2>
              <span className="card-meta">
                {pending.length} open · most important first
              </span>
            </div>
            <ol className="action-list">
              {visible.map((f) => (
                <FindingRow
                  key={f.id}
                  finding={f}
                  open={open === f.id}
                  onToggle={() => setOpen(open === f.id ? null : f.id)}
                  onAction={() => run(f)}
                  onHandle={() => {
                    setHandled([...handled, f.id]);
                    setOpen(null);
                  }}
                />
              ))}
            </ol>
            {pending.length > 4 && (
              <button
                className="button secondary pill"
                onClick={() => setShowAll(!showAll)}
              >
                {showAll ? "Show fewer" : `Show ${pending.length - 4} more`}
              </button>
            )}
            {done.length > 0 && (
              <details className="handled">
                <summary>
                  Handled this week <span>{done.length}</span>
                </summary>
                <ul>
                  {done.map((f) => (
                    <li key={f.id}>
                      <CircleCheck size={16} aria-hidden="true" />
                      <span>{f.title}</span>
                      <button
                        className="text-button"
                        onClick={() =>
                          setHandled(handled.filter((id) => id !== f.id))
                        }
                      >
                        <Undo2 size={14} /> Undo
                      </button>
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </section>

          <section className="card" aria-labelledby="top-heading">
            <div className="card-head">
              <h2 id="top-heading">Top campaigns by spend</h2>
              <button
                className="text-button"
                onClick={() => openView("campaigns")}
              >
                All campaigns <ArrowRight size={14} />
              </button>
            </div>
            <div className="table-scroll">
              <table className="top-table">
                <thead>
                  <tr>
                    <th>Campaign</th>
                    <th className="num">Spend</th>
                    <th className="num">Earned after costs</th>
                    <th>How sure</th>
                  </tr>
                </thead>
                <tbody>
                  {top.map((c, i) => {
                    const tested = campaignCertainty(c) === "tested";
                    return (
                      <tr key={c.id}>
                        <td>
                          <button
                            className="top-campaign"
                            onClick={() => openCampaign(c)}
                          >
                            <span className="rank">{i + 1}</span>
                            <span
                              className={`thumb ${goalTile[c.goal]}`}
                              aria-hidden="true"
                            >
                              {initials(c.channel)}
                            </span>
                            <span className="top-copy">
                              <strong>{c.name}</strong>
                              <small>
                                {goalNames[c.goal]} · {c.channel}
                                {c.month ? ` · ${c.month}` : ""}
                              </small>
                              <small className="top-mobile sensitive">
                                {money(c.spend, true)} spent ·{" "}
                                {tested
                                  ? `${money(c.incrementalMargin, true)} after costs`
                                  : "result unknown"}
                              </small>
                            </span>
                          </button>
                        </td>
                        <td className="num sensitive">
                          {money(c.spend, true)}
                        </td>
                        <td
                          className={`num sensitive ${tested ? ((c.incrementalMargin ?? 0) >= 0 ? "positive" : "negative") : "muted"}`}
                        >
                          {tested
                            ? money(c.incrementalMargin, true)
                            : "Unknown"}
                        </td>
                        <td>
                          <span
                            className="certainty"
                            data-certainty={campaignCertainty(c)}
                          >
                            {certaintyLabel(c)}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </div>

        <aside className="studio-side" aria-label="Live panels">
          <section className="card live-card" aria-labelledby="live-heading">
            <h2 id="live-heading">Support notes</h2>
            <p className="live-dot">
              <span aria-hidden="true" />
              {lastRefresh
                ? `Refreshed ${lastRefresh.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`
                : "Updates each time you refresh"}
            </p>
            <div className="live-stat">
              <strong className="sensitive">
                {notes ? number(leaving) : "…"}
              </strong>
              <span>Customers who may leave</span>
            </div>
            <div className="live-stat">
              <strong className="sensitive">
                {notes ? number(notes.unknown) : "…"}
              </strong>
              <span>Notes waiting for a person</span>
            </div>
            {topReasons.length > 0 && (
              <ul className="mini-bars" aria-label="Top reasons">
                {topReasons.map((r) => (
                  <li key={r.reason}>
                    <span>{reasonNames[r.reason]}</span>
                    <i style={{ width: `${(r.count / maxReason) * 100}%` }} />
                    <b>{r.count}</b>
                  </li>
                ))}
              </ul>
            )}
            <p className="live-source">
              {notesOrigin === "demo"
                ? "Example notes (synthetic)"
                : notesOrigin === "mixed"
                  ? "Synthetic examples and your notes"
                  : notesOrigin === "case"
                    ? "From the local case workspace"
                    : "Your submitted notes"}
            </p>
            <div className="live-actions">
              <button className="button primary pill" onClick={onRefresh}>
                <RefreshCw size={15} /> Run refresh
              </button>
              <button className="button secondary pill" onClick={onSubmit}>
                <Upload size={15} /> Submit data
              </button>
            </div>
          </section>

          <section className="card pilot-card" aria-labelledby="pilot-heading">
            <h2 id="pilot-heading">Recommended next step</h2>
            <p className="pilot-title">{briefing.recommendation.title}</p>
            <p className="sensitive">{briefing.recommendation.rationale}</p>
            <dl>
              {briefing.recommendation.facts.slice(0, 2).map((f) => (
                <div key={f.label}>
                  <dt>{f.label}</dt>
                  <dd>{f.value}</dd>
                </div>
              ))}
            </dl>
            <button className="button primary pill" onClick={openPilot}>
              Plan the pilot <ArrowRight size={15} />
            </button>
          </section>
        </aside>
      </div>
    </div>
  );
}
