// @vitest-environment jsdom
import { StrictMode } from "react";
import { afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../src/App";
import { demoSnapshot } from "../src/data/demo";
import { demoNotes, demoSavedOutputs } from "../src/data/demoNotes";
import { sha256 } from "../src/lib/notes";

beforeEach(() => {
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
});
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close = function () {
    this.removeAttribute("open");
    this.dispatchEvent(new Event("close"));
  };
});
afterEach(() => {
  cleanup();
  window.location.hash = "";
  localStorage.clear();
  vi.restoreAllMocks();
});
async function open() {
  const user = userEvent.setup();
  render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
  await screen.findByRole("heading", { name: "Recommended actions" });
  return user;
}

it("loads an explicitly synthetic workspace and applies objective plus search filters", async () => {
  const user = await open();
  expect(screen.getAllByText("Demo data (synthetic)").length).toBeGreaterThan(
    0,
  );
  expect(screen.queryByRole("heading", { name: /Campaign ledger/ })).toBeNull();
  await user.click(screen.getAllByRole("button", { name: "Campaigns" })[0]);
  await user.click(screen.getByRole("button", { name: "Existing customers" }));
  expect(
    screen.queryByRole("button", { name: "More room to connect" }),
  ).toBeNull();
  await user.type(
    screen.getByRole("textbox", { name: "Search campaigns" }),
    "no such campaign",
  );
  expect(
    screen.getByRole("heading", { name: "No campaigns match" }),
  ).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Clear search" }));
  expect(
    screen.getByRole("button", { name: "A better fit for basic" }),
  ).toBeTruthy();
});

