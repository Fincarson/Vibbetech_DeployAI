// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { useState } from "react";
import { afterEach, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import LocalAnalysis from "../src/components/LocalAnalysis";
import { demoSnapshot } from "../src/data/demo";
import { parseLocalAnalysis } from "../src/data/local";
import type { WorkspaceSnapshot } from "../src/data/contracts";

afterEach(cleanup);

function fixture(): WorkspaceSnapshot {
  const tables = { subscribers: 2, support_tickets: 1, campaigns: 1, campaign_copy: 1, campaign_contacts: 2 };
  return {
    ...structuredClone(demoSnapshot), schemaVersion: 2, mode: "analysis",
    campaigns: [structuredClone(demoSnapshot.campaigns[0])],
    analysis: {
      cutoff: "2026-07-01", outcomesThrough: "2026-06-30",
      inventory: Object.entries(tables).map(([name, n]) => ({ file: `${name}.csv`, raw_rows: n, clean_rows: n, sha256: "a".repeat(64) })),
      activeCustomers: 2, activePostpaid: 2, estimatedActiveBase: 260,
      notesTotal: 1, notesUnknown: 1, notesInterpreted: 0, notesHumanValidated: 0,
      monthlyChurn: [], paidChannels: [], matureComparisons: 1, holdoutRowsWithOtherCampaignContact: 0,
      copyAuditCount: 0, model: { status: "insufficient_training_data" }, limitations: ["Synthetic test only"],
      processor: {
        name: "Vincent Samuel cleaner", sourceCommit: "5".repeat(40), status: "cleaning_verified",
        inputHashesVerified: true, databaseIntegrity: "ok", tables, auditChecks: 20, checksWithFindings: 2,
      },
    },
  };
}

it("validates processor verification claims and reconciles source table counts", () => {
  expect(parseLocalAnalysis(JSON.stringify(fixture())).analysis?.processor?.status).toBe("cleaning_verified");
  for (const change of [
    { inputHashesVerified: false }, { databaseIntegrity: "failed" },
    { checksWithFindings: 21 }, { auditChecks: 1.5 }, { sourceCommit: "unversioned" },
    { tables: { ...fixture().analysis!.processor!.tables, support_tickets: 2 } },
  ]) {
    const x = fixture();
    Object.assign(x.analysis!.processor!, change);
    expect(() => parseLocalAnalysis(JSON.stringify(x))).toThrow(/supported analysis/);
  }
});

function ImportHarness() {
  const [snapshot, setSnapshot] = useState(demoSnapshot);
  return <LocalAnalysis snapshot={snapshot} onImport={setSnapshot} onDemo={() => setSnapshot(demoSnapshot)} />;
}

async function importAndInspect(text: string) {
  render(<ImportHarness />);
  expect(screen.queryByLabelText("Processor verification")).toBeNull();
  const file = new File([text], "workspace.json", { type: "application/json" });
  Object.defineProperty(file, "text", { value: async () => text });
  fireEvent.change(screen.getByLabelText("Choose local analysis JSON"), { target: { files: [file] } });
  await screen.findByRole("heading", { name: "Vincent Samuel cleaner · cleaning verified" });
  expect(screen.getByText(/Input hashes unchanged/)).toBeTruthy();
  expect(screen.getByText(/Recommendations still require review/)).toBeTruthy();
  expect(screen.getByText("Notes awaiting interpretation")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Return to demo" }));
  expect(screen.queryByLabelText("Processor verification")).toBeNull();
}

it("imports a processor snapshot, shows verification and restores the demo", async () => {
  await importAndInspect(JSON.stringify(fixture()));
});

// Explicit local verification only. Private workspace data never becomes a fixture.
const generatedFile = process.env.PROCESSOR_WORKSPACE_FILE;
it.skipIf(!generatedFile)("imports the actual Python-generated case snapshot into the UI", async () => {
  await importAndInspect(readFileSync(generatedFile!, "utf-8"));
});
