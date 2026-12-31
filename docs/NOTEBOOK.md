# Formosa Telecom analysis v7

The notebook rebuilds the cleaned customer table, compares campaign treatment with holdout, and exports audience and creative-review tables. It reads the organizer's five original CSVs and the optional `sample_messages/` directory. Read the case brief, data sheet and Round 2 FAQ before interpreting the results.

## Connect your inputs

From Deploy-AI, choose the input path that matches your machine:

- With a separate case download, pass `--data "/path/to/Case pack/Data"`.
- If your local checkout of the team's private Foundation repository has the original files under `Case_Pack/Data`, pass `--foundation "/path/to/Vibbetech_Foundation"`. The research-only checkout may omit the case pack.
- For repeated runs or Jupyter, set `FORMOSA_DATA_DIR` to the case data directory or `VIBBETECH_FOUNDATION_DIR` to the Foundation root. With neither set, both entry points look for local links at `work/case-data` and `work/foundation/Case_Pack/Data`.

Use the [research atlas guide](RESEARCH_ATLAS.md) to connect the Foundation graph. The graph is a reference index. Analysis reads the original case exports directly. Keep the exports and generated row-level files in private local storage.

## Run the notebook

Use Python 3.12. From the repository root on macOS or Linux:

```sh
python3.12 -m venv work/notebook-venv
source work/notebook-venv/bin/activate
python -m pip install -r requirements-notebook.txt
python run_notebook.py --data "/path/to/Case pack/Data"
```

On Windows, create the environment with `py -3.12 -m venv work/notebook-venv` and activate it from PowerShell with `work/notebook-venv/Scripts/Activate.ps1`. The commands after activation are the same.

The default output is `Output/formosa-notebook/`. For interactive use, install JupyterLab in the same environment with `python -m pip install jupyterlab`, set your case path as an environment variable, and run `python -m jupyterlab Formosa_Telecom_Analysis_v7.ipynb` from the repo root. Select the environment's Python kernel and run all cells. Clear cell outputs before committing notebook edits.

Use `python3 run.py` with the same case input to produce `Output/formosa/workspace.json` for the dashboard. The notebook and dashboard pipeline have separate outputs. The notebook records repeated IDs and keeps the last row in the main tables. The dashboard pipeline quarantines conflicting IDs. For report figures on incremental campaign contribution, use the notebook's campaign audit. It applies the Round 2 date rule and requires both arms and all assigned rows to pass the campaign checks. The dashboard pipeline calculates comparisons from the rows that qualify individually, so its comparison count can differ.

## Replay saved interpretations

Once the team has saved its AI outputs, use them in the judging command.

    python run_notebook.py --data "/path/to/Case pack/Data" --offline --ai-notes "/path/to/3_ai_outputs/notes.json"

To check the new-note flow, add the same-column export.

    python run_notebook.py --data "/path/to/Case pack/Data" --offline --ai-notes "/path/to/3_ai_outputs/notes.json" --new-notes "/path/to/new_support_tickets.csv"

In Jupyter, use `FORMOSA_OUTPUT_DIR`, `FORMOSA_AI_NOTES` and `FORMOSA_NEW_NOTES` for the same options. By default live runs save labels in `AI_Output/notes.json`. The notebook and dashboard pipeline read this file automatically in offline mode and fall back to legacy caches when it is absent.

## Note interpretation

Without an API key, the runner replays saved labels offline. Each saved record has ticket_id, input_sha256 for the trimmed original text, reason, cancel_intent and a verbatim evidence excerpt. The notebook accepts the team's earlier saved results using that schema. Missing, changed or invalid interpretations stay unknown in review_queue.csv. New unmatched records also appear in new_notes_review_queue.csv. The dated analysis uses the planning snapshot of 1 July 2026.

`run_notebook.py` enables live DeepSeek labeling when `DEEPSEEK_API_KEY` is set. Use `--offline` to replay saved labels with a key still set. Use `--live-ai` to require a key explicitly. The prompt lives in `formosa_notes.py`. Run it with the approved case inputs and a small request limit first.

    python run_notebook.py --data "/path/to/Case pack/Data" --ai-limit 20

The model defaults to deepseek-flash and can be set with FORMOSA_DEEPSEEK_MODEL. The live command submits note text for interpretation and may incur API charges. It saves validated results, the prompt, model, and processing time for replay. Use one live process per saved-results file. Unprocessed notes stay unknown. Review the outputs before treating a note interpretation as reliable evidence. Include the actual saved AI outputs and how_we_did_it.md in the team's submission. [DeepSeek JSON mode](https://api-docs.deepseek.com/guides/json_mode/).

## Useful outputs

| Output | What to use it for |
| --- | --- |
| customer_table.csv, DATA_MAP.md, cleaning_log.csv | Verify the clean case rebuild |
| monthly_postpaid_churn.csv, temporal_churn_model_metrics.csv | Report the case's monthly churn and the out-of-time ranking test |
| review_queue.csv, new_notes_review_queue.csv | Identify notes that still need interpretation |
| retention_review.csv, upsell_candidates.csv, prepaid_upsell_review.csv | Review rule-based audience eligibility at the case date |
| campaign_attributed_vs_incremental.csv | Compare attributed revenue and eligible holdout estimates |
| campaign_incrementality_audit.csv | Check comparison eligibility, assumptions and uncertainty |
| campaign_treatment_vs_holdout_lift_ci.png | See conversion-rate differences among the largest valid holdouts |
| campaign_creative_review.csv | Check exact closing text, Formosa naming and literal claim flags |

Owned campaigns from July 2025 qualify for financial estimates when the case-documented randomization and data checks apply. The analysis requires complete 30-day windows, both arms, one row per customer and campaign, and valid outcomes. It projects the treatment-minus-holdout credit per assigned customer onto whole-base campaign sends. Net contribution is 60% of that incremental credit less whole-campaign spend. Revenue intervals are approximate and withheld when either arm has fewer than five events. Paid results are attributed. Report campaigns separately because a purchase may receive credit in several campaigns.

The churn model uses only support information dated by the chosen cutoff. Earlier customer rosters are incomplete, so treat its output as an exploratory ranking. Review audiences require individual consent and approval. The copy check verifies exact footers and flags literal wording. Human review covers paraphrases and claim substantiation.

The team still owns the written commercial recommendations, annual NT$ ranges, costed 90-day pilot, report and slides.

## Verification on the supplied case pack

The offline run rebuilt 50,000 clean customer rows and produced financial estimates for 44 case-documented holdout comparisons. A second run replayed the team's 24 saved note interpretations and refreshed all audience files after a new unmatched test note. The test note stayed unknown. The DeepSeek request and save path were tested with a mock response. This package contains the code and instructions.
