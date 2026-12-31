import type { PilotSimulation } from "./pilot";

/** NT$ values are numeric dollars. Pilot assumptions use labeled basis points or percentages. */
export type Goal = "retention" | "upsell" | "acquisition";
export type GoalFilter = Goal | "all";
export type View =
  | "overview"
  | "notes"
  | "connectors"
  | "campaigns"
  | "customers"
  | "experiments"
  | "workspace";
export type Evidence = "holdout" | "attributed" | "planned";
export type Period = "1m" | "3m" | "6m";

export interface CampaignCopyPreview {
  idea: string;
  channel: string;
  audience: string;
  offer: string;
  offerTerms: string;
  agentRules: string;
  copySource: "ai" | "template";
  brandChecked?: boolean;
  demo: boolean;
  variants: {
    number: number;
    recommended: boolean;
    careOnly: boolean;
    copySource?: "ai" | "template";
    fields: { field: "subject" | "title" | "headline" | "cta"; text: string }[];
    body: string;
  }[];
}

export interface Campaign {
  origin?: "analysis";
  id: string;
  name: string;
  goal: Goal;
  channel: string;
  audience: number;
  audienceUnit?: "sends" | "reach" | "contacts";
  month?: string;
  spend: number;
  incrementalMargin: number | null;
  creditedMargin: number;
  lift: number | null;
  evidence: Evidence;
  proposal?: { reserved: number; low: number; base: number; high: number; verdict: "pass" | "blocked"; firstSend: string; lastSend: string };
  copyPreview?: CampaignCopyPreview;
  holdout?: {
    treatmentRows: number;
    holdoutRows: number;
    sparse: boolean;
    interval: [number, number] | null;
  };
  status: "Review" | "Explore" | "Draft";
  note: string;
}

export interface TrendPoint {
  date: string;
  attributed: number;
  incremental: number;
}

export interface AudienceSegment {
  id: string;
  name: string;
  count: number;
  unit?: "customers" | "notes";
  signal: string;
  action: string;
  state: "Review" | "Eligible" | "Suppressed";
}

export interface WorkspaceSnapshot {
  schemaVersion: 1 | 2;
  mode: "demo" | "analysis";
  provenance: { label: string; description: string; generatedAt: string };
  campaigns: Campaign[];
  trend: TrendPoint[];
  segments: AudienceSegment[];
  analysis?: AnalysisSummary;
}

export interface SentimentCounts {
  total: number;
  negative: number;
  neutral: number;
  positive: number;
  unknown: number;
}

export interface SentimentSummary extends SentimentCounts {
  model: string;
  revision: string;
  minimumScore: number;
  cleanNotesSha256: string;
  byMonth: (SentimentCounts & { month: string })[];
  byCategory: (SentimentCounts & { category: string })[];
}

export interface AnalysisSummary {
  cutoff: string;
  outcomesThrough: string;
  inventory: {
    file: string;
    raw_rows: number;
    clean_rows: number;
    sha256: string;
  }[];
  activeCustomers: number;
  activePostpaid: number;
  estimatedActiveBase: number;
  notesTotal: number;
  notesUnknown: number;
  notesInterpreted: number;
  notesHumanValidated: number;
  sentiment?: SentimentSummary;
  pilot?: PilotSimulation;
  processor?: {
    name: string;
    sourceCommit: string;
    status: "cleaning_verified";
    inputHashesVerified: true;
    databaseIntegrity: "ok";
    tables: Record<string, number>;
    auditChecks: number;
    checksWithFindings: number;
  };
  monthlyChurn: MonthlyChurn[];
  paidChannels: {
    channel: string;
    spend_twd: number;
    credited_revenue_twd: number;
    attributed_roas: number;
    attributed_margin_less_cost_twd: number;
  }[];
  matureComparisons: number;
  holdoutRowsWithOtherCampaignContact: number;
  copyAuditCount: number;
  model: {
    status: string;
    auc?: number | null;
    cancel_category_rule_auc?: number | null;
    train_customers?: number;
    evaluation_customers?: number;
    limitations?: string[];
  };
  limitations: string[];
}

export interface MonthlyChurn {
  month: string;
  postpaid_at_risk_sample: number;
  left_sample: number;
  rate: number | null;
}

/** Replace the implementation, not the view components, when analytics are ready. */
export interface AnalysisRepository {
  load(signal?: AbortSignal): Promise<WorkspaceSnapshot>;
}