it("keeps attributed campaign outcomes unestablished in the inspection dialog", async () => {
  const user = await open();
  await user.click(screen.getAllByRole("button", { name: "Campaigns" })[0]);
  await user.click(
    screen.getByRole("button", {
      name: "Find your next connection",
    }),
  );
  const dialog = screen.getByRole("dialog", { name: "Campaign record" });
  expect(within(dialog).getAllByText("Not measured yet")).toHaveLength(2);
  expect(within(dialog).getByText(/not measured results/)).toBeTruthy();
  await user.click(
    within(dialog).getByRole("button", { name: "Close dialog" }),
  );
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("groups estimates by break-even and keeps channel filters when switching to the ledger", async () => {
  const user = await open();
  await user.click(screen.getAllByRole("button", { name: "Campaigns" })[0]);
  const promising = within(screen.getByRole("region", { name: "Made money" }));
  const attention = within(screen.getByRole("region", { name: "Lost money" }));
  const evidence = within(
    screen.getByRole("region", { name: "Not tested yet" }),
  );
  expect(
    promising.getByRole("button", { name: "A better fit for basic" }),
  ).toBeTruthy();
  expect(
    attention.getByRole("button", { name: "Ready for the next journey" }),
  ).toBeTruthy();
  expect(
    evidence.getByRole("button", { name: "Find your next connection" }),
  ).toBeTruthy();
  expect(
    evidence.getByRole("button", { name: "More room to connect" }),
  ).toBeTruthy();
  await user.selectOptions(
    screen.getByRole("combobox", { name: "Filter campaign channel" }),
    "SMS",
  );
  await user.click(screen.getByRole("button", { name: "Table" }));
  const ledger = within(screen.getByRole("table"));
  expect(
    ledger.getByRole("button", { name: "A better fit for basic" }),
  ).toBeTruthy();
  expect(
    ledger.queryByRole("button", { name: "Find your next connection" }),
  ).toBeNull();
});

it("opens the keyboard palette and changes views", async () => {
  const user = await open();
  fireEvent.keyDown(window, { key: "k", ctrlKey: true });
  const dialog = screen.getByRole("dialog", { name: "Jump to a view" });
  await user.type(within(dialog).getByRole("textbox"), "pilot");
  await user.click(within(dialog).getByRole("button", { name: "Pilot plan" }));
  expect(screen.getByRole("heading", { name: "Pilot plan" })).toBeTruthy();
  expect(window.location.hash).toBe("#experiments");
  expect(window.scrollTo).toHaveBeenCalledWith(0, 0);
});

it("recomputes the pilot outputs and persists only the demo selection", async () => {
  const user = await open();
  await user.click(screen.getByRole("button", { name: /Plan the pilot/ }));
  const design = await screen.findByRole("combobox", {
    name: "Experiment size",
  });
  expect((design as HTMLSelectElement).value).toBe("balanced");
  await user.selectOptions(design, "large");
  expect(screen.getByText("Above the NT$2.5M budget cap")).toBeTruthy();
  await user.selectOptions(design, "original");
  await user.click(screen.getByRole("button", { name: "Save demo scenario" }));
  expect(JSON.parse(localStorage.getItem("formosa-pilot-scenario")!)).toEqual({
    source: "demo",
    design: "original",
    baselineBp: 550,
    uptakePct: 10,
    liftBp: 100,
  });
  await user.click(screen.getAllByRole("button", { name: "Dashboard" })[0]);
  await user.click(screen.getByRole("button", { name: /Plan the pilot/ }));
  expect(
    (
      (await screen.findByRole("combobox", {
        name: "Experiment size",
      })) as HTMLSelectElement
    ).value,
  ).toBe("original");
});

it("handles unavailable browser storage without claiming a successful save", async () => {
  const user = await open();
  await user.click(screen.getByRole("button", { name: /Plan the pilot/ }));
  const save = await screen.findByRole("button", {
    name: "Save demo scenario",
  });
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  await user.click(save);
  expect(screen.getByRole("status").textContent).toContain(
    "has not been saved",
  );
  expect(
    screen.queryByRole("button", { name: "Scenario saved in this browser" }),
  ).toBeNull();
});

it("previews and restores the no-data state", async () => {
  const user = await open();
  expect(screen.queryByRole("button", { name: "Research" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Data & models" })).toBeNull();
  await user.click(screen.getAllByRole("button", { name: "Connectors" })[0]);
  await user.click(screen.getByRole("button", { name: "Open analysis files" }));
  await user.click(
    await screen.findByRole("button", { name: "Preview empty overview" }),
  );
  expect(
    screen.getByRole("heading", {
      name: "Your next decision starts with evidence.",
    }),
  ).toBeTruthy();
  expect(screen.queryByRole("heading", { name: /Campaign ledger/ })).toBeNull();
  await user.click(
    screen.getByRole("button", { name: "Restore demo workspace" }),
  );
  expect(
    screen.getByRole("heading", { name: "Recommended actions" }),
  ).toBeTruthy();
});

it("switches chart metrics and inspects a point with the keyboard", async () => {
  const user = await open();
  expect(
    screen.getByText("Start a care\u2011first retention pilot this quarter.", {
      selector: ".pilot-title",
    }),
  ).toBeTruthy();
  expect(
    screen.getByText(/left out of.*at-risk postpaid sample customers/, {
      selector: ".trend-inspector p",
    }),
  ).toBeTruthy();
  await user.click(screen.getByRole("button", { name: /Campaign spend/ }));
  expect(screen.queryByRole("dialog", { name: "Campaign spend" })).toBeNull();
  expect(
    screen.getByText("Monthly campaign spend", { selector: ".chart-title" }),
  ).toBeTruthy();
  await user.selectOptions(
    screen.getByRole("combobox", { name: "Chart date range" }),
    "3",
  );
  expect(screen.getByText("3 data points")).toBeTruthy();
  const chart = screen.getByRole("img", { name: /Use left and right arrow/ });
  fireEvent.keyDown(chart, { key: "ArrowLeft" });
  expect(screen.getByText("May 2026", { selector: "time" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Hide values" })).toBeNull();
});

it("switches themes and restores a saved preference when reopened", async () => {
  const user = await open();
  await user.click(
    screen.getByRole("button", { name: "Switch to light mode" }),
  );
  expect(document.documentElement.dataset.theme).toBe("light");
  expect(localStorage.getItem("formosa-theme")).toBe("light");
  cleanup();
  await open();
  expect(
    screen.getByRole("button", { name: "Switch to dark mode" }),
  ).toBeTruthy();
  expect(document.documentElement.dataset.theme).toBe("light");
});

it("keeps theme switching available when browser storage is blocked", async () => {
  const user = await open();
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  await user.click(
    screen.getByRole("button", { name: "Switch to light mode" }),
  );
  expect(document.documentElement.dataset.theme).toBe("light");
  await user.click(screen.getByRole("button", { name: "Switch to dark mode" }));
  expect(document.documentElement.dataset.theme).toBe("dark");
});

const isCampaignViewer = import.meta.env.VITE_CAMPAIGN_VIEWER === "1";

it.runIf(isCampaignViewer)("opens a campaign proposal locally and leaves private input options out", async () => {
  const user = await open();
  await user.click(screen.getAllByRole("button", { name: "Submit data" })[0]);
  const dialog = within(screen.getByRole("dialog", { name: "Submit data" }));
  expect(dialog.queryByRole("tab", { name: /Support notes export|Saved AI labels/ })).toBeNull();
  await user.click(dialog.getByRole("tab", { name: "Campaign proposals" }));
  const data = { schemaVersion: 1, kind: "campaign-proposals", generatedAt: "2026-07-01T00:00:00Z", campaigns: [
    { id: "PREVIEW_TEST", objective: "retention", channel: "SMS", offer: "Sample offer", reserved: 100, contacts: 10,
      low: -20, base: 10, high: 40, verdict: "pass", firstSend: "2026-07-08", lastSend: "2026-07-08" },
  ] };
  const request = vi.spyOn(globalThis, "fetch");
  await user.upload(dialog.getByLabelText("Choose Campaign proposals"), new File([JSON.stringify(data)], "proposals.json", { type: "application/json" }));
  expect(await screen.findByText("Sample offer · PREVIEW_TEST")).toBeTruthy();
  expect(window.location.hash).toBe("#campaigns");
  expect(request).not.toHaveBeenCalled();
});

it.skipIf(isCampaignViewer)("submits a notes export, keeps saved labels for unchanged notes and queues new ones", async () => {
  const user = await open();
  await user.click(screen.getAllByRole("button", { name: "Submit data" })[0]);
  const dialog = screen.getByRole("dialog", { name: "Submit data" });
  const csv = [
    "ticket_id,sub_id,date,category,free_text_note",
    'DEMO-T13,S1,2026-06-20,plan,"Asked to port out to a cheaper carrier."',
    "DEMO-T02,DEMO-S102,2026-06-04,plan,Asked how to move his number to another carrier because their plan is NT$200 cheaper.",
  ].join("\n");
  await user.upload(
    within(dialog).getByLabelText("Choose Support notes export"),
    new File([csv], "notes.csv", { type: "text/csv" }),
  );
  expect(
    await screen.findByRole("heading", { name: "Support notes" }),
  ).toBeTruthy();
  expect(window.location.hash).toBe("#notes");
  const table = within(screen.getByRole("table"));
  expect(table.getAllByRole("row")).toHaveLength(3);
  expect(
    table.getByText("“move his number to another carrier”".slice(1, -1)),
  ).toBeTruthy();
  expect(table.getAllByText("In the review queue")).toHaveLength(1);
});

it("runs the refresh steps and reports the result", async () => {
  const user = await open();
  await user.click(screen.getAllByRole("button", { name: /Run refresh/ })[0]);
  const dialog = screen.getByRole("dialog", { name: "Run the refresh" });
  expect(
    await within(dialog).findByText("notes checked", {}, { timeout: 4000 }),
  ).toBeTruthy();
  expect(within(dialog).getByText("notes checked").parentElement?.textContent).toContain("12");
  await user.click(within(dialog).getByRole("button", { name: "Done" }));
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("saves a typed note separately and rebuilds the local analysis from raw files", async () => {
  const output = "Output/refresh/run_test";
  const connector = "https://example.test/support-notes.csv";
  localStorage.setItem("formosa-connected-sources", JSON.stringify([{ id: "test", name: "Notes", kind: "notes", url: connector }]));
  const workspace = {
    ...demoSnapshot,
    schemaVersion: 2,
    mode: "analysis",
    campaigns: [demoSnapshot.campaigns[0]],
    analysis: {
      cutoff: "2026-07-01", outcomesThrough: "2026-06-30",
      inventory: [], monthlyChurn: [], paidChannels: [], limitations: [],
      model: { status: "not_evaluated" }, activeCustomers: 100, activePostpaid: 50,
      estimatedActiveBase: 13000, notesTotal: 101, notesUnknown: 100,
      notesInterpreted: 1, notesHumanValidated: 0, matureComparisons: 0,
      holdoutRowsWithOtherCampaignContact: 0, copyAuditCount: 0,
    },
  };
  const requests = vi.spyOn(globalThis, "fetch").mockImplementation(async (url, options) => {
    if (url === "/api/analysis/status") return Response.json({ ready: true, token: "local" });
    if (url === "/api/analysis/reset-notes") return Response.json({ reset: true });
    if (url === "/api/analysis/demo-labels") return Response.json([]);
    if (url === "/api/analysis/notes") return Response.json(options?.method === "POST" ? { saved: 1 } : []);
    if (url === "/api/analysis/refresh") return Response.json({ workspace, output });
    return new Response(null, { status: 404 });
  });
  const user = await open();
  await user.click(screen.getAllByRole("button", { name: /Support notes/ })[0]);
  await user.type(await screen.findByLabelText("Support note to identify"), "A new support note");
  await user.click(screen.getByRole("button", { name: "Identify" }));
  await user.click(await screen.findByRole("button", { name: "Add to notes" }));
  await screen.findByText("A new support note");
  const save = requests.mock.calls.find(([url, options]) => url === "/api/analysis/notes" && options?.method === "POST");
  expect(JSON.parse(String(save?.[1]?.body))).toEqual([expect.objectContaining({ free_text_note: "A new support note" })]);

  await user.click(screen.getAllByRole("button", { name: /Run refresh/ })[0]);
  expect(await screen.findByText(output, {}, { timeout: 5000 })).toBeTruthy();
  expect(requests).toHaveBeenCalledWith("/api/analysis/refresh", expect.objectContaining({ method: "POST", body: "{}" }));
  expect(requests.mock.calls.some(([url]) => url === connector)).toBe(false);
  expect(screen.getAllByText("Case analysis").length).toBeGreaterThan(0);
  expect(screen.queryByText("A new support note")).toBeNull();
  const summary = within(screen.getByLabelText("Notes summary"));
  expect(summary.getByText("12")).toBeTruthy();
});

it("identifies a typed note from saved labels without calling an AI", async () => {
  const user = await open();
  await user.click(screen.getAllByRole("button", { name: /Support notes/ })[0]);
  await user.type(
    await screen.findByLabelText("Support note to identify"),
    "Wants to upgrade to unlimited data before his trip next month.",
  );
  await user.click(screen.getByRole("button", { name: "Identify" }));
  expect(await screen.findByText(/No AI call was needed/)).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Add to notes" }));
  const summary = within(screen.getByLabelText("Notes summary"));
  expect(await summary.findByText("13")).toBeTruthy();
  expect(summary.getByText("Have AI labels").parentElement?.textContent).toContain("9");
});

it("resets SQLite additions and opens with the original demo notes", async () => {
  const originalLabels = await demoSavedOutputs();
  const note = demoNotes.find((row) => row.free_text_note.trim() && !originalLabels.some((label) => label.ticket_id === row.ticket_id))!;
  const saved = { ticket_id: note.ticket_id, input_sha256: await sha256(note.free_text_note.trim()),
    reason: "other", cancel_intent: "not_stated", evidence: note.free_text_note.trim().split(" ")[0] };
  const requests = vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => {
    if (url === "/api/analysis/status") return Response.json({ ready: true, token: "local" });
    if (url === "/api/analysis/reset-notes") return Response.json({ reset: true });
    if (url === "/api/analysis/demo-labels") return Response.json([saved]);
    return new Response(null, { status: 404 });
  });
  const user = await open();
  await user.click(screen.getAllByRole("button", { name: /Support notes/ })[0]);
  const summary = within(screen.getByLabelText("Notes summary"));
  expect(await summary.findByText("12")).toBeTruthy();
  expect(await summary.findByText("9")).toBeTruthy();
  expect(summary.getByText("Example notes (synthetic)")).toBeTruthy();
  expect(requests).toHaveBeenCalledWith("/api/analysis/reset-notes", expect.objectContaining({ method: "POST", body: "{}" }));
  expect(requests.mock.calls.some(([url]) => url === "/api/analysis/notes")).toBe(false);
});

it("keeps demo notes when adding an unmatched note to the review queue", async () => {
  const user = await open();
  await user.click(screen.getAllByRole("button", { name: /Support notes/ })[0]);
  await user.type(await screen.findByLabelText("Support note to identify"), "I want to cancel");
  await user.click(screen.getByRole("button", { name: "Identify" }));
  await user.click(await screen.findByRole("button", { name: "Add to notes" }));

  const summary = within(screen.getByLabelText("Notes summary"));
  expect(await summary.findByText("13")).toBeTruthy();
  expect(summary.getByText("Synthetic examples and your notes")).toBeTruthy();
  expect(summary.getByText("Have AI labels").parentElement?.textContent).toContain("8");
  expect(summary.getByText("Need a person").parentElement?.textContent).toContain("5");
  const row = screen.getByText("I want to cancel").closest("tr")!;
  expect(within(row).getByText("In the review queue")).toBeTruthy();
});

it("shows connectors and refuses non-https links", async () => {
  const user = await open();
  await user.click(screen.getAllByRole("button", { name: /Support notes/ })[0]);
  expect(screen.queryByLabelText("API key")).toBeNull();
  await user.click(await screen.findByRole("button", { name: "Manage AI connection" }));
  expect(screen.getByLabelText("API key")).toBeTruthy();
  await user.selectOptions(screen.getByLabelText("Service"), "deepseek");
  await user.type(screen.getByLabelText("API key"), "sk-or-v1-example");
  expect(screen.getByText("Choose OpenRouter for this key.")).toBeTruthy();
  await user.selectOptions(screen.getByLabelText("Service"), "openrouter");
  await user.click(screen.getByRole("button", { name: "Enable live labeling" }));
  expect(screen.getByRole("button", { name: "Turn off" })).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Turn off" }));
  await user.type(screen.getByLabelText("Link"), "http://example.com/x.csv");
  await user.click(screen.getByRole("button", { name: "Connect" }));
  expect(screen.getByRole("alert").textContent).toContain("https://");
  expect(screen.getAllByText("Needs a server connector").length).toBe(7);
});

it("builds the briefing from the data and files handled findings with undo", async () => {
  const user = await open();
  const finding = screen.getByRole("button", {
    name: /Rework or stop “Ready for the next journey”/,
  });
  expect(finding.getAttribute("aria-expanded")).toBe("false");
  await user.click(finding);
  expect(finding.getAttribute("aria-expanded")).toBe("true");
  await user.click(screen.getByRole("button", { name: /Mark handled/ }));
  expect(
    screen.queryByRole("button", {
      name: /Rework or stop “Ready for the next journey”/,
    }),
  ).toBeNull();
  expect(screen.getByText("Handled this week")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: /Undo/ }));
  expect(
    screen.getByRole("button", {
      name: /Rework or stop “Ready for the next journey”/,
    }),
  ).toBeTruthy();
});

it("removes Focus mode and preserves change indicators", async () => {
  await open();
  expect(screen.queryByRole("button", { name: /Focus mode/ })).toBeNull();
  expect(screen.getAllByText("vs May").length).toBeGreaterThan(0);
});

it("collapses the sidebar to icons and remembers the choice", async () => {
  const user = await open();
  await user.click(screen.getByRole("button", { name: "Collapse navigation" }));
  expect(document.querySelector(".app.side-collapsed")).toBeTruthy();
  expect(localStorage.getItem("formosa-sidebar")).toBe("collapsed");
  expect(
    screen.getByRole("button", { name: "Expand navigation" }),
  ).toBeTruthy();
});

it("keeps Canvas out of navigation", async () => {
  await open();
  expect(screen.queryByRole("button", { name: "Canvas" })).toBeNull();
});

it("steps the centre panel through the forecast and budget slides", async () => {
  const user = await open();
  await user.click(
    screen.getByRole("button", { name: "Next: Pilot forecast" }),
  );
  expect(
    await screen.findByRole("heading", { name: /The pilot is forecast to/ }),
  ).toBeTruthy();
  expect(screen.getByText("Chance it pays off")).toBeTruthy();
  expect(screen.getByText(/Simulated, not measured/)).toBeTruthy();
  await user.click(
    screen.getByRole("button", { name: "Next: Budget & results" }),
  );
  expect(
    await screen.findByRole("heading", {
      name: "2 of 3 tested campaigns made money after costs",
    }),
  ).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Next: Churn" }));
  expect(
    await screen.findByRole("heading", { name: /Postpaid churn was/ }),
  ).toBeTruthy();
});
