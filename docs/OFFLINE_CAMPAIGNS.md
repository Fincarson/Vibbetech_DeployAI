# Offline campaigns

For the newer single-download app that runs briefs directly from the interface, use [Combined app setup](COMBINED_APP.md). The separate export/import workflow below remains available.

The required judging path remains Python and Excel. The optional dashboard reads an aggregate proposal file locally. It cannot send campaigns or approve a pack.

## Marketer workflow

The source-only engine download excludes case data, saved AI outputs and generated customer files. For the case replay, copy the original `3_ai_outputs` into `handin` from your approved private case workspace. Keep any reviewed reference outputs in a sibling `4_outputs` folder; without them, the run reports nothing to compare against.

1. In the repaired engine's `handin/2_code`, install `requirements.txt` following its README. Internet is needed only for installation.
2. Put the supplied `Data` folder beside `handin`, outside `2_code`. The brief launchers find it automatically. Run `python run.py --data /path/to/Data --out /path/to/new-run` to rebuild the analysis. Updated analytical assumptions can produce `DIFFERENT` against the original published outputs; inspect that report rather than overwriting the old submission.
3. Fill an Excel brief, then run `python run.py brief brief.xlsx`. Keep all briefs for the same pilot in the same `campaign_packs` folder. Its hidden SQLite database holds shared budget and customer reservations. A passing revision of the same brief ID replaces that proposal's reservation; a blocked revision preserves the last passing reservation. Pack writing failures can leave a conservative reservation in place. Keep the database with the packs; do not delete it to free budget.
4. Export with `python export_proposals.py --packs campaign_packs --out proposals.json`, or use `--run /path/to/new-run` for the full pipeline's example proposals. Choose a new output filename each time.
5. Double-click Open_Dashboard, or run `python open_dashboard.py` from the optional dashboard folder. In the app choose **Submit data → Campaign proposals** and open `proposals.json`.
6. Open a campaign to inspect the budget reservation, low/base/high forecast, planned dates and reported checks. Review the Excel pack and current consent before any send. Rechecking text preserves the original non-copy QA failures; it does not revalidate eligibility against new customer records.

The dashboard starts with labeled synthetic demonstration data. Import your normal `workspace.json` first when you want the dashboard's historical numbers to show case analysis. Proposal imports add plans and do not replace historical figures. Reloading clears imported files from the dashboard's memory.

## Offline dashboard package

The download contains prebuilt web assets and a standard-library Python launcher. End users do not install Node or start a development server. Close the launcher's terminal to stop the viewer. It binds only to 127.0.0.1, serves bundled assets and the protected local engine endpoints, and disables outside connections, including live AI and URL connectors. Explicit research links can still open other websites in your browser. Those online data features remain available in the normal website.

For maintainers, build with `cd frontend`, `npm ci`, `npm run build`. Use `scripts/package_offline_campaigns.py` for the current combined package, including the protected bridge and allowlisted engine source. Never copy case data, send lists, portfolio databases, saved note outputs or API keys into the dashboard package.

## Review boundaries

The repaired engine is a separate copy of the supplied archive revision `1d63df13560e1127d343db46107f12dc9966ebe8`. The original ZIP and existing website checkout are unchanged. Source changes are delivered separately so the team can review them before merging.

Plans always import with zero actual spend, no measured incremental margin, and `planned` evidence. Budget reservations and forecasts have separate fields. Engine check status is a self-reported planning result, not a signed approval. The importer accepts only the aggregate export schema and rejects customer-level extra fields.

The historical Plan upgrade subset no longer selects rows based on conversion. Latest plan values still do not establish historical eligibility, so its numbers remain exploratory. Reconcile revised sizing, campaign calendars and reported results with the report before submission. This integration does not turn historical associations into validated treatment effects.

## Validation

On macOS with Python 3.13.2, the engine suite passed 300 tests with one skipped. All 10 focused safety tests passed after the external Data discovery change, and all eight README checks passed. A fresh offline rebuild matched the repaired reference snapshot: 119 headline values and 137 data files. The frontend passed 40 tests with one skipped and built successfully; the website and launcher passed 16 Python tests. The remaining skips and scientific-library warnings are recorded in the local test logs.

The security review covered the local viewer, strict aggregate import, shared reservations, workbook output and verification changes. No reportable vulnerabilities were found in those reviewed boundaries. The portfolio database is local operator state, not a signed approval or a multi-user security system. Only the synthetic planted campaign-check fixtures and original input hashes accompany the engine source; private test fixtures and generated outputs stay in the private workspace.
