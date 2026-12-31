# Formosa Telecom pipeline

## What this is
Vivian Hsu, CMO of Formosa Telecom, asked who is about to leave, who could buy more, which campaigns win new customers at a cost that pays back, and for one 90-day pilot inside the approved budget.
This code rebuilds the analysis, tables and charts from the raw files in one command, offline, and can compare the result against reviewed reference outputs. This repaired copy changes some forecasts and dates; reconcile the report before submission. A marketer who does not code gets a checked campaign from an Excel brief by double-clicking one file.
You get a fresh output folder with the same files as `4_outputs`, a line that says MATCH when the numbers agree, and campaign packs that open in Excel.

## Results to expect
A rerun compares every number in `4_outputs/headline_numbers.json` with the fresh run, within the tolerance written next to it. These are the repaired run's headline values; some differ from the original report:

| What | Key in headline_numbers.json | Value | Tolerance | Appears in |
|---|---|---|---|---|
| Mean monthly postpaid churn, Jan to Jun 2026 (percent) | churn.postpaid_monthly_mean | 1.8355340702855543 | rel 1e-06 | 03_monthly_churn.csv |
| Lift of 60-day churn after an AI-read leave signal before 1 Jan 2026 | warning.ai_leave_any_lift_first_cutoff | 12.26 | abs 0.005 | 03_cutoff_tests.csv |
| Audience A1 in the sample (postpaid customers whose notes say they may leave) | engine.audience_A1_sample | 101 | exact | 05_audiences.csv |
| Audience A2 in the sample (basic customers who can take the Plan upgrade) | engine.audience_A2_sample | 12987 | exact | 05_audiences.csv |
| Audience A3 in the sample (customers who left this year) | engine.audience_A3_sample | 5115 | exact | 05_audiences.csv |
| Treated minus held-back conversion, all held-back campaigns (points) | campaigns.pooled_lift_points | 0.1424 | abs 0.0001 | 03_campaign_lift.csv |
| Share of credited conversions the held-back groups show were caused (percent) | past.caused_share_pct | 39.46 | abs 0.01 | 06_past_earned.csv |
| Caused six-month profit of the held-back campaigns (NT$) | past.caused_profit_twd | -2430619.0 | abs 1.0 | 06_past_earned.csv |
| Goal 1 annual value, base scenario (NT$ a year) | sizing.goal1_base_twd | 323156.48 | abs 1.0 | 04_page_one.csv |
| Goal 2 annual value, base scenario (NT$ a year) | sizing.goal2_base_twd | 2477651.66 | abs 1.0 | 04_page_one.csv |
| Goal 3 annual value, base scenario (NT$ a year) | sizing.goal3_base_twd | 755615.96 | abs 1.0 | 04_page_one.csv |
| Past campaigns whose body lacks the legal footer | engine.audit_footer_missing | 72 | exact | 05_audit_findings.csv |
| Past campaigns with a banned claim or close paraphrase | engine.audit_banned_headlines | 17 | exact | 05_audit_findings.csv |
| The pilot's reservations against the approved budget (NT$) | pilot.reserved_twd | 1733229.1 | abs 1.0 | 06_pilot_budget.csv |

MATCH means the numbers reproduce; it does not prove the analysis is right.

