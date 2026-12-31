import { sha256, type SavedRecord, type SupportNote } from "../lib/notes";

/**
 * Synthetic support notes written for the demo. They are not case notes and
 * describe no real customer. Eight have example AI interpretations; the rest
 * stay unknown so the review queue is visible.
 */
export const demoNotes: SupportNote[] = [
  {
    ticket_id: "DEMO-T01",
    sub_id: "DEMO-S101",
    date: "2026-06-03",
    category: "billing",
    free_text_note:
      "Customer says she was charged twice for May and wants a refund before paying again.",
  },
  {
    ticket_id: "DEMO-T02",
    sub_id: "DEMO-S102",
    date: "2026-06-04",
    category: "plan",
    free_text_note:
      "Asked how to move his number to another carrier because their plan is NT$200 cheaper.",
  },
  {
    ticket_id: "DEMO-T03",
    sub_id: "DEMO-S103",
    date: "2026-06-05",
    category: "network",
    free_text_note:
      "No signal inside the apartment for two weeks. Says if it is not fixed she will cancel.",
  },
  {
    ticket_id: "DEMO-T04",
    sub_id: "DEMO-S104",
    date: "2026-06-07",
    category: "plan",
    free_text_note:
      "Wants to upgrade to unlimited data before his trip next month.",
  },
  {
    ticket_id: "DEMO-T05",
    sub_id: "DEMO-S105",
    date: "2026-06-08",
    category: "roaming",
    free_text_note: "Asked what roaming costs in Japan for five days.",
  },
  {
    ticket_id: "DEMO-T06",
    sub_id: "DEMO-S106",
    date: "2026-06-10",
    category: "general",
    free_text_note:
      "Waited 40 minutes on hold and was transferred three times, very frustrated.",
  },
  {
    ticket_id: "DEMO-T07",
    sub_id: "DEMO-S107",
    date: "2026-06-11",
    category: "plan",
    free_text_note:
      "Contract ends next month, still deciding whether to renew or switch.",
  },
  {
    ticket_id: "DEMO-T08",
    sub_id: "DEMO-S108",
    date: "2026-06-12",
    category: "billing",
    free_text_note:
      "Bill is higher than usual, asked for an explanation of the extra data charge.",
  },
  {
    ticket_id: "DEMO-T09",
    sub_id: "DEMO-S109",
    date: "2026-06-14",
    category: "network",
    free_text_note: "Slow data in the evening near the night market.",
  },
  {
    ticket_id: "DEMO-T10",
    sub_id: "DEMO-S110",
    date: "2026-06-15",
    category: "plan",
    free_text_note:
      "Friend's provider offered a family bundle, wants us to match it or she leaves.",
  },
  {
    ticket_id: "DEMO-T11",
    sub_id: "DEMO-S111",
    date: "2026-06-17",
    category: "general",
    free_text_note: "Updated the billing address.",
  },
  {
    ticket_id: "DEMO-T12",
    sub_id: "DEMO-S112",
    date: "2026-06-18",
    category: "billing",
    free_text_note: "",
  },
];

type Label = Pick<
  SavedRecord,
  "ticket_id" | "reason" | "cancel_intent" | "evidence"
>;

const labels: Label[] = [
  {
    ticket_id: "DEMO-T01",
    reason: "billing_problem",
    cancel_intent: "not_stated",
    evidence: "charged twice for May",
  },
  {
    ticket_id: "DEMO-T02",
    reason: "price_competition",
    cancel_intent: "explicit",
    evidence: "move his number to another carrier",
  },
  {
    ticket_id: "DEMO-T03",
    reason: "network_quality",
    cancel_intent: "possible",
    evidence: "if it is not fixed she will cancel",
  },
  {
    ticket_id: "DEMO-T04",
    reason: "upgrade_intent",
    cancel_intent: "not_stated",
    evidence: "Wants to upgrade to unlimited data",
  },
  {
    ticket_id: "DEMO-T05",
    reason: "roaming_interest",
    cancel_intent: "not_stated",
    evidence: "what roaming costs in Japan",
  },
  {
    ticket_id: "DEMO-T06",
    reason: "support_friction",
    cancel_intent: "not_stated",
    evidence: "transferred three times",
  },
  {
    ticket_id: "DEMO-T07",
    reason: "other",
    cancel_intent: "possible",
    evidence: "still deciding whether to renew or switch",
  },
  {
    ticket_id: "DEMO-T10",
    reason: "price_competition",
    cancel_intent: "explicit",
    evidence: "match it or she leaves",
  },
];

export async function demoSavedOutputs(): Promise<SavedRecord[]> {
  return Promise.all(
    labels.map(async (label) => {
      const note = demoNotes.find((n) => n.ticket_id === label.ticket_id)!;
      const record: SavedRecord = {
        ...label,
        input_sha256: await sha256(note.free_text_note.trim()),
        provider: "demo",
        model: "example labels (synthetic)",
        review_required: true,
      };
      return record;
    }),
  );
}
