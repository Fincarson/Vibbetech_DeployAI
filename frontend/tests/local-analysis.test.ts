import { expect, it } from "vitest";
import { parseLocalAnalysis } from "../src/data/local";
import { campaignCsv } from "../src/lib/analysis";
import { demoSnapshot } from "../src/data/demo";

function payload() {
  return {
    ...structuredClone(demoSnapshot),
    schemaVersion: 2,
    mode: "analysis",
    campaigns: [structuredClone(demoSnapshot.campaigns[0])],
    analysis: {
      cutoff: "2026-07-01",
      outcomesThrough: "2026-06-30",
      inventory: [],
      monthlyChurn: [],
      paidChannels: [],
      limitations: ["Sparse outcomes"],
      model: { status: "not_evaluated" },
      activeCustomers: 100,
      activePostpaid: 50,
      estimatedActiveBase: 13000,
      notesTotal: 10,
      notesUnknown: 10,
      notesInterpreted: 0,
      notesHumanValidated: 0,
      matureComparisons: 1,
      holdoutRowsWithOtherCampaignContact: 0,
      copyAuditCount: 0,
    },
  };
}
it("labels locally imported analyses and exports their actual origin", () => {
  const x = payload();
  x.campaigns[0].incrementalMargin = -500;
  const loaded = parseLocalAnalysis(JSON.stringify(x));
  expect(loaded.campaigns[0].origin).toBe("analysis");
  expect(campaignCsv(loaded.campaigns, loaded.mode)).toContain(
    "LOCAL_SYNTHETIC_CASE_ANALYSIS",
  );
  expect(loaded.campaigns[0].incrementalMargin).toBe(-500);
});
it("rejects attributed outcomes disguised as incremental margin", () => {
  const x = payload();
  x.campaigns[0].evidence = "attributed";
  expect(() => parseLocalAnalysis(JSON.stringify(x))).toThrow(
    /supported analysis/,
  );
});
it("rejects duplicate campaign IDs and invalid required numeric data", () => {
  const x = payload();
  x.campaigns.push(x.campaigns[0]);
  expect(() => parseLocalAnalysis(JSON.stringify(x))).toThrow();
  const y = payload();
  y.analysis.notesUnknown = -1;
  expect(() => parseLocalAnalysis(JSON.stringify(y))).toThrow();
});

it("loads sentiment aggregates and rejects counts that double-count notes", () => {
  const counts = {
    total: 10,
    negative: 3,
    neutral: 4,
    positive: 1,
    unknown: 2,
  };
  const sentiment = {
    ...counts,
    model: "Test model",
    revision: "fixture",
    minimumScore: 0.8,
    cleanNotesSha256: "a".repeat(64),
    byMonth: [{ month: "2026-06", ...counts, total: 9, unknown: 1 }],
    byCategory: [{ category: "billing", ...counts }],
  };
  const original = payload();
  const x = { ...original, analysis: { ...original.analysis, sentiment } };
  expect(
    parseLocalAnalysis(JSON.stringify(x)).analysis?.sentiment?.negative,
  ).toBe(3);
  sentiment.byMonth.push({ month: "2026-05", ...counts });
  expect(() => parseLocalAnalysis(JSON.stringify(x))).toThrow(
    /supported analysis/,
  );
});
