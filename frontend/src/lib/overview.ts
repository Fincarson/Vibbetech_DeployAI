import type { WorkspaceSnapshot } from "../data/contracts";
import { demoChurn } from "../data/demo";
import { money, number, summarize } from "./analysis";

export interface OverviewPoint {
  date: string;
  value: number;
  detail?: string;
  comparison?: number;
}

export interface OverviewSeries {
  id: "churn" | "contribution" | "spend" | "review";
  label: string;
  title: string;
  value: string;
  context: string;
  unit: string;
  scope: string;
  points: OverviewPoint[];
  format: (value: number, compact?: boolean) => string;
}

const displayMonth = new Intl.DateTimeFormat("en", {
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

const rate = (value: number) => value.toFixed(2);

export function overviewSeries(snapshot: WorkspaceSnapshot): OverviewSeries[] {
  const isCase = snapshot.mode === "analysis";
  const metrics = summarize(snapshot.campaigns);
  const churn = (isCase ? (snapshot.analysis?.monthlyChurn ?? []) : demoChurn)
    .filter((row) => row.rate !== null)
    .sort((a, b) => a.month.localeCompare(b.month))
    .map((row) => ({
      date: row.month + "-01",
      value: 100 * (row.rate ?? 0),
      detail: `${number(row.left_sample)} left out of ${number(row.postpaid_at_risk_sample)} at-risk postpaid sample customers`,
    }));
  const latest = churn.at(-1);

  const months = new Map<
    string,
    {
      spend: number;
      count: number;
      holdouts: number;
      sends: number | null;
      net: number;
    }
  >();
  for (const campaign of snapshot.campaigns) {
    if (!campaign.month) continue;
    const month = months.get(campaign.month) ?? {
      spend: 0,
      count: 0,
      holdouts: 0,
      sends: 0,
      net: 0,
    };
    month.spend += campaign.spend;
    month.count += 1;
    if (
      campaign.evidence === "holdout" &&
      campaign.incrementalMargin !== null
    ) {
      month.holdouts += 1;
      month.sends =
        month.sends !== null && campaign.audienceUnit === "sends"
          ? month.sends + campaign.audience
          : null;
      month.net += campaign.incrementalMargin;
    }
    months.set(campaign.month, month);
  }

  const spend = [...months.entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([month, row]) => ({
      date: month + "-01",
      value: row.spend,
      detail: `${row.count} ${row.count === 1 ? "campaign" : "campaigns"} · ${money(row.spend / row.count)} average spend per campaign`,
    }));

  const contribution = metrics.comparisons
    ? snapshot.trend.map((row) => {
        const month = isCase ? months.get(row.date.slice(0, 7)) : undefined;
        return {
          date: row.date,
          value: row.incremental,
          comparison: row.attributed,
          detail: month?.sends
            ? `${month.holdouts} holdout campaigns · ${money((1000 * month.net) / month.sends)} net per 1,000 reported sends this month`
            : undefined,
        };
      })
    : [];
  const notes =
    snapshot.analysis?.sentiment?.byMonth
      .filter((row) => row.total > 0)
      .sort((a, b) => a.month.localeCompare(b.month))
      .map((row) => ({
        date: row.month + "-01",
        value: (100 * row.unknown) / row.total,
        detail: `${number(row.unknown)} queued for review out of ${number(row.total)} support notes`,
      })) ?? [];

  const series: OverviewSeries[] = [
    {
      id: "churn",
      label: "Postpaid churn",
      title: "Monthly postpaid churn",
      value: latest ? rate(latest.value) + " per 100" : "Unavailable",
      context: latest
        ? `${displayMonth.format(new Date(latest.date))} · at-risk sample customers`
        : "Open a case analysis with churn history",
      unit: "Left per 100 at-risk postpaid sample customers",
      scope:
        "The denominator is postpaid sample customers who had not left before the month began. The case uses the latest known plan as a proxy.",
      points: churn,
      format: rate,
    },
    {
      id: "contribution",
      label: "Holdout contribution",
      title: "Cumulative campaign contribution",
      value: money(contribution.at(-1)?.value ?? null, true),
      context: isCase
        ? `Cumulative · ${metrics.comparisons} campaigns with holdouts`
        : "Cumulative example · NT$",
      unit: isCase
        ? "Net NT$ · cumulative across available holdout months"
        : "Net NT$ · cumulative example",
      scope: isCase
        ? "The holdout estimate uses booked six-month finance credit after campaign costs. The attribution line uses the same campaigns. Customers can appear in multiple campaigns."
        : "This example series is separate from the example campaign ledger.",
      points: contribution,
      format: money,
    },
    {
      id: "spend",
      label: "Campaign spend",
      title: "Monthly campaign spend",
      value: money(metrics.spend, true),
      context: `Total NT$ across ${metrics.count} campaigns`,
      unit: "NT$ · all campaigns with a reported month",
      scope: isCase
        ? "Whole-base campaign costs include offers, sending, media, and creative. Each point totals spend for the month."
        : "These monthly totals come from the example campaign ledger.",
      points: spend,
      format: money,
    },
  ];
  const latestNotes = notes.at(-1);
  if (latestNotes) {
    series.push({
      id: "review",
      label: "Support review",
      title: "Support notes needing review",
      value: rate(latestNotes.value) + " per 100",
      context: `${displayMonth.format(new Date(latestNotes.date))} · support notes`,
      unit: "Queued per 100 dated support notes",
      scope:
        "The queue includes blank and uncertain notes. These are note-level counts. The sentiment models are awaiting human validation.",
      points: notes,
      format: rate,
    });
  }
  return series;
}

export function recentPoints(points: OverviewPoint[], months: 3 | 6 | "all") {
  const last = points.at(-1);
  if (!last || months === "all") return points;
  const date = new Date(last.date);
  const start = Date.UTC(
    date.getUTCFullYear(),
    date.getUTCMonth() - months + 1,
    1,
  );
  return points.filter((point) => Date.parse(point.date) >= start);
}
