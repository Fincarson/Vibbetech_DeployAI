import type { Campaign } from "../data/contracts";

export const performanceLanes = [
  {
    id: "positive",
    label: "Made money",
    description: "Earned more than it cost, compared with a held-back group.",
  },
  {
    id: "negative",
    label: "Lost money",
    description: "Cost more than it earned in its test.",
  },
  {
    id: "unmeasured",
    label: "Not tested yet",
    description: "No comparison group yet, or it exactly broke even.",
  },
] as const;

export function campaignLane(
  campaign: Campaign,
): (typeof performanceLanes)[number]["id"] {
  if (
    campaign.evidence !== "holdout" ||
    campaign.incrementalMargin === null ||
    campaign.incrementalMargin === 0
  )
    return "unmeasured";
  return campaign.incrementalMargin > 0 ? "positive" : "negative";
}

export function campaignEvidenceNote(campaign: Campaign) {
  if (campaign.evidence === "planned") return "Plan only";
  if (campaign.evidence === "attributed") return "Credited only";
  if (campaign.origin !== "analysis") return "Example test";
  if (campaign.holdout?.sparse) return "Few results";
  const interval = campaign.holdout?.interval;
  if (!interval) return "Range unknown";
  if (interval[0] <= 0 && interval[1] >= 0) return "Range includes break-even";
  return "Tested";
}
