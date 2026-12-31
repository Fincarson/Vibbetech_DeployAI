# Formosa intelligence frontend

A React + TypeScript visual foundation for the DeployAI analysis workflow. It is an optional viewing layer for the team, not the required Python analysis pipeline.

## Run locally

Use Node.js 22.22 or newer (the committed lockfile was verified with Node 22.22.2 and npm 11.16.0).

```bash
cd frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:5173`. The same app adapts to desktop, tablet, and mobile widths. The server binds to loopback by default; this does not automatically make it reachable from a physical phone.

```bash
npm test
npm run build
npm run preview
```

## Deploy on Vercel

Both project roots are supported by committed configuration:

| Vercel Root Directory | Configuration | Published output |
| --- | --- | --- |
| Repository root (empty or `.`) | `/vercel.json` | `frontend/dist` |
| `frontend` | `/frontend/vercel.json` | `dist` |

Keep the production branch set to `main`. The configuration explicitly installs dependencies, builds the app, and publishes only the compiled output; it overrides dashboard build/output settings. No environment variables are required for this demo. Use Node.js 22.22 or newer.

After changing the root or merging deployment configuration, create a new deployment from the latest `main` commit. Redeploying an older commit will not include the fix. Open the production domain listed in Vercel's project dashboard; an old or removed deployment URL can still return `404 NOT_FOUND`. A **Ready** status alone does not verify that the correct app files were published.

## Research and local analysis

**Connectors → Open analysis files** can open `workspace.json` from the Python pipeline in browser memory. Overview and Campaigns then show the computed historical analysis. Reloading restores the demo. See `../docs/PIPELINE.md` and `../docs/RESEARCH_ATLAS.md`.

## What is implemented

A YouTube Studio-style workspace (dark by default, Roboto) for Vivian, the CMO.

- **Dashboard:** a churn headline and four key numbers. Each number shows its change against the previous month, and clicking one switches the chart. Below are recommended actions built from the loaded data, the top campaigns by spend, and a Support notes panel. Three question chips give answers built from the data, not a chatbot.
- **Submit data → Create campaign** runs the merged Python engine through the combined local app. Passing plans are added to Campaigns, with private Excel/Markdown packs available to download. See `../docs/COMBINED_APP.md`. The protected hosted mode uses the same form. The existing static deployment has no engine endpoint until hosting is configured.
- **Submit data** (top bar) accepts:
  - a support-notes CSV (`support_tickets.csv` columns)
  - saved AI labels (`notes.json`)
  - a campaign results CSV (`campaigns.csv` columns; always counted as credited only)
  - aggregate offline campaign proposals (`proposals.json`; always planning evidence)
  - the pipeline's `workspace.json`
  - a typed note

  Files stay in the browser.
- **Run refresh** repeats the daily process. It pulls connected links, matches notes to saved AI labels by ticket ID and note SHA-256, puts unlabelled notes in the review queue, and updates the numbers. It also shows the `run.py --new-notes --ai-notes` command and downloads the notes and labels for the full Python rebuild.
- **Support notes** is the AI notes identifier. Each note shows a reason, whether the customer may leave, and the quoted evidence. Notes without a saved label stay unknown, following the FAQ's offline-rerun rule. Live AI (Claude or DeepSeek) is optional: it uses the pipeline's prompt and checks, and the API key stays in tab memory. New labels export as `notes.json` for `run.py --ai-notes`.
- **Connectors** lets you connect a link, such as a Google Sheet published as CSV, that is pulled on every refresh. Channel cards (Google Ads, Meta, LINE, SMS, email, care desk, billing/CRM) say plainly that a direct login needs a server connector, which does not exist yet.
- **Other views:** Campaigns (board and table, filters, CSV export, detail drawer), Customers, Pilot plan, Connectors, and Analysis files.
- **Tools:** keyboard command palette (`Cmd/Ctrl K`), campaign search (`/`) and light/dark themes. On mobile, a bottom tab bar replaces the sidebar.

## Deliberately outside this phase

No raw customer records, server-side channel connectors, offline rules classifier for notes, live campaign execution or account system. The separate Python pipeline evaluates a risk baseline, not a retention-effect model. Roboto is bundled locally with its font license. No telemetry is included. The only outside requests are ones you start: connected links and the optional live AI.

The source screenshot is not included in this repository. Do not add it to issues, commits, documentation, or test artifacts.

## Data boundary

Read `DATA_CONTRACT.md` before integration. Types live in `src/data/contracts.ts`; demonstration fixtures are in `src/data/demo.ts`, and the local aggregate-file validator is `src/data/local.ts`. Views do not load raw CSVs or train models.

Synthetic fixtures always remain visibly labeled. Planned outcomes and attributed revenue do not enter incremental-margin totals. Unknown values use `null`, not zero.

## Layout

```text
src/
  components/       Chart, campaign table, accessible dialog
  data/             Contracts and synthetic adapter
  lib/              Filtering, units, evidence-aware summaries, export
  views/            Customer signals, pilot planner, data/model handoff
  App.tsx           Views and local interaction state
  styles.css        Shared tokens and responsive layouts
tests/              Data-boundary behavior
```

The app uses hash navigation so direct views work on a static host without server rewrites. Exports retain the provenance of demo data, imported analysis and offline proposals.

## Verification

`npm test` checks that planned/attributed values cannot silently enter incremental totals, unknown values remain unknown, filters combine correctly, exports retain provenance, and temporal slicing does not mutate data. `npm run build` runs strict TypeScript and the production bundler.

Before handing off UI changes, verify desktop and mobile widths, keyboard navigation, dialog close/focus behavior, horizontal table scrolling, filtering, demo export, and the empty state. If the local browser is unavailable, state that limit explicitly.

## Combined offline app

The downloadable app uses `python open_dashboard.py` and prebuilt assets; no Node installation is needed by the recipient. Outside connections are disabled in this viewer. Create plans through **Submit data → Create campaign**, or import existing exports through **Campaign proposals**. Reservations and forecasts stay separate from actual spend and measured profit. See `../docs/COMBINED_APP.md`.
