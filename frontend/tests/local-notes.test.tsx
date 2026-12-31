// @vitest-environment jsdom
// @vitest-environment-options {"url":"http://127.0.0.1"}
import { act, renderHook, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { sha256 } from "../src/lib/notes";
import { useNotesData } from "../src/lib/useNotesData";
import { demoSnapshot } from "../src/data/demo";

it("loads local saved labels and keeps the counts after disconnecting AI and refreshing", async () => {
  const base = { sub_id: "TEST-S1", date: "2026-06-01", category: "billing" };
  const notes = [
    { ...base, ticket_id: "T1", free_text_note: "I may switch." },
    { ...base, ticket_id: "T2", free_text_note: "Changed the contact preference." },
    { ...base, ticket_id: "T3", free_text_note: "Where can I see my invoice?" },
  ];
  const records = [
    { ticket_id: "T1", input_sha256: await sha256(notes[0].free_text_note),
      reason: "price_competition", cancel_intent: "possible", evidence: "may switch" },
    { ticket_id: "T2", input_sha256: await sha256(notes[1].free_text_note),
      reason: "unknown", cancel_intent: "not_stated", evidence: "" },
  ];
  const workspace = {
    ...demoSnapshot,
    schemaVersion: 2,
    mode: "analysis",
    campaigns: [],
    analysis: {
      cutoff: "2026-07-01", outcomesThrough: "2026-06-30",
      inventory: [], monthlyChurn: [], paidChannels: [], limitations: [],
      model: { status: "not_evaluated" }, activeCustomers: 1, activePostpaid: 1,
      estimatedActiveBase: 1, notesTotal: 3, notesUnknown: 1, notesInterpreted: 2,
      notesHumanValidated: 0, matureComparisons: 0,
      holdoutRowsWithOtherCampaignContact: 0, copyAuditCount: 0,
    },
  };
  const fetcher = vi.spyOn(globalThis, "fetch").mockImplementation(async (path, options) => {
    if (path === "/api/analysis/status") return Response.json({ ready: true, localNotes: true, openrouterReady: true, token: "session" });
    if (path === "/api/analysis/reset-notes") return Response.json({ reset: true });
    if (path === "/api/analysis/notes") return Response.json({ saved: 1 });
    if (path === "/api/local/support-notes") return Response.json({ notes, records });
    if (path === "/api/analysis/refresh") return Response.json({ workspace, output: "Output/refresh/run_test" });
    if (path === "/api/analysis/label-note") {
      const { ticket_id, text, key, provider } = JSON.parse(String(options?.body));
      expect({ ticket_id, key, provider }).toEqual({ ticket_id: "T3", key: "", provider: "openrouter" });
      return Response.json({ ticket_id, input_sha256: await sha256(text), reason: "billing_problem",
        cancel_intent: "not_stated", evidence: "invoice" });
    }
    return new Response(null, { status: 404 });
  });
  const { result, unmount } = renderHook(() => useNotesData(vi.fn(), vi.fn()));
  const counts = () => {
    const run = result.current.run;
    return run && [run.total, run.interpreted, run.possible, run.unknown];
  };
  try {
    await waitFor(() => expect(counts()).toEqual([3, 2, 1, 1]));
    act(() => result.current.setLive({ provider: "anthropic", model: "test", key: "test" }));
    act(() => result.current.setLive(null));
    await act(async () => { await result.current.addTypedNote("A draft note"); });
    expect(counts()).toEqual([4, 2, 1, 2]);
    await act(async () => { await result.current.runRefresh(); });
    expect(counts()).toEqual([3, 2, 1, 1]);
    expect(fetcher.mock.calls.filter(([path]) => path === "/api/local/support-notes")).toHaveLength(2);
    const progress = vi.fn();
    await act(async () => { await result.current.labelUnknown(progress, () => false); });
    expect(counts()).toEqual([3, 3, 1, 0]);
    expect(progress.mock.calls).toEqual([[0, 1], [1, 1]]);
    expect(fetcher.mock.calls.filter(([path]) => path === "/api/analysis/label-note")).toHaveLength(1);
  } finally {
    unmount();
    fetcher.mockRestore();
  }
});
