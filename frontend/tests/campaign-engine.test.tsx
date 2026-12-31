// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import CampaignEngine from "../src/components/CampaignEngine";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("runs a brief through the local engine and keeps its result as a plan", async () => {
  vi.stubGlobal("location", { hostname: "127.0.0.1" });
  const proposal = { schemaVersion: 1, kind: "campaign-proposals", generatedAt: "2026-07-01T00:00:00Z", campaigns: [{ id: "UI_01", objective: "retention", channel: "SMS", offer: "Data boost", reserved: 100, contacts: 10, low: -10, base: 20, high: 50, verdict: "pass", firstSend: "2026-07-08", lastSend: "2026-08-29" }] };
  const preview = {
    idea: "More data for customers", audience: "Active postpaid customers considering leaving",
    offer: "Data boost", offerTerms: "An extra 10 GB a month for six months", channel: "SMS",
    copySource: "ai", demo: false, agentRules: "",
    variants: [
      { number: 1, recommended: true, careOnly: false, fields: [], body: "Need more data?\n\nTerms and conditions: formosa-telecom.example/terms" },
      { number: 2, recommended: false, careOnly: true, fields: [], body: "Can we help with your plan?" },
    ],
  };
  const fetcher = vi.fn().mockResolvedValueOnce({ ok: true, json: async () => ({ ready: true, token: "session", savedAI: true, message: "Ready" }) }).mockResolvedValueOnce({ ok: true, json: async () => ({ verdict: "pass", proposals: proposal, preview, files: [] }) });
  vi.stubGlobal("fetch", fetcher);
  const onCampaigns = vi.fn();
  const onOpenCampaigns = vi.fn();
  render(<CampaignEngine onCampaigns={onCampaigns} onOpenCampaigns={onOpenCampaigns} />);
  await screen.findByText("Ready");
  fireEvent.change(screen.getByLabelText("Campaign ID"), { target: { value: "UI_01" } });
  fireEvent.change(screen.getByLabelText(/One campaign idea/), { target: { value: "More data for customers" } });
  fireEvent.submit(screen.getByRole("button", { name: "Create campaign pack" }).closest("form")!);
  await waitFor(() => expect(onCampaigns).toHaveBeenCalledOnce());
  const plan = onCampaigns.mock.calls[0][0][0];
  expect([plan.evidence, plan.spend, plan.incrementalMargin]).toEqual(["planned", 0, null]);
  expect(plan.copyPreview).toEqual(preview);
  expect(document.activeElement).toBe(screen.getByRole("region", { name: "Campaign preview" }));
  expect(screen.getByText(/AI-drafted wording/)).toBeTruthy();
  expect(screen.getByText(/Terms and conditions/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Message variant"), { target: { value: "2" } });
  expect(screen.getByText("Can we help with your plan?")).toBeTruthy();
  expect(screen.queryByText(/Terms and conditions/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Open Campaigns" }));
  expect(onOpenCampaigns).toHaveBeenCalledOnce();
  expect(fetcher.mock.calls[1][1].headers["X-Campaign-Token"]).toBe("session");
});

it("keeps engine actions unavailable when the website has no backend", async () => {
  vi.stubGlobal("location", { hostname: "example.com" });
  const fetcher = vi.fn().mockResolvedValue({ ok: false }); vi.stubGlobal("fetch", fetcher);
  render(<CampaignEngine onCampaigns={vi.fn()} onOpenCampaigns={vi.fn()} />);
  expect(await screen.findByText(/Open the combined offline app/)).toBeTruthy();
  expect(screen.getByRole("group").hasAttribute("disabled")).toBe(true);
  expect(fetcher).toHaveBeenCalledOnce();
  expect(fetcher.mock.calls[0][0]).toBe("/api/engine/status");
});