## What you need
- Python 3.12 to 3.15 (64-bit), on Windows or Mac. No admin rights. Nothing else is installed on your machine: the packages go into a folder inside `2_code`.
- Internet only for the install step. The run itself never uses the network and needs no API key.
- Time: the install takes about 5 minutes and the run about 2 minutes on our laptop (see "Verified" at the end; `run_manifest.json` records every run's duration).

Check your Python first. Windows: open a terminal and type `py --list` (or `python --version`). Mac: open Terminal and type `python3 --version`. If the version is older than 3.12 (a Mac's built-in python3 is often 3.9), install Python 3.14 from python.org. On Windows, tick "Add python.exe to PATH" in the installer.

## Install and run

**For judges.** Install the pinned packages from this folder's `requirements.txt` using the Mac or Windows steps below. Put the organizer's `Data/` beside `handin/` and the supplied `3_ai_outputs/` beside this `2_code/` folder. Run `run.py` with the installed environment's Python. The run reads the team's saved support-note interpretations and campaign drafts offline. See `3_ai_outputs/how_we_did_it.md` for their prompts, models and checks.

To test fresh data, run `run.py --new-notes PATH_TO_CSV` with a same-column support-notes export. Open the fresh run's `05_audiences.csv` and the `03_` review queue listed in `00_index.csv`. New notes without saved labels appear as **unknown** until reviewed.

The source-only download excludes raw case inputs, saved AI requests/outputs and generated customer tables. For an offline case replay, copy your approved original `3_ai_outputs` into `handin` beside `2_code`; keep any reviewed reference results in sibling `4_outputs`. Without saved interpretations, notes remain unknown. Without reference results, verification reports nothing to compare. No API key is needed. Put the supplied `Data` folder beside `handin` (outside `2_code`). If you opened this guide on GitHub, the `campaign_engine` folder is the private workspace in the layout below. The brief commands and double-click launchers find that folder automatically. Alternatively use `--data` when rebuilding. Legacy development checkouts with `2_code/data/raw` remain supported.
Keep `2_code`, your approved saved `3_ai_outputs`, and any reviewed reference `4_outputs` side by side inside `handin`. The source-only download supplies `2_code`; obtain the other folders from the private case workspace when needed. If they are elsewhere, use `--data`, `--ai` and `verify --against` below.

Arrange the files like this. Run the commands from `2_code`; use the saved reference outputs from this same code version.

```text
private-workspace/
  Data/                      supplied by the organizers
  handin/
    2_code/                  this README, run.py and requirements.txt
    3_ai_outputs/            saved interpretations, drafts and how_we_did_it.md
    4_outputs/               reviewed comparison files and generated campaign examples
```

Windows (PowerShell or Command Prompt), from the `handin` folder:
```
cd 2_code
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python run.py
```
Any installed Python from 3.12 to 3.15 works: `py -3.13 -m venv .venv`, or `python -m venv .venv` if `python --version` shows one of them. The commands call the environment's own Python directly, so nothing needs to be activated and PowerShell's script policy never gets in the way.

Mac (Terminal), from the `handin` folder:
```
cd 2_code
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run.py
```
If you have 3.12, 3.13 or 3.15 instead, use that name (for example `python3.13 -m venv .venv`).

Example repaired run output (timings and machine details vary; comparison requires the repaired reference outputs):
```
Formosa pipeline 0.1.0  (Python 3.13.2, Darwin)
Checking inputs ............ ok (5 data files, 240 sample messages, checksums match)
Stage inventory ............ ok (0.4 s)
Stage clean ................ ok (13.6 s)
Notes: 7876 of 7880 non-blank notes labelled from saved AI outputs (coverage 99.9%); 60 in the review queue
Stage notes ................ ok (2.4 s)
Analysis: 25 tables, 12 checks (0 fail)
Stage analysis ............. ok (13.1 s)
Sizing: 153 register inputs, Goal 1 base NT$323,156, Goal 2 NT$2,477,652, Goal 3 NT$755,616 a year; 13 checks (0 fail)
Stage sizing ............... ok (4.7 s)
Engine: 9 offers, audiences A1 101, A1M 56, A2 12987, A3 5115, 5 campaigns built (5 pass), 9 briefs refused, NT$1,733,229 reserved; audit: 72 footers missing, 17 banned headlines; 14 checks (0 fail)
Stage engine ............... ok (6.1 s)
Pilot: past campaigns caused 39.46% (14.75% to 61.73%) of credited conversions, caused profit NT$-2,430,619 (NT$-10,732,657 to NT$4,716,837); pilot reserves NT$1,733,229 of NT$2,500,000 in 12 cells; harm boundary false-alarm rate 0.0495; 11 checks (0 fail)
Stage pilot ................ ok (9.9 s)
Outputs written to 2_code/rerun_outputs/run_2026-11-08_015648
Verify against 4_outputs ... MATCH (119 of 119 headline numbers, 137 of 137 data files)
MATCH: 119 of 119 headline numbers and 137 of 137 data files agree with 4_outputs
A match proves the run reproduces our results, not that the analysis is right.
```
Every normal run writes into a new folder under `Output/campaign_engine/rerun_outputs/` at the project root. The run folder holds the same files as `4_outputs` plus `verify_report.txt`. To compare again later, run `python run.py verify RUN_DIR` with the path to the completed run. Use `--against DIR` to compare with another folder.

The default saved-label and draft folder is `AI_Output/campaign_engine/`. Offline replay can still read the original `3_ai_outputs` folder when the new one is absent. Copy the contents of `3_ai_outputs` into `AI_Output/campaign_engine/` before saving new AI results to keep earlier labels and drafts available. The `--ai` flag selects an explicit folder. DeepSeek's notebook cache uses a separate schema and lives at `AI_Output/notes.json`.

New CLI campaign portfolios go under `Output/campaign_engine/campaign_packs/`. The CLI keeps using an existing `2_code/campaign_packs/` portfolio so reservations carry forward. To switch locations, close the engine and move that entire folder with its database. Pilot readouts go under `Output/campaign_engine/pilot_readouts/`.

The commands, all from the `2_code` folder with the environment's Python (`.venv\Scripts\python` on Windows, `.venv/bin/python` on a Mac) in place of `python`:

| Command | What it does |
|---|---|
| `python run.py` | Rebuild everything into a new folder, then compare with `4_outputs`. |
| `python run.py --new-notes FILE` | The same, with a new support-notes file added (see "New data and the AI step"). |
| `python run.py --out DIR` | Write to DIR instead (it must be new or empty). |
| `python run.py --data DIR --ai DIR` | Use another raw data folder or saved-AI-outputs folder. |
| `python run.py verify RUN_DIR [--against DIR]` | Compare a finished run folder with `4_outputs`, or with DIR. |
| `python run.py check` | Check the Python, the packages and the input files. Writes nothing. |
| `python run.py brief FILE.xlsx [--out DIR] [--live]` | One filled brief form to one campaign pack. |
| `python run.py brief --template [FILE]` | Write a blank brief form (default `brief_template.xlsx` in the current folder). |
| `python run.py brief PACK.xlsx --recheck` | Rerun the checker on the edited `final_text` cells of a pack. |
| `python run.py make-campaigns` | Every brief in `briefs_in/` without a pack yet to a pack in `campaign_packs/` (what the double-click launcher runs). |
| `python run.py recheck-campaigns` | Recheck every pack in `campaign_packs/` whose messages were edited (what the other launcher runs). |
| `python run.py pilot-readout OUTCOMES.csv [--as-of DATE] [--out DIR] [--plan FILE]` | A live pilot's daily records to the weekly scorecard and, from day 90, the readout. |
| `python run.py --publish` | Team only: rebuild, then replace `4_outputs` with the new outputs. |

Exit codes: 0 success or MATCH; 1 the verify step found differences, or a brief was refused or blocked; 2 a problem with the input, the environment or a file held open by another program (the message says what to do); 3 an internal error (one line on screen, the full traceback in `run_log.txt`).

## Make a campaign (for a marketer)
You fill in a short brief in Excel and get a checked campaign back. Nothing is sent by the code: you read the pack, edit the wording if you like, and approve every send yourself.

The double-click way:
1. Copy `briefs/brief_template.xlsx` into the `briefs_in` folder and give it a name. Fill in the `value` column of the Brief sheet (the sheet "How to fill this in" explains every row). Required: `brief_id`, `objective`, `channel`, `budget_cap_twd`, `single_minded_idea`. Leave `audience_id` and `offer_id` blank and the engine proposes the decided audience and offer for the objective. Save and close Excel.
2. Double-click `make_campaigns.bat` (Windows) or `make_campaigns.command` (Mac) in the `2_code` folder. It prints one line per brief (made, refused with the rule and a fix, or questions to answer) and opens the `campaign_packs` folder. The first run after a code change rebuilds the tables (about a minute); later runs take seconds. Filled examples to copy from are in `briefs/examples/`.
3. Open your pack in `campaign_packs/<brief_id>/`: an Excel file and a Markdown file with the same content. Sheets: Summary (who, offer, channel, the recommended message, timing, the held-back group, the money, the stop rule, why this audience and this offer), Brief (what you typed), Audience (the written rule with its counts), Messages (two or three variants; the offer line and the legal footer are written by the engine), QA (14 checks), Money, Stop rule, Decision record (yours to sign), Send list (the sample customers with their group).
4. To change wording, edit the `final_text` cells on the Messages sheet, save, close Excel and double-click `recheck_campaigns.bat` or `recheck_campaigns.command`. It writes `<brief_id>_recheck.xlsx` and `.md` next to the pack and prints pass or blocked, with the rule and a suggested fix.
5. A brief that already has a pack is skipped; save it again to get a new pack. Packs are never overwritten. `briefs_in/HOW_TO.txt` repeats these steps.

On a Mac, a `.command` file downloaded from Drive may have lost its permission to run. Either right-click it and choose Open, or run once in Terminal from the `2_code` folder: `chmod +x make_campaigns.command recheck_campaigns.command`.

A filled example is `briefs/examples/B1_retention_care_boost.xlsx`. Its required fields ask for a retention campaign over Outbound Call, capped at NT$500,000, with one short idea about keeping customers on a suitable plan. The normal rerun automatically generates the example; judges do not need to fill out a brief. Open its saved Excel and Markdown results in private `4_outputs` as `05_pack_B1.xlsx` and `05_pack_B1.md`.

The typed way does the same, one brief at a time:
```
python run.py brief --template my_brief.xlsx
python run.py brief my_brief.xlsx
python run.py brief campaign_packs/my_brief/my_brief.xlsx --recheck
```

What a pack looks like. From the Summary of the retention example `4_outputs/05_pack_B1.md`:
```
| who | A1: active postpaid customers with a labelled leave note (decided or considering) dated 2026-04-02 to 2026-06-30; a care call first, then the Data boost where it fits (a bill complaint in the window or an unlimited or unknown allowance means care only) (101 in the sample, 13,130 at scale) |
| offer | Data boost (data_boost): An extra 10 GB a month for six months |
| channel | Outbound Call |
| message | variant 1 recommended: Hello, this is Formosa Telecom calling. You told our support team you might leave, so we would like to check that your rate plan still fits how you use your phone. |
| contacts | 3,533 contacted at scale, 2,269 held back (5,803 selected); boost-eligible cell (65.35% of the selected): held back 33%, care only 33%, care plus Data boost 33%; not eligible (bill complaint, unlimited or unknown allowance): held back 50%, care only 50%; equal arms inside each cell, drawn before the send |
| money reserved | NT$433,240 against the cap NT$500,000 (sends NT$42,507, offers NT$379,187, media NT$0, creative NT$11,546 from CMP0025, fee NT$0) |
```
Its first message, a call script, with the offer line and the footer the engine added:
```
> Hello, this is Formosa Telecom calling. You told our support team you might leave, so we would like to check that your rate plan still fits how you use your phone.
>
> How are you finding your current rate plan, and is there anything about it that does not suit you?
>
> If you need more room for data, we can talk about the Data boost, which adds more data each month.
>
> If the customer says they may leave, offer the Data boost: An extra 10 GB a month for six months.
>
> If your current rate plan fits, there is nothing you need to do. Thank you for your time, and you can reach us at a Formosa Telecom store any time.
>
> Plan details are governed by the formal contract and the latest published notice. Actual rates, offers, and terms of use are subject to the official website or in-store notice and may change without prior notification. For details, call 0800-XXX-XXX or visit a Formosa Telecom store.
```
What a refusal looks like. The brief `briefs/must_refuse/R1_renewal_on_winback.xlsx` asks for the Renewal discount in a win-back campaign; the engine answers (from `4_outputs/05_refusals.csv`):
```
Brief refused (rule offer_objective_channel): The Renewal discount cannot run here: the Renewal discount is approved for retention, not for a winback campaign; the Renewal discount is for active postpaid customers out of contract or within four months of the contract end (a blank contract_end counts as out of contract); the audience here is former.
Suggested fix: use the Comeback offer for former customers
```
A brief with missing fields gets at most three questions instead. The nine briefs in `briefs/must_refuse/` show every refusal (an unapproved offer, a banned claim, family customers, a roaming push, a budget above the pilot, and so on).

What the engine decides, not the model and not you: who qualifies, the offer (by id from the approved table), every price and number in the copy, the legal footer, the channel rules, banned claims and close paraphrases, the budget and call caps, the held-back group. The model only fills the free wording slots, and only in a live run. Every send is approved by a person on the Decision record sheet. The first send is the brief date plus the setup lead time we assume, 7 days (`formosa/config/settings.toml`, `setup_lead_days`).

## What comes out
The run has seven stages. Each writes its files with the part number of the report as a prefix:

| Stage | Part | Code | What it does | Files it writes |
|---|---|---|---|---|
| inventory | 0 | formosa/stages/inventory.py | reads the five raw files as text, checks their columns and counts rows and sample messages | 1 files named 00_... (each one listed in 00_index.csv) |
| clean | 2 | formosa/stages/clean.py and formosa/cleaning/ | cleans every table with a logged rule per step, flags what cannot be trusted and ties out to the fact sheet | 17 files named 02_... (each one listed in 00_index.csv) |
| notes | 3 | formosa/stages/notes.py and formosa/ai/ | matches the saved AI labels to every support note; a note without one is unknown and goes to the review queue | 6 files named 03_... (each one listed in 00_index.csv) |
| analysis | 3 | formosa/stages/analysis.py and formosa/analysis/ | the base and segments, who leaves and the early-warning test at five cutoffs, what past campaigns caused, room to earn, acquisition | 33 files named 03_... (each one listed in 00_index.csv) |
| sizing | 4 | formosa/stages/sizing.py and formosa/sizing/ | each goal in NT$ at full scale as a range, from a register of inputs with their sources | 19 files named 04_... (each one listed in 00_index.csv) |
| engine | 5 | formosa/stages/engine.py and formosa/engine/ | audiences by written rules, the example campaigns from briefs, the copy checker, the audit of past campaigns, the ledger | 30 files named 05_... (each one listed in 00_index.csv) |
| pilot | 6 | formosa/stages/pilot.py and formosa/pilot/ | ranges on what past campaigns earned, the pilot cells, budget, power, expected impact, stop rules and the test card | 26 files named 06_... (each one listed in 00_index.csv) |

`4_outputs/00_index.csv` lists every file with one sentence on what it is, its row count, the module that writes it and whether its numbers are measured (against a held-back group), estimated, credited (the campaign tool, no control group), simulated or an input check. The other shared pieces: `formosa/core/` (reading, writing, hashing, the audited merge and the cleaning log), `formosa/report/charts.py` (every chart), `formosa/pipeline.py` (the stage loop), `formosa/verify.py` (the comparison), `formosa/index.py` (the index).

Open these first, one per part: `02_cleaning_summary.md`, `03_findings_summary.md`, `04_sizing_summary.md` with the workbook `04_sizing_workbook.xlsx`, `05_engine_summary.md`, `06_pilot_summary.md` and the test card `06_test_card.md`. Every number in a summary is read from a table in the same folder.

## New data and the AI step
Put the added rows in a new file beside `Data/support_tickets.csv`, leaving the original untouched. From `2_code` run `python run.py --new-notes "../../Data/added_support_notes.csv"` using the same Python as above. The file needs the five columns of `support_tickets.csv` (`ticket_id`, `sub_id`, `date`, `category`, `free_text_note`) in any order, comma, semicolon or tab separated. Formosa's agents write notes daily, so this is the daily run: the new rows are cleaned with the same rules, rows the pipeline cannot use are listed in `02_new_notes_review.csv` with the reason, the console says how many were read, added, dropped as duplicates and held back, and every audience is refreshed. A note whose text already has a saved AI label is labelled at once; a note with no saved label is "unknown" in `03_review_queue.csv` for a person to read. The run never calls a model and never stops on a bad row. The verify step lists the expected differences from `4_outputs`; a successful refresh exits with code 0. Open the new run's `05_audiences.csv` for the refreshed counts.

The early-warning cutoff test runs inside every `python run.py` at the cutoffs in `settings.toml` and lands in `03_cutoff_tests.csv`; `python run.py cutoff --date 2026-01-01` only says so.

During a live pilot, Formosa's systems give daily records of cancellations and offer acceptances for contacted and held-back customers alike. Put them in one CSV with these columns, in any order (extra columns are ignored):

| Column | What it holds |
|---|---|
| `sub_id` | the customer id |
| `campaign_id` | `B1_retention_care_boost`, `B1M_retention_message_care_boost` or `B3_winback_comeback` |
| `stratum` | `call`, `message` or `win-back` |
| `arm` | `held_back`, `care_only`, `care_boost` or `contacted`, as assigned before the send |
| `assigned_on` | the assignment date, YYYY-MM-DD |
| `contacted` | `y` if the customer was dialled or sent the message, else `n` |
| `offer_accepted_on` | the date the offer was booked, or blank |
| `left_on` | the cancellation date, or blank |
| `returned_on` | the date a former customer returned on a new contract, or blank |

An optional `eligibility` column (`eligible` or `not_eligible`) sharpens the Data boost comparison. Then `python run.py pilot-readout outcomes.csv` writes `pilot_readouts/<date>/`: the scorecard (group sizes with the sample-ratio test, committed cost against the reservation, calls used, the harm check against the stop-rule boundary), from day 90 the readout (every comparison with its rates, difference, 95% range, save rate, break-even and the pre-registered verdict) and a Markdown version. A missing column stops with a message naming it; a row with an unreadable date or an unknown arm is set aside in `quarantined_rows.csv` and counted. The plan is read from `4_outputs/06_pilot_plan.json`. To see the format, run it on `4_outputs/06_readout_demo_SIMULATED_outcomes.csv`: every output of that run says SIMULATED DATA.

The judge rerun never uses live AI. For separately authorized live use only, set `ANTHROPIC_API_KEY` in the environment (Windows: `set ANTHROPIC_API_KEY=...`; Mac: `export ANTHROPIC_API_KEY=...`). Two commands use it:
- `python run.py brief my_brief.xlsx --live` drafts the wording of a new brief through the API with the prompt file `prompts/campaign_copy_v1.md` and checks the answer against `prompts/campaign_copy_v1.schema.json` (one repair request on a bad answer). What is sent: the prompt file and the request the engine builds, which is the brief, the audience rule in plain English with its counts, the offer wording and the slot limits. Never a customer row, a note or a customer id. The draft and a record (model requested and returned, date, prompt version, request hash, tokens, verdict) are saved under `3_ai_outputs/campaign_drafts/outputs/`, so a later offline run reproduces the pack. Without the key, `--live` stops with `Set ANTHROPIC_API_KEY to use --live, or run without --live to get template copy.` and writes nothing.
- `python -m formosa.ai label-live [--notes FILE] [--limit N]` labels the notes that have no saved label with `prompts/note_labels_v1.md` and `prompts/note_labels_v1.schema.json`. What is sent: the prompt file and the note text, one note at a time. Every answer is validated in code and the valid lines are written to `3_ai_outputs/note_labels/outputs/live_<date>_<n>.jsonl`; a note the model could not label stays "unknown".

For an authorized live refresh, run `python -m formosa.ai label-live --notes FILE` first.
Then run `python run.py --new-notes FILE` with the same file to rebuild audiences and example campaigns from the saved labels.

The model id is pinned in `settings.toml` (`[llm]`). The key is read from the environment only and never printed, logged or saved. The rerun never needs it: the example briefs use the drafts saved in `3_ai_outputs/campaign_drafts/outputs/`, a new brief without a saved draft gets template copy plus a "needs a live run" line in its pack, and new notes without a saved label wait in the review queue.

## How AI was used
A model read the support notes once and drafted the wording of the example campaigns once; everything else is plain code that the team specified and tested. Every AI output is saved in `3_ai_outputs` and the rerun reads those files only.
Details, per step, with what was proposed, what we kept and how it was checked: `3_ai_outputs/how_we_did_it.md`; what each folder holds: `3_ai_outputs/README.md`.

## Known limits
- Reproduced is not correct: MATCH shows the code gives the same numbers again, not that the method is right.
- Only the held-back groups support causal claims (the lift, the caused share, the harm check, the pilot). Everything else is correlation or credited by the campaign tool with no control group, and the tables say which.
- The customer columns hold their latest values (plan, bill, allowance, contract end, region, phone tier, tenure). They describe today's audience and are never used as of an earlier date; the dated support notes are the only time-honest signal, and the cutoff test uses only them.
- The customer files are a 1-in-130 sample. Every count at scale carries a range, and the retention audiences are small in the sample (about a hundred customers), so they show the mechanics and the ranges are wide.
- The save rate is unknown until the pilot measures it. The retention value is a range over stated save-rate scenarios.
- The four hand-label comparisons in `03_label_agreement.csv` are pending until two team members fill `3_ai_outputs/hand_labels/hand_labels_A.csv` and `hand_labels_B.csv`; the AI-against-AI repeat is in.
- Taiwan's rules on marketing messages and personal data are not checked by the code; the brand guide and the fact sheet are.
- There are no per-customer consent flags in the data. Reach is planned from the fact sheet's channel shares, and the send list says to check Formosa's consent list at send time.

## Troubleshooting
- "python is not recognised" (Windows): Python is not on your PATH. Use `py -3.14` instead of `python`, or reinstall from python.org and tick "Add python.exe to PATH".
- "No matching distribution found for numpy==..." during the install: your Python is outside 3.12 to 3.15. Make the `.venv` with a supported one (see "What you need").
- "This needs Python 3.12 to 3.15; you have ...": the same problem at run time. Create the `.venv` with a supported Python and run again.
- PowerShell says scripts are disabled: you do not need to activate anything. Every command above calls `.venv\Scripts\python` directly.
- "The raw data is missing. Looked in: ...": the five CSV files and the `sample_messages` folder are not where the code looked. The message lists every path it tried and the `--data` flag to point elsewhere. The source-only package contains no raw case data. Put your approved `Data` folder beside `handin`, or use `--data`.
- "No 4_outputs folder with our results next to 2_code": you downloaded `2_code` alone. Download the whole folder, or compare with `python run.py verify RUN_DIR --against DIR`.
- "These raw files differ from the copy we shipped: ...": an input file changed (a different download, or a file saved by Excel). The run carries on and names the file; the numbers may then differ from ours. `data/raw_checksums.csv` holds the expected SHA-256 values for the original case inputs, without their contents.
- "Cannot write ... Close it (it may be open in Excel) and run again" or "Cannot open ... Close it (it may be open in Excel)": a file is open in another program. Close it and run again. Nothing was half-written.
- The first run feels slow: the clean and analysis stages do most of the work; the pilot stage runs three bootstraps and a simulation. The whole run is about two minutes on our laptop (see "Verified").
- A `.command` file will not open on a Mac: right-click it and choose Open, or run `chmod +x make_campaigns.command recheck_campaigns.command` once in Terminal from the `2_code` folder.
- The folder path has spaces or Chinese characters: that is fine. The code resolves every path from its own location and is tested on such a path.
- Windows on ARM: install the x64 Python from python.org; the pinned packages ship x64 wheels and Windows runs them.
- Anything else: send us `run_log.txt` from the run folder named in "Outputs written to", together with the command you ran.

## Notes for IT and data handling
- Runs as a normal user, no admin rights, inside one folder. The packages are the ones in `requirements.txt` (pandas, numpy, scipy, scikit-learn, statsmodels, matplotlib, openpyxl and what they need), pinned to exact versions, installed into `2_code/.venv`.
- Customer data stays on the machine. The run, the campaign engine and the readout read and write files in this folder and nothing leaves it. The run blocks every network call and stops if one is attempted.
- Nothing leaves the machine unless someone runs `--live` or `label-live` with a key. Then the only things sent are the prompt file with either the note text (labels) or the brief, the audience rule with aggregate counts and the offer wording (drafts). Never a customer row, a customer id or a file.
- Keys come from an environment variable only and are never stored, printed or logged. The folder holds no key.
- Outputs are files: CSV (UTF-8 with a byte order mark, so Excel reads them), Excel workbooks, Markdown, PNG and JSON. `run_manifest.json` records every run with the SHA-256 of every input and output, the package versions and the seed.

## Who runs this at Formosa (proposed roles)
Formosa named no owners, so these are proposals, written into the pilot's test card:
- A campaign manager makes campaigns from briefs with the launchers, approves every send on the Decision record sheet, and owns the pilot and the Monday review.
- The call-centre lead works the daily call list the engine writes (`05_call_list_month1.csv` for the first month) and records the outcomes.
- The Monday pilot review reads the scorecard from `pilot-readout` and applies the stop rules in `06_stop_rules.csv`; nobody moves money outside them.
- Finance owns the readout draw and the definitions: what counts as a kept customer and the six-month credit.
- After the pilot, one person on the marketing team keeps the code: the only running cost is the model calls when `--live` or `label-live` is used; the rerun, the launchers and the readout cost nothing to run.

## What another team could reuse
- The data checks and the cleaning log: every rule is a function with its source, counts before and after, and a check that guards it (`formosa/cleaning/`).
- AI labels checked against hand labels, with the review queue for everything the model could not decide (`formosa/ai/`).
- Held-back measurement: the lift, the caused share and the ranges against random held-back groups, and the pilot design with its stop rules (`formosa/analysis/`, `formosa/pilot/`).
- The compliance gate: approved offers by id, the footer written by code, banned claims and paraphrases blocked on every field before review (`formosa/engine/checker.py`).

## Verified
Original build verification, before the offline integration repairs. Current repair validation is recorded in the integration notes.

| Date | Who | Operating system | Python | Install (min) | Run (min) | Result |
|---|---|---|---|---|---|---|
| 2026-11-08 | Team build laptop (tools/fresh_install_check.py) | Windows 11 | 3.14.8 | 4.6 | 2.1 | MATCH |

## Offline integration repair

This is a repaired copy of archive revision 1d63df13560e1127d343db46107f12dc9966ebe8. The original archive and report remain separate. The calendar now reserves setup time inside the 90-day pilot. Historical Plan upgrade subsets no longer select rows based on conversion; latest-plan subsets remain exploratory. The revised Goal 2 forecast and call/message allocation therefore differ from the original submission. Reconcile the report and slides before using this copy for judging.

All briefs for one pilot must use the same campaign_packs folder. Its private .portfolio.sqlite3 database coordinates reservations and selected customers across individual and batch brief commands, including regular-funded call capacity. Different output folders and the full pipeline's example campaigns are separate planning portfolios; do not combine them as one approved pilot. Revisions of the same brief ID replace only that proposal's reservation. A failed pack write can leave a conservative reservation. Copy rechecks preserve original non-copy checks and do not revalidate against new account/consent data. Nothing is sent.

After producing packs, run `python export_proposals.py --packs campaign_packs --out proposals.json`. For the full pipeline's examples use `python export_proposals.py --run ../4_outputs --out proposals.json`. The export contains aggregate forecasts and no send-list customers. Open the optional offline dashboard and choose Submit data, Campaign proposals. Forecasts never become measured profit.

The reference outputs in the private working copy were rebuilt locally and are excluded from the source-only download. Refreshed regression expectations record the corrected configuration; they do not independently validate the business assumptions. Existing formula, offline execution, unknown-note handling and new safety regression tests remain in place.

Repair validation on macOS, Python 3.13.2: the full suite passed 300 tests with one skipped; all 10 focused safety tests then passed, including the added external Data discovery check. A fresh offline rebuild matched all 119 headline numbers and 137 data files against the repaired reference snapshot. The developer working copy contains the test suite; the source-only download includes only the synthetic planted campaign-check fixtures and input hashes, with no case rows or saved AI records.
