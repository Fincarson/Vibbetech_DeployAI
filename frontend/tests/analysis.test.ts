import { describe, expect, it } from "vitest";
import { demoSnapshot } from "../src/data/demo";
import {
  campaignCsv,
  filterCampaigns,
  periodPoints,
  summarize,
} from "../src/lib/analysis";

describe("analytics boundary", () => {
  it("excludes projections and attributed outcomes from incremental totals", () => {
    expect(summarize(demoSnapshot.campaigns).incrementalMargin).toBe(216000);
    expect(
      summarize(
        demoSnapshot.campaigns.filter((c) => c.evidence === "attributed"),
      ).incrementalMargin,
    ).toBeNull();
    expect(summarize([]).incrementalMargin).toBeNull();
  });
  it("combines objective and normalized search filters", () => {
    expect(
      filterCampaigns(demoSnapshot.campaigns, "upsell", "  SMS ").map(
        (c) => c.id,
      ),
    ).toEqual(["DEMO-001"]);
    expect(filterCampaigns(demoSnapshot.campaigns, "retention", "SMS")).toEqual(
      [],
    );
  });
  it("labels exported fixtures and leaves unknown incremental outcomes blank", () => {
    const row = campaignCsv([demoSnapshot.campaigns[4]]);
    expect(row).toContain("SYNTHETIC_DEMO_NOT_MEASURED");
    expect(row).toContain('"460000","","attributed"');
  });
  it("keeps temporal windows ordered without mutating source data", () => {
    expect(periodPoints(demoSnapshot.trend, "1m")).toHaveLength(5);
    expect(periodPoints(demoSnapshot.trend, "3m")[0].date).toBe(
      demoSnapshot.trend[13].date,
    );
    expect(demoSnapshot.trend).toHaveLength(26);
  });
});
