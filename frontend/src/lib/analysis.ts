import type {
  Campaign,
  GoalFilter,
  Period,
  TrendPoint,
} from "../data/contracts";

export const goalNames = {
  all: "All objectives",
  retention: "Retention",
  upsell: "Existing customers",
  acquisition: "Acquisition",
} as const;

export function filterCampaigns(
  campaigns: Campaign[],
  goal: GoalFilter,
  search = "",
) {
  const q = search.trim().toLowerCase();
  return campaigns.filter(
    (c) =>
      (goal === "all" || c.goal === goal) &&
      `${c.name} ${c.id} ${c.channel}`.toLowerCase().includes(q),
  );
}

/** Never coerce an unknown incremental outcome into zero or mix attribution into it. */
export function summarize(campaigns: Campaign[]) {
  const measured = campaigns.filter(
    (c) => c.evidence === "holdout" && c.incrementalMargin !== null,
  );
  return {
    spend: campaigns.reduce((sum, c) => sum + c.spend, 0),
    incrementalMargin: measured.length
      ? measured.reduce((sum, c) => sum + (c.incrementalMargin ?? 0), 0)
      : null,
    audience: campaigns.reduce((sum, c) => sum + c.audience, 0),
    comparisons: measured.length,
    count: campaigns.length,
  };
}

export function periodPoints(points: TrendPoint[], period: Period) {
  return points.slice(-{ "1m": 5, "3m": 13, "6m": 26 }[period]);
}

export function money(value: number | null, compact = false): string {
  if (value === null) return "—";
  const sign = value < 0 ? "−" : "";
  const abs = Math.abs(value);
  if (compact && abs >= 1_000_000)
    return `${sign}NT$${(abs / 1_000_000).toFixed(2)}M`;
  if (compact && abs >= 1000) return `${sign}NT$${(abs / 1000).toFixed(0)}k`;
  return `${sign}NT$${new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 }).format(abs)}`;
}

export function number(value: number) {
  return new Intl.NumberFormat("en-US").format(value);
}

export function exposureUnit(campaign: Campaign) {
  if (campaign.proposal) return "planned contacts";
  if (campaign.audienceUnit === "sends") return "reported sends";
  if (campaign.audienceUnit === "reach") return "reported reach";
  return campaign.origin === "analysis"
    ? "reported volume"
    : "example contacts";
}

export function campaignCsv(
  campaigns: Campaign[],
  origin: "demo" | "analysis" = "demo",
) {
  const safe = (value: unknown) => {
    let text = value == null ? "" : String(value);
    if (/^[\s]*[=+@\-]/.test(text) && typeof value !== "number") text = `'${text}`;
    return `"${text.replaceAll('"', '""')}"`;
  };
  const rows = [
    [
      "data_origin",
      "id",
      "name",
      "objective",
      "channel",
      "reported_volume",
      "volume_unit",
      "spend_ntd",
      "incremental_margin_ntd",
      "evidence",
    ],
    ...campaigns.map((c) => [
      c.proposal
        ? "OFFLINE_PROPOSAL_NOT_MEASURED"
        : origin === "analysis"
        ? "LOCAL_SYNTHETIC_CASE_ANALYSIS"
        : "SYNTHETIC_DEMO_NOT_MEASURED",
      c.id,
      c.name,
      c.goal,
      c.channel,
      c.audience,
      exposureUnit(c),
      c.spend,
      c.evidence === "holdout" ? c.incrementalMargin : null,
      c.evidence,
    ]),
  ];
  return "\uFEFF" + rows.map((row) => row.map(safe).join(",")).join("\r\n");
}
