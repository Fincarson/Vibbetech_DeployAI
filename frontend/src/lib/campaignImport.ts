import type { Campaign, Goal } from "../data/contracts";
import { parseCsv } from "./notes";

/** Columns of the case's campaigns.csv, the same shape a channel export should use. */
export const CAMPAIGN_COLUMNS = [
  "campaign_id",
  "month",
  "channel",
  "offer",
  "objective",
  "spend_twd",
  "sent",
  "revenue_twd",
] as const;

/** Finance books 60% margin on credited revenue (case fact sheet). */
const MARGIN = 0.6;

function goal(objective: string): Goal {
  const o = objective.toLowerCase();
  if (o.includes("retention") || o.includes("churn")) return "retention";
  if (
    o.includes("upsell") ||
    o.includes("upgrade") ||
    o.includes("existing") ||
    o.includes("roaming")
  )
    return "upsell";
  return "acquisition";
}

/**
 * Reads a campaigns export. Rows carry spend and credited revenue only, so
 * every imported campaign is "credited only": it never counts as a tested
 * result until the pipeline compares it with a held-back group.
 */
export function parseCampaignsCsv(text: string): Campaign[] {
  const [header, ...body] = parseCsv(text);
  if (!header) throw new Error("The file is empty.");
  const columns = header.map((c) => c.trim());
  if (new Set(columns).size !== columns.length) throw new Error("Duplicate campaign columns.");
  const ids = new Set<string>();
  const missing = CAMPAIGN_COLUMNS.filter((c) => !columns.includes(c));
  if (missing.length)
    throw new Error(
      `This is not a campaign export. Missing columns: ${missing.join(", ")}.`,
    );
  const read = (cells: string[], name: string) =>
    (cells[columns.indexOf(name)] ?? "").trim();
  const amount = (value: string) => {
    const n = Number(value.replace(/[,\s]/g, ""));
    if (!value.trim() || !Number.isFinite(n) || n < 0 || n > Number.MAX_SAFE_INTEGER) throw new Error("Campaign amounts must be valid nonnegative numbers.");
    return n;
  };
  return body
    .filter((cells) => read(cells, "campaign_id"))
    .map((cells) => {
      if (cells.length !== columns.length) throw new Error("A campaign row has the wrong number of columns.");
      const id = read(cells, "campaign_id");
      if (ids.has(id)) throw new Error("Duplicate campaign ID: " + id);
      ids.add(id);
      const month = read(cells, "month");
      if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(month)) throw new Error("Campaign month must be YYYY-MM.");
      const offer = read(cells, "offer");
      const channel = read(cells, "channel") || "Unknown channel";
      return {
        origin: "analysis",
        id: read(cells, "campaign_id"),
        name: offer ? `${offer} · ${channel}` : channel,
        goal: goal(read(cells, "objective")),
        channel,
        audience: amount(read(cells, "sent")),
        audienceUnit: "sends",
        month: /^\d{4}-\d{2}$/.test(month) ? month : undefined,
        spend: amount(read(cells, "spend_twd")),
        incrementalMargin: null,
        creditedMargin: Math.round(MARGIN * amount(read(cells, "revenue_twd"))),
        lift: null,
        evidence: "attributed",
        status: "Review",
        note: "Imported from a campaign export. Revenue is credited by the sales system; compare against a held-back group before calling it profit.",
      } satisfies Campaign;
    });
}

export function mergeCampaigns(existing: Campaign[], incoming: Campaign[]) {
  const ids = new Set(incoming.map((c) => c.id));
  return [...existing.filter((c) => !ids.has(c.id)), ...incoming];
}
