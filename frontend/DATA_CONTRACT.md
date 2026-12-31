# Analysis handoff contract

This frontend is a viewing layer. The Python pipeline remains the source of analytical truth and must rerun independently of this app.

## Current boundary

`AnalysisRepository.load(signal?)` returns a `WorkspaceSnapshot`. The type supports demo fixtures (schema 1) and locally imported analysis (schema 2). `src/data/local.ts` validates the aggregate snapshot before import. Analysis mode has an explicit provenance banner; it does not disguise computed results as fixtures. Private artifacts are never bundled into the app.

Integration point: `src/data/demo.ts` is imported once by `App.tsx`. The local adapter reads `workspace.json` produced by `run.py`; it does not transmit or persist the file. Do not parse raw case files in chart or table components.

`run_processor.py` adds the optional `analysis.processor` verification record after
Vincent Samuel's pinned cleaner and the existing analysis both succeed. Its five
table counts reconcile to source inventory; support-ticket count reconciles to
`notesTotal`. The importer validates the source commit, integrity status and audit
counts. These are self-reported local provenance, not signed attestations or
approval of recommendations. The UI shows audit findings and keeps the existing
evidence labels. Older schema-2 workspaces without this record remain supported.
SQLite, customer exports, raw notes and AI records are never browser inputs.

## Required semantics

| Field | Meaning |
| --- | --- |
| Money | Numeric NT$ amounts, never preformatted strings or implicitly scaled millions |
| Rates | Fractions: `0.01` is one percent; show treatment effects in percentage points |
| Missing estimates | `null`, never `0`; zero is a known estimate of no effect |
| Evidence | Holdout comparison, attribution only, and planning scenario remain distinct |
| Audience | Current fixture metric is contact rows, not deduplicated customer reach |
| Time | ISO dates, explicit analysis cutoff, outcome horizon, and maturity policy |
| Source | Dataset/version, calculation artifact, and model/tag provenance when applicable |

The overview switches between churn per 100 at-risk postpaid sample customers, monthly whole-base campaign spend, cumulative holdout contribution, and review cases per 100 dated support notes when sentiment is present. The campaign ledger's explicit month and channel type come from the case snapshot. Each contribution point can show monthly net NT$ per 1,000 reported sends when the denominator is available for every qualifying campaign that month. The time control narrows the visible range without resetting cumulative totals. Objective and search filters belong to Campaigns.

An optional `analysis.sentiment` summary comes from [the local sentiment job](../docs/SENTIMENT.md). It contains model and source provenance and counts for four states. The states reconcile to the clean note count. Month groups exclude undated notes. Category groups reconcile to all notes. The browser displays counts and review coverage. Ticket IDs, raw text and per-note scores stay in local files outside the imported snapshot.

An optional `analysis.pilot` bundle comes from [the offline pilot runner](../docs/MEASUREMENT_PILOT.md). It holds case-derived aggregate costs and a seeded scenario grid. Assumed 90-day churn and lift are in basis points. Take-up is a percentage. Net and the six monthly service-margin points are in NT$. Probabilities are fractions. The browser changes the selected scenario and billing month without rerunning the model or contacting a server.

## Extend before real use

The synthetic interface is not an approved statistical specification. Add and validate:

1. Analysis cutoff and cohort eligibility; never reuse latest customer values as historical features without justification.
2. Outcome-window maturity, treatment/control counts, assignment probabilities, and repeated-customer handling.
3. Confidence intervals and their estimation method; do not invent a band around a point estimate.
4. Gross incremental service margin versus net contribution after offer, contact, media, and incremental creative costs. Define each metric once.
5. Deduplicated customer reach and the distinction between sample-level and whole-base campaign data.
6. Channel eligibility and live consent checks. Aggregate consent shares are not per-customer flags.
7. Saved AI outputs with note IDs, reasons, supporting excerpts, unknown/review status, and hand-label validation.
8. Billing-complaint suppression and an explicit human-clearance policy where resolution is unknown.
9. Pilot budget, connected-conversation capacity, account-level assignment, and one-offer-at-a-time rules.
10. Annual full-scale scenarios alongside the finance six-month credit. Distinguish observed outcomes from assumptions and projections.

## Keep the rerun offline

Saved AI outputs feed the analysis pipeline. New notes without saved interpretations remain unknown in a review queue, and all audiences refresh. Do not require an API key or local LLM for the judges' rerun or add a rules classifier solely to imitate AI note interpretation offline. A live AI adapter may be documented separately for real use.

## Evaluation, not decoration

Compare future targeting approaches with simple written rules, no treatment, and the best eligible single-offer baseline using held-out data. Historical randomized comparisons within a campaign do not randomize customers between different offers or channels. Do not claim that the model knows the best treatment for each customer before validating that claim.

## Privacy

Do not add raw case files, customer notes, private screenshots, reference images, credentials, or generated customer exports to Git. Use local ignored paths. Only validated, minimal, appropriately aggregated artifacts should enter the viewing layer. Static deployment would distribute any bundled artifact to its visitors; private data requires a separate access and deployment decision.

## Offline campaign proposals

`parseCampaignProposals` accepts the separate version-1 `campaign-proposals` export. It constructs allowlisted campaign objects with namespaced IDs, planned evidence, Draft status, zero actual spend/credit and null incremental results. The optional `proposal` fields hold reserved NT$, forecast low/base/high, reported checks and send dates. These fields are never accepted from general workspace snapshots. Exports contain no customer IDs, notes or send-list rows. Files stay in tab memory. See `../docs/OFFLINE_CAMPAIGNS.md`.

## Local execution bridge

The combined Python app accepts a small allowlisted brief from Create campaign. Execution runs in a separate process and keeps customer inputs and intermediary tables in Python. The browser receives the aggregate proposal, a plain-text preview of the passing copy variants, and session-scoped download identifiers for the private Excel and Markdown pack. The preview stays in browser memory and is separate from the version-1 aggregate export. The bridge requires the exact loopback host, same-origin POST and a random session token. The hosted demo uses invented data. See `../docs/COMBINED_APP.md`.
