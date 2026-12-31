import { describe, expect, it } from "vitest";
import {
  identify,
  mergeNotes,
  parseCsv,
  parseNotesCsv,
  parseSavedOutputs,
  savedOutputsFile,
  sha256,
  validInterpretation,
} from "../src/lib/notes";
import { demoNotes, demoSavedOutputs } from "../src/data/demoNotes";

describe("support-note identifier", () => {
  it("parses quoted CSV fields, doubled quotes and a BOM", () => {
    expect(parseCsv('﻿a,b\r\n"x, y","say ""hi"""\n')).toEqual([
      ["a", "b"],
      ["x, y", 'say "hi"'],
    ]);
  });

  it("rejects exports without the pipeline's support columns", () => {
    expect(() => parseNotesCsv("ticket_id,note\n1,hello")).toThrow(
      /Missing columns/,
    );
  });

  it("matches saved outputs by ticket and note hash and keeps the rest unknown", async () => {
    const run = await identify(demoNotes, await demoSavedOutputs());
    expect(run.total).toBe(12);
    expect(run.interpreted).toBe(8);
    expect(run.unknown).toBe(4);
    expect(run.explicit).toBe(2);
    expect(run.possible).toBe(2);
  });

  it("drops a saved label when the note text changed", async () => {
    const saved = await demoSavedOutputs();
    const edited = demoNotes.map((n) =>
      n.ticket_id === "DEMO-T02"
        ? { ...n, free_text_note: n.free_text_note + " Called back later." }
        : n,
    );
    const run = await identify(edited, saved);
    expect(
      run.results.find((r) => r.note.ticket_id === "DEMO-T02")?.status,
    ).toBe("unknown");
  });

  it("requires verbatim evidence", () => {
    const record = {
      reason: "billing_problem",
      cancel_intent: "not_stated",
      evidence: "double charge",
    };
    expect(validInterpretation(record, "I was charged twice")).toBe(false);
    expect(
      validInterpretation(
        { ...record, evidence: "charged twice" },
        "I was charged twice",
      ),
    ).toBe(true);
  });

  it("lets new exports replace matching IDs and quarantines duplicate IDs", () => {
    const incoming = [
      { ...demoNotes[0], free_text_note: "Updated note" },
      { ...demoNotes[1] },
      { ...demoNotes[1], free_text_note: "conflict" },
    ];
    const { notes, quarantined } = mergeNotes(demoNotes, incoming);
    expect(quarantined).toBe(2);
    expect(notes).toHaveLength(11);
    expect(notes.find((n) => n.ticket_id === "DEMO-T01")?.free_text_note).toBe(
      "Updated note",
    );
  });

  it("exports saved outputs the Python pipeline can replay", async () => {
    const saved = await demoSavedOutputs();
    const file = parseSavedOutputs(await savedOutputsFile(saved));
    expect(file.records).toHaveLength(8);
    expect(file.human_validated).toBe(false);
    expect(file.records[0].input_sha256).toBe(
      await sha256(demoNotes[0].free_text_note.trim()),
    );
  });
});
