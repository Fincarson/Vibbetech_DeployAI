import { useMemo, useState } from "react";
import {
  ArrowDownToLine,
  ArrowUpRight,
  BookOpen,
  ChevronRight,
  FileText,
  Folder,
  GitBranch,
  Network,
  RotateCcw,
  Search,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import foundation from "../data/foundation.json";
import {
  options,
  readingMarkdown,
  readingSources,
  thinkingQuestions,
} from "../data/reading";
import "./research.css";

type Node = (typeof foundation.nodes)[number];
const groups = foundation.groups.map((group) => ({
  ...group,
  color: `var(--topic-${group.id})`,
}));
const positions = new Map<string, { x: number; y: number }>();
groups.forEach((g, i) => {
  const angle = (i * Math.PI) / 3 - Math.PI / 2;
  const cx = 500 + Math.cos(angle) * 245,
    cy = 330 + Math.sin(angle) * 208;
  foundation.nodes
    .filter((n) => n.group === g.id)
    .forEach((n, j) => {
      const radius = j === 0 ? 0 : 14 + Math.sqrt(j) * 8.1;
      positions.set(n.id, {
        x: cx + Math.cos(j * 2.39996) * radius,
        y: cy + Math.sin(j * 2.39996) * radius,
      });
    });
});
const byId = new Map(foundation.nodes.map((n) => [n.id, n]));

function downloadSheet() {
  const url = URL.createObjectURL(
    new Blob([readingMarkdown()], { type: "text/markdown;charset=utf-8" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = "vibbetech-team-reading-sheet.md";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function ReadingSheet() {
  return (
    <article className="reading-sheet">
      <header className="reading-lead">
        <div>
          <h2>Build the decision, then prove the value.</h2>
          <p>
            A five-minute guide to our options, the evidence, and the questions
            worth asking.
          </p>
        </div>
        <button className="button secondary" onClick={downloadSheet}>
          <ArrowDownToLine size={15} />
          Download reading sheet
        </button>
      </header>
      <p className="reading-thesis">
        A marketer should be able to move from a customer signal to an eligible
        action, a reviewed message, a clear cost and a test of what the campaign
        adds. Sometimes the right next step is care, human review, or no offer.
      </p>
      <div className="reading-section-heading">
        <h3>Three options. One focused pilot.</h3>
        <span>Proposals, not measured results</span>
      </div>
      <div className="option-list">
        {options.map((o, i) => (
          <section key={o.title} className="research-option">
            <div className="option-index">{i + 1}</div>
            <div>
              <span className="reading-type">{o.type}</span>
              <h4>{o.title}</h4>
              <p>{o.description}</p>
              <dl>
                <div>
                  <dt>Why it matters</dt>
                  <dd>{o.why}</dd>
                </div>
                <div>
                  <dt>How to test</dt>
                  <dd>{o.test}</dd>
                </div>
                <div>
                  <dt>Challenge it</dt>
                  <dd>{o.risk}</dd>
                </div>
              </dl>
            </div>
          </section>
        ))}
      </div>
      <div className="reading-section-heading">
        <h3>Ask these before we commit</h3>
        <span>Use in a team discussion</span>
      </div>
      <div className="thinking-list">
        {thinkingQuestions.map(([q, a], i) => (
          <div key={q}>
            <span>{String(i + 1).padStart(2, "0")}</span>
            <div>
              <h4>{q}</h4>
              <p>{a}</p>
            </div>
          </div>
        ))}
      </div>
      <section className="reading-discussion">
        <GitBranch size={23} />
        <div>
          <h3>Make one decision together.</h3>
          <p>
            Choose a pilot hypothesis. Name the strongest reason it could fail,
            the simplest fair comparison, and the smallest effect worth acting
            on. Give the next piece of evidence an owner.
          </p>
        </div>
      </section>
      <div className="reading-section-heading">
        <h3>Read the original evidence</h3>
        <span>Primary sources</span>
      </div>
      <div className="reading-sources">
        {readingSources.map((s) => (
          <a key={s.url} href={s.url} target="_blank" rel="noreferrer">
            <div>
              <h4>
                {s.title}
                <ArrowUpRight size={14} />
              </h4>
              <small>{s.author}</small>
              <p>{s.note}</p>
            </div>
          </a>
        ))}
      </div>
    </article>
  );
}

export default function ResearchAtlas() {
  const [mode, setMode] = useState<"map" | "tree" | "reading">("map");
  const [query, setQuery] = useState("");
  const [group, setGroup] = useState("all");
  const [selected, setSelected] = useState<Node>(foundation.nodes[0]);
  const [zoom, setZoom] = useState(1);
  const shown = useMemo(
    () =>
      foundation.nodes.filter(
        (n) =>
          (group === "all" || n.group === group) &&
          `${n.label} ${n.source}`.toLowerCase().includes(query.toLowerCase()),
      ),
    [group, query],
  );
  const shownIds = useMemo(() => new Set(shown.map((n) => n.id)), [shown]);
  const connections = foundation.edges.filter(
    (e) => e.source === selected.id || e.target === selected.id,
  );
  const neighbors = new Set(
    connections.map((e) => (e.source === selected.id ? e.target : e.source)),
  );
  const activeGroup = groups.find((g) => g.id === selected.group)!;
  const matching = query.trim().length > 0;
  const pick = (n: Node) => setSelected(n);
  return (
    <div className="research-atlas">
      <div className="atlas-viewbar">
        <div className="segmented" aria-label="Research view">
          {(
            [
              { id: "map", label: "Knowledge map", icon: Network },
              { id: "tree", label: "Research tree", icon: GitBranch },
              { id: "reading", label: "Team reading sheet", icon: BookOpen },
            ] as const
          ).map((t) => (
            <button
              key={t.id}
              className={mode === t.id ? "active" : ""}
              aria-pressed={mode === t.id}
              onClick={() => setMode(t.id)}
            >
              <t.icon size={15} />
              {t.label}
            </button>
          ))}
        </div>
        <span className="atlas-origin">
          Foundation · 31 Oct 2026
          <span>
            {foundation.nodes.length} concepts · {foundation.edges.length}{" "}
            connections
          </span>
        </span>
      </div>
      {mode === "reading" ? (
        <ReadingSheet />
      ) : (
        <>
          <div className="atlas-controls">
            <label className="atlas-search">
              <Search size={16} />
              <input
                aria-label="Search research concepts"
                placeholder="Find a concept, method or source…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              {query && <button onClick={() => setQuery("")}>Clear</button>}
            </label>
            <select
              aria-label="Filter research topic"
              value={group}
              onChange={(e) => setGroup(e.target.value)}
            >
              <option value="all">All research topics</option>
              {groups.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.label}
                </option>
              ))}
            </select>
          </div>
          <div className="atlas-workspace">
            <section
              className="atlas-canvas-panel"
              aria-label={
                mode === "map"
                  ? "Interactive knowledge map"
                  : "Research folder tree"
              }
            >
              <div className="atlas-canvas-header">
                <span>
                  {mode === "map"
                    ? "Connections across our research"
                    : "The research library"}
                </span>
                <span>{shown.length} visible concepts</span>
              </div>
              {shown.length === 0 ? (
                <div className="atlas-empty">
                  <Search size={25} />
                  <h3>No matching research</h3>
                  <p>Try a broader term or clear the topic filter.</p>
                  <button
                    className="button secondary"
                    onClick={() => {
                      setQuery("");
                      setGroup("all");
                    }}
                  >
                    Reset filters
                  </button>
                </div>
              ) : mode === "map" ? (
                <div className="atlas-map-wrap">
                  <svg
                    className="atlas-map"
                    viewBox={`${500 - 500 / zoom} ${330 - 330 / zoom} ${1000 / zoom} ${660 / zoom}`}
                    aria-label="Research concept map. Select a concept to inspect its source and connections."
                  >
                    <defs>
                      <pattern
                        id="atlas-grid"
                        width="28"
                        height="28"
                        patternUnits="userSpaceOnUse"
                      >
                        <circle
                          cx="1"
                          cy="1"
                          r="0.7"
                          fill="var(--graph-grid)"
                        />
                      </pattern>
                    </defs>
                    <rect
                      x="-1000"
                      y="-1000"
                      width="3000"
                      height="3000"
                      fill="url(#atlas-grid)"
                    />
                    <g className="atlas-edges">
                      {foundation.edges
                        .filter(
                          (e) =>
                            shownIds.has(e.source) && shownIds.has(e.target),
                        )
                        .map((e, i) => {
                          const a = positions.get(e.source)!,
                            b = positions.get(e.target)!;
                          const active =
                            e.source === selected.id ||
                            e.target === selected.id;
                          return (
                            <line
                              key={i}
                              x1={a.x}
                              y1={a.y}
                              x2={b.x}
                              y2={b.y}
                              stroke={
                                active ? activeGroup.color : "var(--graph-link)"
                              }
                              opacity={active ? 0.65 : 0.1}
                              strokeWidth={active ? 1.4 : 0.65}
                              strokeDasharray={
                                active && e.confidence !== "EXTRACTED"
                                  ? "3 4"
                                  : undefined
                              }
                            />
                          );
                        })}
                    </g>
                    {groups
                      .filter((g) => group === "all" || group === g.id)
                      .map((g) => {
                        const hub = foundation.nodes.find(
                          (n) => n.group === g.id,
                        )!;
                        const p = positions.get(hub.id)!;
                        return (
                          <text
                            key={g.id}
                            x={p.x}
                            y={p.y - 116}
                            textAnchor="middle"
                            fill={g.color}
                            className="atlas-cluster-label"
                          >
                            {g.label}
                          </text>
                        );
                      })}
                    {shown.map((n) => {
                      const p = positions.get(n.id)!;
                      const c = groups.find((g) => g.id === n.group)!.color;
                      const active = n.id === selected.id;
                      return (
                        <g
                          key={n.id}
                          role="button"
                          tabIndex={0}
                          aria-label={`Inspect ${n.label}`}
                          onClick={() => pick(n)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault();
                              pick(n);
                            }
                          }}
                          className={`atlas-node ${active ? "selected" : ""}`}
                        >
                          <title>{n.label}</title>
                          {active && (
                            <circle
                              cx={p.x}
                              cy={p.y}
                              r="14"
                              fill="none"
                              stroke={c}
                              strokeWidth="1"
                            />
                          )}
                          <circle
                            cx={p.x}
                            cy={p.y}
                            r={
                              active
                                ? 7
                                : Math.min(6, 2 + Math.sqrt(n.degree) * 0.5)
                            }
                            fill={c}
                            opacity={
                              active || neighbors.has(n.id) || matching
                                ? 1
                                : 0.55
                            }
                            stroke={
                              active
                                ? "var(--text-primary)"
                                : "var(--surface-recessed)"
                            }
                            strokeWidth="1.5"
                          />
                          {active && (
                            <>
                              <rect
                                x={p.x + 18}
                                y={p.y - 13}
                                width={Math.min(300, n.label.length * 6.4 + 14)}
                                height="26"
                                fill="var(--surface-elevated)"
                                stroke="var(--line-strong)"
                              />
                              <text
                                x={p.x + 25}
                                y={p.y + 4}
                                fill="var(--text-primary)"
                                fontSize="12"
                              >
                                {n.label.length > 43
                                  ? n.label.slice(0, 41) + "…"
                                  : n.label}
                              </text>
                            </>
                          )}
                        </g>
                      );
                    })}
                  </svg>
                  <div className="atlas-map-caption">
                    <span>
                      Solid links: documented · Dashed selection: inferred
                    </span>
                    <div>
                      <button
                        aria-label="Zoom out"
                        disabled={zoom <= 0.8}
                        onClick={() => setZoom((z) => Math.max(0.8, z - 0.2))}
                      >
                        <ZoomOut size={16} />
                      </button>
                      <span>{Math.round(zoom * 100)}%</span>
                      <button
                        aria-label="Zoom in"
                        disabled={zoom >= 2}
                        onClick={() => setZoom((z) => Math.min(2, z + 0.2))}
                      >
                        <ZoomIn size={16} />
                      </button>
                      <button
                        aria-label="Reset map zoom"
                        onClick={() => setZoom(1)}
                      >
                        <RotateCcw size={14} />
                      </button>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="research-tree">
                  <div className="tree-root">
                    <Folder size={17} />
                    <strong>Research</strong>
                    <span>{shown.length} concepts</span>
                  </div>
                  {groups
                    .filter((g) => shown.some((n) => n.group === g.id))
                    .map((g) => (
                      <details
                        key={g.id}
                        open={matching || group === g.id ? true : undefined}
                      >
                        <summary>
                          <ChevronRight size={14} />
                          <Folder size={17} style={{ color: g.color }} />
                          <strong>{g.label}</strong>
                          <span>
                            {shown.filter((n) => n.group === g.id).length}
                          </span>
                        </summary>
                        {[
                          ...new Set(
                            shown
                              .filter((n) => n.group === g.id)
                              .map((n) => n.source),
                          ),
                        ].map((source) => (
                          <details
                            key={source}
                            className="tree-source"
                            open={matching ? true : undefined}
                          >
                            <summary>
                              <ChevronRight size={12} />
                              <FileText size={14} />
                              <span>
                                {source
                                  .replace(/^Research\//, "")
                                  .replace(/\/README.md$/, "")}
                              </span>
                            </summary>
                            {shown
                              .filter((n) => n.source === source)
                              .map((n) => (
                                <button
                                  className={`tree-leaf ${selected.id === n.id ? "active" : ""}`}
                                  key={n.id}
                                  onClick={() => pick(n)}
                                >
                                  <span />
                                  <span>{n.label}</span>
                                  <ChevronRight size={12} />
                                </button>
                              ))}
                          </details>
                        ))}
                      </details>
                    ))}
                </div>
              )}
              <div className="atlas-legend">
                {groups.map((g) => (
                  <button
                    key={g.id}
                    aria-pressed={group === g.id}
                    onClick={() => setGroup(group === g.id ? "all" : g.id)}
                  >
                    <i style={{ background: g.color }} />
                    {g.label}
                  </button>
                ))}
              </div>
            </section>
            <aside className="atlas-inspector">
              <div className="atlas-inspector-top">
                <span style={{ color: activeGroup.color }}>
                  {activeGroup.label}
                </span>
                <span>Selected concept</span>
              </div>
              <h2>{selected.label}</h2>
              <p>
                {activeGroup.description}. Inspect the original source before
                using this concept in a recommendation.
              </p>
              <div className="atlas-source">
                <FileText size={15} />
                <div>
                  <small>Foundation source</small>
                  <p>{selected.source.replace(/^Research\//, "")}</p>
                </div>
              </div>
              <h3>
                Connected ideas <span>{connections.length}</span>
              </h3>
              <div className="atlas-neighbors">
                {connections.slice(0, 8).map((e, i) => {
                  const n = byId.get(
                    e.source === selected.id ? e.target : e.source,
                  )!;
                  return (
                    <button key={i} onClick={() => pick(n)}>
                      <div>
                        <span>{n.label}</span>
                        <small>
                          {e.relation.replaceAll("_", " ")} ·{" "}
                          {e.confidence === "EXTRACTED"
                            ? "Documented"
                            : "Inferred"}
                        </small>
                      </div>
                      <ChevronRight size={14} />
                    </button>
                  );
                })}
                {!connections.length && (
                  <p>
                    No imported connections. Browse its source folder for
                    context.
                  </p>
                )}
              </div>
              {matching && (
                <>
                  <h3>Search results</h3>
                  <div className="atlas-neighbors">
                    {shown.slice(0, 7).map((n) => (
                      <button key={n.id} onClick={() => pick(n)}>
                        <span>{n.label}</span>
                        <ChevronRight size={14} />
                      </button>
                    ))}
                  </div>
                </>
              )}
              <div className="atlas-disclaimer">
                <BookOpen size={16} />
                <p>
                  A map is an index, not proof. Relationships can be inferred,
                  sources can be dated, and external benchmarks are not client
                  facts.
                </p>
              </div>
            </aside>
          </div>
          <div className="atlas-bottom">
            <span>
              Imported research labels and connections from Foundation. Private
              profiles, customer records and raw documents are excluded.
            </span>
            <button className="text-button" onClick={() => setMode("reading")}>
              Read the team's decision guide <ChevronRight size={14} />
            </button>
          </div>
        </>
      )}
    </div>
  );
}
