import { expect, it } from "vitest";
import { parseCampaignProposals } from "../src/lib/campaignProposals";
import { parseCampaignsCsv } from "../src/lib/campaignImport";
import { campaignCsv, summarize } from "../src/lib/analysis";

const row = { id: "B1", objective: "retention", channel: "SMS", offer: "Data boost", reserved: 1000, contacts: 50,
  low: -100, base: 200, high: 400, verdict: "pass", firstSend: "2026-07-08", lastSend: "2026-08-29" };
const file = (r: object[] = [row]) => JSON.stringify({ schemaVersion: 1, kind: "campaign-proposals", generatedAt: "2026-07-01T00:00:00Z", campaigns: r });
it("keeps reservations and forecasts out of measured results", () => {
  const [c] = parseCampaignProposals(file());
  expect(c.id).toBe("proposal:B1");
  expect(c.proposal?.reserved).toBe(1000);
  expect([c.spend, c.creditedMargin, c.incrementalMargin, c.lift]).toEqual([0, 0, null, null]);
  expect(c.evidence).toBe("planned");
  expect(summarize([c]).incrementalMargin).toBeNull();
  expect(campaignCsv([c])).toContain("OFFLINE_PROPOSAL_NOT_MEASURED");
});
it("rejects malformed values, private fields, duplicate IDs and invalid dates", () => {
  for (const patch of [{ reserved: -1 }, { base: 10000 }, { firstSend: "2026-02-30" }, { lastSend: "2025-01-01" }, { sub_id: "PRIVATE" }, { id: "../../escape" }, { objective: "__proto__" }]) {
    expect(() => parseCampaignProposals(file([{ ...row, ...patch }]))).toThrow();
  }
  expect(() => parseCampaignProposals(file([row, row]))).toThrow();
});
it("renders markup as data and rejects malformed campaign result CSVs", () => {
  expect(parseCampaignProposals(file([{ ...row, offer: "<script>alert(1)</script>" }]))[0].name).toContain("<script>");
  const header = "campaign_id,month,channel,offer,objective,spend_twd,sent,revenue_twd\n";
  for (const line of ["C,2026-99,SMS,Offer,retention,1,2,3", "C,2026-01,SMS,Offer,retention,NaN,2,3", "C,2026-01,SMS,Offer,retention,1,-2,3"]) {
    expect(() => parseCampaignsCsv(header + line)).toThrow();
  }
  const line = "C,2026-01,SMS,Offer,retention,1,2,3\n";
  expect(() => parseCampaignsCsv(header + line + line)).toThrow();
});
