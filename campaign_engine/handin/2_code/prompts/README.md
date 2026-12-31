# Prompts

The exact instructions given to an AI model, versioned. A new version is a new file; an old file is never edited, because saved outputs in `3_ai_outputs` carry the version they were made with.

| File | What it is for | Which code reads it |
|---|---|---|
| `note_labels_v1.md` | The instruction for labelling one support note (leave signal, reasons, evidence quotes, confidence). Given to the model once per note; its SHA-256 is recorded in the requests manifest. | `formosa/ai/codebook.py` (hash, codebook section for the hand-label README) |
| `note_labels_v1.schema.json` | The allowed values and output shape for every label. Every saved output line is checked against it in code. | `formosa/ai/codebook.py`, `formosa/ai/outputs.py` (`python -m formosa.ai validate FILE`) |

| `campaign_copy_v1.md` | The instruction for drafting the free wording slots of one campaign from a marketer brief (mission, scope, the brand voice rules, banned claims and the paraphrase rule, three good examples and one bad one, the visible checklist). The model writes wording only: the engine adds the offer line, every number, the footer, the audience, the channel, the dates and the budget. Its SHA-256 is recorded in `3_ai_outputs/campaign_drafts/requests/manifest.json`. | `formosa/engine/drafts.py` (hash), `formosa/ai/live.py` (the live call) |
| `campaign_copy_v1.schema.json` | The draft shape: two or three variants with exactly the channel's slots and their character limits, `reason_for_segment`, `benefit_matched_to_reason` and the checklist. It has no field for an offer, a price, a number, the footer, an audience, a date or a budget. Every saved draft is checked against it in code. | `formosa/engine/templates.py` (slot limits), `formosa/engine/drafts.py` (`python -m formosa.ai drafts validate FILE`) |
