# Local case analysis and website connection

The website is a viewing layer. The Python pipeline is independently reproducible and uses only Python's standard library. It never calls an AI service, downloads a model, or requires an API key. Use Python 3.10 or newer. No third-party Python installation is needed.

## Run

Keep the supplied case pack outside Git. From the repository root:

```sh
python3 run.py --data "/path/to/Case pack/Data"
```

On Windows, use `python` if that is the Python command on your machine. The default output is `Output/formosa/`, which is ignored by Git. To choose a different local destination, add `--output /path/to/output`.

If Foundation contains the original case pack, use `python3 run.py --foundation "/path/to/Vibbetech_Foundation"`. The same case paths work for the [analysis notebook](NOTEBOOK.md).

The input directory must contain FACT_SHEET.md, DATA_SHEET.md, brand_guidelines.md and all five original CSVs. Read the case brief and official FAQ before interpreting the outputs. The script fingerprints the documents and source data before processing.

## Open the results

1. Start the website using the frontend README.
2. Open **Connectors → Open analysis files**.
3. Choose Open local analysis and select `Output/formosa/workspace.json`.
4. Read the cleaning summary, monthly churn, attributed acquisition economics, baseline model comparison and evidence limits.
5. Open Overview or Campaigns to inspect the historical campaign comparisons. Customer signals shows aggregate review counts.

The JSON is parsed in browser memory. It is not uploaded or stored in browser storage. Reloading returns the interface to its demonstration state. Neither raw customer records nor the aggregate workspace file is bundled into the deployable website.

## Main outputs

| File | What it contains |
|---|---|
| `DATA_MAP.md` | Source inventory, grains, joins, time definitions and limitations |
| `inventory.json`, `manifest.json` | Input fingerprints and analysis conventions |
| `cleaning_log.csv`, `quality_issues.csv` | Row-count reconciliation and quality decisions |
| `clean/`, `quarantine/` | Clean tables and conflicting primary-key records |
| `customer_table.csv` | Latest customer facts, support-history aggregates and current rule eligibility |
| `read_notes.csv`, `review_queue.csv` | Saved AI interpretation status and notes requiring review |
| `audiences.csv` | Current postpaid review audiences; not permission to send |
| `campaign_economics.csv` | Within-campaign comparisons, mature sample counts and exploratory intervals |
| `monthly_churn.csv` | January to June rates under the FAQ's denominator |
| `paid_channels.csv` | Attributed, whole-base channel economics over 24 months |
| `channel_costs.csv` | Historical sending and connected-call cost ratios, not future price quotes |
| `copy_audit.csv` | Exact footer, company-name and banned-phrase checks |
| `model_evaluation.json` | Earlier-trained, later-evaluated support-category risk baseline |
| `pilot_scenarios.json` | Explicitly hypothetical retention scenarios and worst-case budget check |
| `campaign_drafts.json` | Assistant-authored approved-offer template proposals; human review required |
| `workspace.json` | Aggregate snapshot for local website import |

## Saved AI outputs

The pipeline reads `AI_Output/notes.json` automatically. Use `--ai-notes /path/to/notes.json` to select a different file. It also looks for legacy caches when the shared file is absent.

Each record needs a ticket_id, SHA-256 hash of the trimmed original note text, reason, cancellation-intent interpretation and a verbatim supporting excerpt. Hash or excerpt mismatches do not enter the interpreted-note count. Saved output records must be reviewable alongside their inputs, prompt, model/tool identity and date.

The initial local demonstration contains 24 assistant interpretations, selected as the first export rows. They are not representative, human-validated, or an evaluation set. Every interpretation remains unreviewed. No AI accuracy or text-feature improvement is claimed. Without that saved file, all notes remain unknown and the pipeline still runs. Do not write an offline text classifier to imitate unavailable AI outputs.

The [analysis notebook](NOTEBOOK.md) has an optional live note adapter that saves the model, prompt and interpreted records for replay. Pass the saved JSON to this offline pipeline with `--ai-notes`.

## Updated notes

```sh
python3 run.py --data "/path/to/Case pack/Data" --new-notes "/path/to/new_support_notes.csv" --ai-notes "/path/to/saved/notes.json"
```

The new export must have the same columns as the original support file. New IDs are appended. New-export records supersede original rows with the same ID; conflicting IDs within the new export are quarantined. Changed note text no longer matches an old AI interpretation. Unseen notes enter the review queue as unknown, while customer aggregates and audiences are rebuilt.

The analysis cutoff remains 1 July 2026. Notes without usable dates or after the recorded-outcome boundary do not enter historical model features. A live pilot would need fresh customer-status and consent records before sending. The supplied pack cannot establish customer status after its own cutoff.

## Statistical boundaries

- Churn is all-cause because the case cannot distinguish voluntary departure from non-payment. The monthly denominator follows Vivian's FAQ definition without inferring exact join dates; latest plan is a historical proxy.
- Historical model features use only support categories and recency before each prediction date. Customers without earlier dated support contacts do not enter this baseline's evaluation cohort. No latest bill, plan, contract or device field is used as a historical predictor.
- Owned-campaign comparisons include all assigned rows with valid outcomes in complete 30-day windows, regardless of delivery or acceptance. Non-identical repeated customer/campaign rows are excluded rather than arbitrarily collapsed.
- Conversion intervals combine Wilson intervals using Newcombe's method. Revenue intervals use a customer-clustered normal approximation. Rare conversions make those revenue intervals exploratory.
- The full-base contribution estimate is `60% x (sample mean treatment revenue - sample mean holdout revenue) x whole-base treatment sends - recorded campaign cost`. Revenue is the case's booked six-month credit, not realized cash. This expansion assumes the sample's treatment effect represents that campaign's audience.
- Campaigns may share customers. A sum of their estimates is descriptive; no portfolio intervention effect or joint confidence interval is claimed. Background-campaign contacts are reported, not conditioned away after assignment.
- No historical comparison identifies a targeted-retention save rate or randomizes between offers. The pilot must learn retention effectiveness.
- Paid-channel totals are attributed and already full base. Customer-level planning counts use the case's approximate factor of 130. June outcomes are incomplete.
- A recent billing category triggers a proposed 60-day review/suppression rule. It does not prove a complaint is still open. Missing contract end is not treated as proof of being out of contract.
- Offer costs are booked separately. The pipeline does not deduct the same discount twice from credited revenue.
- Copy checks cannot establish compliance with paraphrase bans, claim substantiation or every eligibility condition. A person must review the draft.

## Checks

```sh
python3 -m unittest discover -s tests -p 'test_*.py'
cd frontend
npm test
npm run build
```

The implementation validation also checks deterministic reruns and that an unseen note remains unknown after a refresh. The project is not a completed competition submission: human label validation, a justified pilot power calculation, the final report and final slides remain team work.

## Sources

Case FACT_SHEET.md, DATA_SHEET.md, brand_guidelines.md and the official FAQ. These organizer files are not included in this repository.
