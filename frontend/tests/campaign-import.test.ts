import { expect, it } from "vitest";
import { parseCampaignsCsv } from "../src/lib/campaignImport";

it("imports a case roaming campaign as existing-customer growth without inventing incremental profit", () => {
  const [campaign] = parseCampaignsCsv(
    "campaign_id,month,channel,offer,objective,spend_twd,sent,revenue_twd\n" +
      "DEMO-ROAM,2026-05,LINE,Roaming pass,roaming,1000,400,2000\n",
  );
  expect(campaign.goal).toBe("upsell");
  expect(campaign.evidence).toBe("attributed");
  expect(campaign.incrementalMargin).toBeNull();
  expect(campaign.creditedMargin).toBe(1200);
});
