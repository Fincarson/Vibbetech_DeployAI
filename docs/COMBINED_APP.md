# Combined website and campaign engine

This optional app runs the website interface and Python engine on your computer. For the judged rerun, open `campaign_engine/handin/2_code/README.md` in the repository or download. Open **Submit data → Create campaign** to run the real engine. Passing proposals appear in Campaigns automatically. Download the Excel and Markdown pack to review its messages, assumptions and checks. Nothing sends a campaign.

## Setup

Extract the app to a new private folder. Install Python 3.12–3.15, then open a terminal in the extracted `Vibbetech-App` folder.

Mac:

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r campaign_engine/handin/2_code/requirements.txt ipython==9.18.1 jinja2==3.1.6
.venv/bin/python open_dashboard.py --data "/path/to/Data" --ai "/path/to/3_ai_outputs"
```

Windows:

```bat
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r campaign_engine\handin\2_code\requirements.txt ipython==9.18.1 jinja2==3.1.6
.venv\Scripts\python open_dashboard.py --data "C:\path\to\Data" --ai "C:\path\to\3_ai_outputs"
```

Use your installed supported Python version in the first command. Installation requires internet; campaign generation runs offline. Node is not needed by recipients.

For double-click launchers, put the approved original `Data` folder at `campaign_engine/Data` and the campaign engine's saved labels and drafts at `AI_Output/campaign_engine`. The app can also replay the legacy `campaign_engine/handin/3_ai_outputs` folder. Then open `Open_Dashboard.command` or `Open_Dashboard.bat`. The launchers prefer the app's `.venv`. On Mac, use the Python command if the launcher lost its executable permission.

The source-only download contains no case rows, saved AI records or generated customer files. Obtain these through the approved private case workspace. Missing saved interpretations leave notes unknown; the app warns about this. It never calls a live AI service to fill the gap.

## Vivian’s daily workflow

Select **Upload support notes** on the dashboard and choose the daily CSV. Review matched labels and unknown notes in **Support notes**, then select **Run the refresh**. Open the refreshed audience exports from the output folder. For the judged rebuild and example packs using the same CSV, follow [Refresh audiences with new support notes](../campaign_engine/handin/2_code/README.md#new-data-and-the-ai-step).

In the local Python dashboard, **Add to notes** and **Submit data → Support notes export** save notes into `Output/refresh/support_notes.sqlite3`. A submission with the same ticket ID updates that row in SQLite. The original case exports stay read-only.

Choose **Run the refresh** to rebuild from the original case files and the submitted notes. The pipeline replays matching labels from `AI_Output/notes.json` and writes the clean customer table, review queues and campaign analysis to a new `Output/refresh/run_*` folder. Its `notebook/` subfolder contains refreshed `retention_review.csv`, `upsell_candidates.csv`, and `prepaid_upsell_review.csv`. A successful rebuild clears submitted notes in SQLite for the active case. Opening or reloading the local dashboard also clears submitted notes for the active case. From the terminal, `python analysis_bridge.py --data "/path/to/Data"` runs the same offline rebuild.

With the original case files available, **Support notes** opens the original notes and replays matching labels from `AI_Output/notes.json`. It also replays engine labels from the configured AI folder when the campaign engine is ready. Opening the dashboard and a successful refresh both restore this baseline. The demo uses synthetic examples.

To label notes in bulk, open **Connectors → AI connection**, select **OpenRouter** or **DeepSeek**, and enter the key for that service. Then return to **Support notes**. The local launcher also accepts `OPENROUTER_API_KEY` or `DEEPSEEK_API_KEY`. **Identify all unknown** sends each nonempty unknown note to the selected service and shows progress. **Stop batch** stops after the current request. Valid results are saved in `AI_Output/notes.json` for offline replay and in the `support_note_labels` table of `Output/refresh/support_notes.sqlite3`. Labels are keyed by ticket ID and note hash, so synthetic examples and real notes remain distinct. Notes without enough information can stay unknown. Use approved notes for this paid API action.

## Make a campaign

The standalone brief form runs against the case inputs configured at launch. Use the hand-in refresh above to rebuild its example packs with newly submitted notes.

1. Choose **Submit data → Create campaign**.
2. Enter an ID, goal, channel, budget cap and one short idea. The date defaults to the case scenario's July 1, 2026. These are case planning dates, not a current live-campaign calendar. Paid acquisition channels also require a media budget.
3. Choose **Create campaign pack**. The first check can take a few minutes. Keep the app open.
4. Review the **Campaign preview** after the checks pass. It shows the audience rule, offer and exact message or call script, including the legal wording. Switch variants to compare the recommended copy and care-only wording where available. Reopen the preview from **Campaigns** in the same browser session. Questions, refusals and blocked packs remain available to download for review.
5. Download the Excel pack and review it before any decision. Template copy is labeled when no saved draft matches the brief. Current consent and human approval remain required.

App-generated briefs share `Output/campaign_app/campaign_packs/.portfolio.sqlite3` by default. This coordinates budget, call capacity and customer exclusions. Keep this database with the packs. Reusing a campaign ID revises its reservation. Blocked revisions preserve the last passing reservation. If execution or downloading fails, inspect the saved packs and reservations before retrying.

Packs, briefs and logs persist privately under `Output/campaign_app/`. The launcher prints the packs folder. If you already have a `.campaign_state` folder, the app continues using it to preserve reservations. To adopt the new layout, stop the app and move that entire folder to `Output/campaign_app`. The `--state` flag still selects a custom folder. The independent Python and Excel commands use a separate portfolio under `Output/campaign_engine/` by default.

## Data handling

The offline server listens only on `127.0.0.1`. Keep the case files, saved AI outputs, workbooks and state in your private workspace. This offline release does not require or configure Vercel.

The browser can connect only to its local app origin. Engine requests require the exact configured host, same-origin POST and a random session token. The browser cannot supply commands, file paths, live-AI flags or output locations. A separate Python process runs each brief with network calls blocked, a time limit and one operation at a time. The preview contains the audience rule and checked campaign copy. Customer rows and send lists stay in Python unless an operator downloads the pack. Local operators and the files they control are trusted.

Case data, saved AI records, logs, packs and reservations are excluded from Git and the download. Excel packs contain private send lists: keep them in the approved private workspace. The repaired forecasts and dates still require reconciliation with the original report and slides, as described in the engine README. A passing check is not approval or proof of business effectiveness.

## Maintainers

Build with `cd frontend`, `npm ci`, `npm run build`. From the project root, package with `python3 scripts/package_offline_campaigns.py --out /path/to/new-downloads`. The packager uses only prebuilt frontend assets and allowlisted engine source, templates, prompts, synthetic check fixtures and original input hashes. It never copies `.campaign_state`, case data or saved AI outputs.

Run `npm test` in `frontend` and `python3 -m unittest discover -s tests` at the project root. The engine source was copied from the reviewed repaired archive, revision `1d63df13560e1127d343db46107f12dc9966ebe8`, into `campaign_engine`. The upgrade rationale uses an explicitly exploratory historical comparison; measure actual take-up and net value against the pilot holdout.
