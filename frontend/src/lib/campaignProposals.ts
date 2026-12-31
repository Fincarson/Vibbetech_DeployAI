import type { Campaign, Goal } from "../data/contracts";

const fields = ["id", "objective", "channel", "offer", "reserved", "contacts", "low", "base", "high", "verdict", "firstSend", "lastSend"];
const goals: Record<string, Goal> = { retention: "retention", upsell: "upsell", winback: "acquisition", acquire: "acquisition" };
function fail(): never { throw new Error("Choose an aggregate proposals.json exported by the offline campaign engine."); }
const date = (v: unknown): v is string => typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v) && Number.isFinite(Date.parse(v)) && new Date(v).toISOString().slice(0, 10) === v;

export function parseCampaignProposals(text: string): Campaign[] {
  if (text.length > 2_000_000) fail();
  const x = JSON.parse(text);
  if (!x || x.schemaVersion !== 1 || x.kind !== "campaign-proposals" ||
      Object.keys(x).some(k => !["schemaVersion", "kind", "generatedAt", "campaigns"].includes(k)) ||
      typeof x.generatedAt !== "string" || !Number.isFinite(Date.parse(x.generatedAt)) ||
      !Array.isArray(x.campaigns) || !x.campaigns.length || x.campaigns.length > 1000) fail();
  const ids = new Set<string>();
  return x.campaigns.map((c: Record<string, unknown>): Campaign => {
    if (!c || Object.keys(c).length !== fields.length || fields.some(k => !(k in c)) || Object.keys(c).some(k => !fields.includes(k))) fail();
    const { id, objective, channel, offer, reserved, contacts, low, base, high, verdict, firstSend, lastSend } = c;
    if (typeof id !== "string" || !/^[A-Za-z0-9_]{1,100}$/.test(id) || ids.has(id) ||
        typeof objective !== "string" || !Object.hasOwn(goals, objective) ||
        typeof channel !== "string" || !channel.trim() || channel.length > 60 ||
        typeof offer !== "string" || !offer.trim() || offer.length > 100 ||
        ![reserved, contacts, low, base, high].every(n => typeof n === "number" && Number.isFinite(n) && Math.abs(n) <= Number.MAX_SAFE_INTEGER) ||
        (reserved as number) < 0 || (contacts as number) < 0 || (low as number) > (base as number) || (base as number) > (high as number) ||
        !["pass", "blocked"].includes(verdict as string) || !date(firstSend) || !date(lastSend) || firstSend > lastSend) fail();
    ids.add(id);
    return {
      id: `proposal:${id}`, origin: "analysis", name: `${offer} · ${id}`, goal: goals[objective], channel,
      audience: contacts as number, audienceUnit: "contacts", month: firstSend.slice(0, 7), spend: 0,
      incrementalMargin: null, creditedMargin: 0, lift: null, evidence: "planned", status: "Draft",
      note: "Offline proposal. Reserved budget and forecast values are not actual spend or measured results. Consent and human review are required before sending.",
      proposal: { reserved: reserved as number, low: low as number, base: base as number, high: high as number,
        verdict: verdict as "pass" | "blocked", firstSend, lastSend },
    };
  });
}
