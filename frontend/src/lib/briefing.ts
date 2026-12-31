import type {
  AudienceSegment,
  Campaign,
  View,
  WorkspaceSnapshot,
} from "../data/contracts";
import { money, number, summarize } from "./analysis";
import { overviewSeries } from "./overview";
import { reasonNames, type NotesRun } from "./notes";

/** How much a number can be trusted, in words a busy reader can act on. */
export type Certainty = "tested" | "credited" | "plan" | "count";

export const certaintyNames: Record<Certainty, string> = {
  tested: "Tested",
  credited: "Credited only",
  plan: "Plan only",
  count: "Count",
};

export const certaintyHelp: Record<Certainty, string> = {
  tested:
    "Compared with similar customers who did not receive the campaign. The most reliable kind of result.",
  credited:
    "The sales system credited revenue to the campaign, but nothing was compared, so we cannot say it caused the sales.",
  plan: "A proposal or draft. It has not run yet.",
  count: "A count of customers or notes, not a result.",
};

export function campaignCertainty(campaign: Campaign): Certainty {
  if (campaign.evidence === "holdout" && campaign.incrementalMargin !== null)
    return "tested";
  if (campaign.evidence === "attributed") return "credited";
  return "plan";
}

/** Short label for a campaign's evidence, distinguishing demo examples. */
export function certaintyLabel(campaign: Campaign) {
  const certainty = campaignCertainty(campaign);
  if (certainty !== "tested") return certaintyNames[certainty];
  if (campaign.origin !== "analysis") return "Example test";
  if (campaign.holdout?.sparse) return "Tested · few results";
  return "Tested";
}

export type FindingTone = "fix" | "test" | "care" | "keep" | "review";

export interface Finding {
  id: string;
  tone: FindingTone;
  title: string;
  reason: string;
  certainty: Certainty;
  certaintyLabel: string;
  figure?: { label: string; value: string };
  facts: { label: string; value: string }[];
  action:
    | { label: string; kind: "campaign"; campaign: Campaign }
    | { label: string; kind: "view"; view: View };
}

export interface Recommendation {
  title: string;
  rationale: string;
  facts: { label: string; value: string }[];
}

export interface Briefing {
  week: string;
  dataLabel: string;
  recommendation: Recommendation;
  findings: Finding[];
  glance: { label: string; value: string; note: string }[];
}

