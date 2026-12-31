import type {
  SentimentCounts,
  SentimentSummary,
  WorkspaceSnapshot,
} from "./contracts";
import { isPilotSimulation } from "./pilot";

const polarities = ["negative", "neutral", "positive", "unknown"] as const;
const monthPattern = /^\d{4}-(0[1-9]|1[0-2])$/;

function validSentimentCounts(value: unknown): value is SentimentCounts {
  if (!value || typeof value !== "object") return false;
  const row = value as SentimentCounts;
  return (
    [row.total, ...polarities.map((key) => row[key])].every(
      (count) => Number.isSafeInteger(count) && count >= 0,
    ) && polarities.reduce((sum, key) => sum + row[key], 0) === row.total
  );
}

/** Files are parsed in memory and never persisted or transmitted. */
export function parseLocalAnalysis(text: string): WorkspaceSnapshot {
  const x = JSON.parse(text);
  const fail = () => {
    throw new Error(
      "This file is not a supported analysis workspace. Run the Python pipeline and select its workspace.json.",
    );
  };
  const finite = (n: unknown): n is number =>
    typeof n === "number" && Number.isFinite(n);
  if (
    !x ||
    x.schemaVersion !== 2 ||
    x.mode !== "analysis" ||
    !Array.isArray(x.campaigns) ||
    !Array.isArray(x.trend) ||
    !x.trend.length ||
    !Array.isArray(x.segments)
  )
    fail();
  if (
    !x.provenance ||
    typeof x.provenance.description !== "string" ||
    typeof x.provenance.generatedAt !== "string"
  )
    fail();
  const a = x.analysis;
  if (
    !a ||
    !Array.isArray(a.inventory) ||
    !Array.isArray(a.monthlyChurn) ||
    !Array.isArray(a.paidChannels) ||
    !Array.isArray(a.limitations) ||
    !a.model
  )
    fail();
  for (const key of [
    "activeCustomers",
    "activePostpaid",
    "estimatedActiveBase",
    "notesTotal",
    "notesUnknown",
    "notesInterpreted",
    "notesHumanValidated",
    "matureComparisons",
    "holdoutRowsWithOtherCampaignContact",
    "copyAuditCount",
  ])
    if (!finite(a[key]) || a[key] < 0) fail();
  if (
    a.pilot !== undefined &&
    (!isPilotSimulation(a.pilot) || a.pilot.source !== "case")
  )
    fail();
  if (a.processor !== undefined) {
    const p = a.processor;
    const tables = ["subscribers", "support_tickets", "campaigns", "campaign_copy", "campaign_contacts"];
    const count = (n: unknown): n is number => Number.isSafeInteger(n) && (n as number) >= 0;
    if (
      !p || p.name !== "Vincent Samuel cleaner" ||
      typeof p.sourceCommit !== "string" || !/^[a-f0-9]{40}$/.test(p.sourceCommit) ||
      p.status !== "cleaning_verified" || p.inputHashesVerified !== true || p.databaseIntegrity !== "ok" ||
      !count(p.auditChecks) || !count(p.checksWithFindings) || p.checksWithFindings > p.auditChecks ||
      !p.tables || typeof p.tables !== "object" || Object.keys(p.tables).length !== tables.length ||
      tables.some((name) => !count(p.tables[name])) ||
      p.tables.support_tickets !== a.notesTotal ||
      !tables.every((name) => a.inventory.some((row: { file: string; clean_rows: number }) =>
        row.file === `${name}.csv` && row.clean_rows === p.tables[name]))
    ) fail();
  }
  if (a.sentiment !== undefined) {
    const s = a.sentiment as SentimentSummary;
    if (
      !validSentimentCounts(s) ||
      s.total !== a.notesTotal ||
      typeof s.model !== "string" ||
      typeof s.revision !== "string" ||
      !finite(s.minimumScore) ||
      s.minimumScore < 0.5 ||
      s.minimumScore > 1 ||
      typeof s.cleanNotesSha256 !== "string" ||
      !/^[a-f0-9]{64}$/.test(s.cleanNotesSha256) ||
      !Array.isArray(s.byMonth) ||
      !Array.isArray(s.byCategory)
    )
      fail();
    for (const [rawGroups, field, pattern] of [
      [s.byMonth, "month", monthPattern],
      [s.byCategory, "category", /^[a-z_]+$/],
    ] as const) {
      const groups = rawGroups as (SentimentCounts &
        Partial<Record<typeof field, string>>)[];
      const seen = new Set<string>();
      for (const row of groups) {
        const name = row?.[field];
        if (
          !validSentimentCounts(row) ||
          typeof name !== "string" ||
          !pattern.test(name) ||
          seen.has(name)
        )
          fail();
        else seen.add(name);
      }
      for (const key of polarities) {
        const sum = groups.reduce(
          (count: number, row: SentimentCounts) => count + row[key],
          0,
        );
        if (sum > s[key] || (field === "category" && sum !== s[key])) fail();
      }
    }
  }
  if (
    typeof a.cutoff !== "string" ||
    typeof a.outcomesThrough !== "string" ||
    !a.limitations.every((s: unknown) => typeof s === "string")
  )
    fail();
  if (
    typeof a.model.status !== "string" ||
    (a.model.limitations !== undefined &&
      (!Array.isArray(a.model.limitations) ||
        !a.model.limitations.every((s: unknown) => typeof s === "string")))
  )
    fail();
  for (const key of ["auc", "cancel_category_rule_auc"])
    if (
      a.model[key] !== undefined &&
      a.model[key] !== null &&
      (!finite(a.model[key]) || a.model[key] < 0 || a.model[key] > 1)
    )
      fail();
  for (const key of ["train_customers", "evaluation_customers"])
    if (
      a.model[key] !== undefined &&
      (!finite(a.model[key]) || a.model[key] < 0)
    )
      fail();
  const ids = new Set<string>();
  for (const c of x.campaigns) {
    delete c.proposal;
    if (
      !c ||
      typeof c.id !== "string" ||
      ids.has(c.id) ||
      typeof c.name !== "string" ||
      typeof c.channel !== "string" ||
      typeof c.note !== "string"
    )
      fail();
    ids.add(c.id);
    if (
      !["retention", "upsell", "acquisition"].includes(c.goal) ||
      !["holdout", "attributed", "planned"].includes(c.evidence) ||
      !["Review", "Explore", "Draft"].includes(c.status)
    )
      fail();
    if (
      !finite(c.spend) ||
      c.spend < 0 ||
      !finite(c.audience) ||
      c.audience < 0 ||
      !finite(c.creditedMargin)
    )
      fail();
    if (
      (c.incrementalMargin !== null && !finite(c.incrementalMargin)) ||
      (c.lift !== null && (!finite(c.lift) || Math.abs(c.lift) > 1))
    )
      fail();
    if (
      c.evidence !== "holdout" &&
      (c.incrementalMargin !== null || c.lift !== null)
    )
      fail();
    if (
      c.month !== undefined &&
      (typeof c.month !== "string" || !monthPattern.test(c.month))
    )
      fail();
    if (
      c.audienceUnit !== undefined &&
      !["sends", "reach", "contacts"].includes(c.audienceUnit)
    )
      fail();
    const month = c.month ?? c.comparison?.month;
    c.month =
      typeof month === "string" && monthPattern.test(month) ? month : undefined;
    const channelType = c.comparison?.channel_type;
    c.audienceUnit ??=
      channelType === "owned"
        ? "sends"
        : channelType === "paid"
          ? "reach"
          : undefined;
    c.origin = "analysis";
    // Normalize only the aggregate evidence fields used by the inspector.
    delete c.holdout;
    const raw = c.comparison;
    if (
      c.evidence === "holdout" &&
      Number.isSafeInteger(raw?.treatment_sample_n) &&
      raw.treatment_sample_n > 0 &&
      Number.isSafeInteger(raw?.holdout_sample_n) &&
      raw.holdout_sample_n > 0
    ) {
      const low = raw.net_contribution_low_twd;
      const high = raw.net_contribution_high_twd;
      c.holdout = {
        treatmentRows: raw.treatment_sample_n,
        holdoutRows: raw.holdout_sample_n,
        sparse:
          typeof raw.uncertainty === "string" &&
          raw.uncertainty.startsWith("Sparse outcomes"),
        interval:
          c.incrementalMargin !== null &&
          finite(low) &&
          finite(high) &&
          low <= c.incrementalMargin &&
          c.incrementalMargin <= high
            ? [low, high]
            : null,
      };
    }
  }
  for (const p of x.trend)
    if (
      typeof p.date !== "string" ||
      !/^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/.test(p.date) ||
      !Number.isFinite(Date.parse(p.date)) ||
      !finite(p.incremental) ||
      !finite(p.attributed)
    )
      fail();
  for (const s of x.segments)
    if (
      !s ||
      !["Review", "Eligible", "Suppressed"].includes(s.state) ||
      !finite(s.count) ||
      s.count < 0 ||
      (s.unit !== undefined && !["customers", "notes"].includes(s.unit)) ||
      !["id", "name", "signal", "action"].every((k) => typeof s[k] === "string")
    )
      fail();
  for (const r of a.inventory)
    if (
      !r ||
      typeof r.file !== "string" ||
      !finite(r.raw_rows) ||
      !finite(r.clean_rows) ||
      typeof r.sha256 !== "string"
    )
      fail();
  for (const r of a.monthlyChurn)
    if (
      typeof r.month !== "string" ||
      !monthPattern.test(r.month) ||
      !finite(r.postpaid_at_risk_sample) ||
      !finite(r.left_sample) ||
      !Number.isSafeInteger(r.postpaid_at_risk_sample) ||
      !Number.isSafeInteger(r.left_sample) ||
      r.left_sample < 0 ||
      r.postpaid_at_risk_sample < r.left_sample ||
      (r.rate !== null && r.postpaid_at_risk_sample === 0) ||
      (r.rate !== null && (!finite(r.rate) || r.rate < 0 || r.rate > 1))
    )
      fail();
  for (const r of a.paidChannels)
    if (
      typeof r.channel !== "string" ||
      ![
        "spend_twd",
        "credited_revenue_twd",
        "attributed_roas",
        "attributed_margin_less_cost_twd",
      ].every((k) => finite(r[k]))
    )
      fail();
  return x as WorkspaceSnapshot;
}