const monthName = new Intl.DateTimeFormat("en", {
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});
const shortMonth = new Intl.DateTimeFormat("en", {
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

const quote = (name: string, month?: string) => {
  const suffix = month ? ` · ${month}` : "";
  const clean =
    suffix && name.endsWith(suffix) ? name.slice(0, -suffix.length) : name;
  return `“${clean}”`;
};

function segmentUnit(segment: AudienceSegment) {
  return segment.unit === "notes" ? "support notes" : "customers";
}

function campaignFacts(campaign: Campaign) {
  const certainty = campaignCertainty(campaign);
  const facts = [
    { label: "Spend", value: money(campaign.spend) },
    certainty === "tested"
      ? {
          label: "Result after costs",
          value: money(campaign.incrementalMargin),
        }
      : certainty === "credited"
        ? { label: "Sales credit", value: money(campaign.creditedMargin) }
        : { label: "Result", value: "Not measured yet" },
    {
      label: "Channel",
      value: campaign.month
        ? `${campaign.channel} · ${shortMonth.format(new Date(campaign.month + "-01"))}`
        : campaign.channel,
    },
  ];
  const interval = campaign.holdout?.interval;
  if (certainty === "tested" && interval)
    facts.push({
      label: "Likely range",
      value: `${money(interval[0], true)} to ${money(interval[1], true)}`,
    });
  return facts;
}

/**
 * Turns the loaded workspace into a weekly briefing. Every sentence is derived
 * from the snapshot, so the advice changes when the team opens new analysis.
 */
export function buildBriefing(
  snapshot: WorkspaceSnapshot,
  notes?: NotesRun | null,
): Briefing {
  const isCase = snapshot.mode === "analysis";
  const series = overviewSeries(snapshot);
  const churn = series.find((s) => s.id === "churn")?.points ?? [];
  const latest = churn.at(-1);
  const previous = churn.at(-2);
  const latestMonth = latest
    ? monthName.format(new Date(latest.date))
    : undefined;
  const week = isCase
    ? `Through ${snapshot.analysis?.cutoff ?? snapshot.provenance.generatedAt}`
    : latestMonth
      ? `Through ${latestMonth}`
      : "Latest available";

  let churnSentence = "";
  if (latest) {
    const now = latest.value.toFixed(2);
    churnSentence = `Postpaid churn was ${now} per 100 customers in ${latestMonth}`;
    if (previous) {
      const before = previous.value.toFixed(2);
      const prevMonth = new Intl.DateTimeFormat("en", {
        month: "long",
        timeZone: "UTC",
      }).format(new Date(previous.date));
      churnSentence +=
        latest.value > previous.value + 0.005
          ? `, up from ${before} in ${prevMonth}. `
          : latest.value < previous.value - 0.005
            ? `, down from ${before} in ${prevMonth}. `
            : `, level with ${prevMonth}. `;
    } else churnSentence += ". ";
  }

  const recommendation: Recommendation = {
    title: "Start a care\u2011first retention pilot this quarter.",
    rationale: `${churnSentence}Resolve open billing concerns first, then test one approved data boost with eligible, consenting postpaid customers. Treat the pilot as a way to buy evidence, not quick profit: the pilot plan shows its cost and whether it pays back.`,
    facts: [
      { label: "Test period", value: "90 days" },
      { label: "Budget ceiling", value: "NT$2.5M" },
      {
        label: "We will measure",
        value: "Cancellations per 100 customers, against a held-back group",
      },
    ],
  };

  const findings: Finding[] = [];
  const campaigns = snapshot.campaigns;

  if (notes && notes.explicit + notes.possible > 0) {
    const leaving = notes.explicit + notes.possible;
    const topReason = notes.results
      .filter((r) => r.intent === "explicit" || r.intent === "possible")
      .reduce<Record<string, number>>((acc, r) => {
        acc[r.reason] = (acc[r.reason] ?? 0) + 1;
        return acc;
      }, {});
    const [reason] =
      Object.entries(topReason).sort((a, b) => b[1] - a[1])[0] ?? [];
    findings.push({
      id: "care-leaving-notes",
      tone: "care",
      title: `Call the ${number(leaving)} ${leaving === 1 ? "customer" : "customers"} whose notes say they may leave`,
      reason: `${notes.explicit} said they will leave and ${notes.possible} might.${reason && reason !== "unknown" ? ` Most mention: ${reasonNames[reason as keyof typeof reasonNames].toLowerCase()}.` : ""} Care can take up to 2,000 calls a month.`,
      certainty: "count",
      certaintyLabel: "AI label · unreviewed",
      figure: { label: "Customers", value: number(leaving) },
      facts: [
        { label: "Say they will leave", value: number(notes.explicit) },
        { label: "Might leave", value: number(notes.possible) },
        { label: "Notes checked", value: number(notes.total) },
      ],
      action: { label: "Open support notes", kind: "view", view: "notes" },
    });
  }
  const tested = campaigns.filter((c) => campaignCertainty(c) === "tested");

  const losing = tested
    .filter((c) => (c.incrementalMargin ?? 0) < 0)
    .sort((a, b) => (a.incrementalMargin ?? 0) - (b.incrementalMargin ?? 0));
  for (const c of losing.slice(0, 2)) {
    findings.push({
      id: `fix-${c.id}`,
      tone: "fix",
      title: `Rework or stop ${quote(c.name, c.month)}`,
      reason: `It lost ${money(Math.abs(c.incrementalMargin ?? 0), true)} after costs, compared with similar customers who did not receive it.${c.holdout?.sparse ? " Few customers responded, so read this as a warning rather than a verdict." : ""}`,
      certainty: "tested",
      certaintyLabel: certaintyLabel(c),
      figure: {
        label: "Result after costs",
        value: money(c.incrementalMargin, true),
      },
      facts: campaignFacts(c),
      action: { label: "Open the campaign", kind: "campaign", campaign: c },
    });
  }

  const unproven = campaigns
    .filter((c) => c.evidence === "attributed")
    .sort((a, b) => b.spend - a.spend)[0];
  if (unproven)
    findings.push({
      id: `test-${unproven.id}`,
      tone: "test",
      title: `Test ${quote(unproven.name, unproven.month)} before spending more`,
      reason: `It cost ${money(unproven.spend, true)}. Its ${money(unproven.creditedMargin, true)} comes from sales credit with no comparison group, so we cannot tell whether it paid for itself.`,
      certainty: "credited",
      certaintyLabel: certaintyNames.credited,
      figure: { label: "Spend", value: money(unproven.spend, true) },
      facts: campaignFacts(unproven),
      action: {
        label: "Open the campaign",
        kind: "campaign",
        campaign: unproven,
      },
    });

  const held = snapshot.segments
    .filter((s) => s.state === "Suppressed")
    .sort((a, b) => b.count - a.count)[0];
  if (held)
    findings.push({
      id: `care-${held.id}`,
      tone: "care",
      title: `Keep ${number(held.count)} ${segmentUnit(held)} with an open concern out of promotions`,
      reason: `${held.name}: ${held.signal.charAt(0).toLowerCase()}${held.signal.slice(1)}. ${held.action}.`,
      certainty: "count",
      certaintyLabel: isCase ? "Case count" : "Example count",
      figure: { label: "Customers", value: number(held.count) },
      facts: [
        { label: "Group", value: held.name },
        { label: "Status", value: "Held from promotions" },
        { label: "Next step", value: held.action },
      ],
      action: { label: "Open customers", kind: "view", view: "customers" },
    });

  const best = tested
    .filter((c) => (c.incrementalMargin ?? 0) > 0)
    .sort((a, b) => (b.incrementalMargin ?? 0) - (a.incrementalMargin ?? 0))[0];
  if (best) {
    const interval = best.holdout?.interval;
    const uncertain = interval && interval[0] <= 0 && interval[1] >= 0;
    findings.push({
      id: `keep-${best.id}`,
      tone: "keep",
      title: `Keep ${quote(best.name, best.month)} running`,
      reason: `It earned ${money(best.incrementalMargin, true)} more than it cost, compared with customers who did not receive it.${uncertain ? " The likely range still includes break-even, so keep testing it." : ""}`,
      certainty: "tested",
      certaintyLabel: certaintyLabel(best),
      figure: {
        label: "Result after costs",
        value: money(best.incrementalMargin, true),
      },
      facts: campaignFacts(best),
      action: { label: "Open the campaign", kind: "campaign", campaign: best },
    });
  }

  const review = snapshot.segments
    .filter((s) => s.state === "Review")
    .sort((a, b) => b.count - a.count);
  for (const s of review.slice(0, 2)) {
    findings.push({
      id: `review-${s.id}`,
      tone: "review",
      title: `Review ${number(s.count)} ${segmentUnit(s)}: ${s.name.charAt(0).toLowerCase()}${s.name.slice(1)}`,
      reason: `${s.signal}. ${s.action}.`,
      certainty: "count",
      certaintyLabel: isCase ? "Case count" : "Example count",
      figure: {
        label: segmentUnit(s) === "support notes" ? "Notes" : "Customers",
        value: number(s.count),
      },
      facts: [
        { label: "Group", value: s.name },
        { label: "Status", value: "Needs a person to review" },
        { label: "Next step", value: s.action },
      ],
      action: { label: "Open customers", kind: "view", view: "customers" },
    });
  }

  const metrics = summarize(campaigns);
  const glance = [
    {
      label: "Postpaid churn",
      value: latest ? `${latest.value.toFixed(2)} per 100` : "Not available",
      note: latestMonth
        ? `Customers who left in ${latestMonth}`
        : "No churn history loaded",
    },
    {
      label: "Tested campaigns, after costs",
      value: money(metrics.incrementalMargin, true),
      note: `${metrics.comparisons} of ${metrics.count} campaigns were tested`,
    },
    {
      label: "Campaign spend",
      value: money(metrics.spend, true),
      note: `Across ${metrics.count} campaigns`,
    },
  ];

  return {
    week,
    dataLabel: isCase ? "Case analysis" : "Demo data (synthetic)",
    recommendation,
    findings: findings.slice(0, 6),
    glance,
  };
}
