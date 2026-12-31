# Formosa campaign engine

A Python pipeline and dashboard that help a telecom marketing team decide who to contact, what to offer, and whether a campaign really worked. Built by Team Vibbetech for DeployAI, an AI case competition held at National Tsing Hua University in autumn 2026.

Formosa Telecom is a fictional company and all of its case data is synthetic.

## What it does

- **Cleans messy exports** (duplicates, mixed date formats, coded values) and logs every step.
- **Reads support notes** using saved AI labels. A note without a label stays "unknown" and goes to a review queue.
- **Picks audiences by written rules** for retention, upgrades, win-back and new customers.
- **Builds campaign packs** from an Excel brief. Code, not the AI model, controls the offer, prices, legal footer, budget and held-back group.
- **Refuses bad briefs**, such as unapproved offers, banned claims or budgets above the limit.
- **Measures past campaigns** against their randomly held-back groups instead of trusting credited conversions.
- **Plans a 90-day pilot** with costs, sample sizes and stop rules.

Nothing is ever sent. A person approves every campaign.

## Try the dashboard

You need Node.js 22.22 or newer. The dashboard opens with made-up demo data.

```bash
cd frontend
npm ci
npm run dev
```

Then open http://127.0.0.1:5173.

## Run the full pipeline

The organizers' customer files and case documents are not included, so the full pipeline can't run from this repository alone. With an approved copy of the case data, follow the [engine guide](campaign_engine/handin/2_code/README.md). Its results tables come from the original case data.

`campaign_engine/handin/2_code/Data/brand_guidelines.md` is a short replacement written for this repository, not the organizers' document.

## Project layout

| Path | What is there |
|---|---|
| `campaign_engine/handin/2_code/` | The main engine: cleaning, analysis, sizing, campaigns and pilot |
| `frontend/` | React and TypeScript dashboard |
| `run.py`, `Formosa_Telecom_Analysis_v7.ipynb` | Dashboard analysis and the analysis notebook |
| `backend/` | CSV to SQLite importers |
| `api/`, `demo_ai.py`, `demo_campaign.py` | Online demo with invented customers |
| `tests/` | Python and password-gate tests |

## Tests

```bash
python -m pip install -r requirements-processor.txt
python -m unittest discover -s tests -p "test_*.py"
npm ci
npm test
npm ci --prefix frontend
npm test --prefix frontend
```

## More documentation

- [Combined offline app](docs/COMBINED_APP.md)
- [Analysis pipeline](docs/PIPELINE.md)
- [Notebook](docs/NOTEBOOK.md)
- [Offline campaigns](docs/OFFLINE_CAMPAIGNS.md)
- [Online demo](docs/ONLINE_PREVIEW.md)
- [Measurement and pilot](docs/MEASUREMENT_PILOT.md)
- [Support-note sentiment](docs/SENTIMENT.md)
- [Research atlas](docs/RESEARCH_ATLAS.md)

## Known limits

- Only campaigns with a randomly held-back group support claims about cause. Paid channel results are attributed, not proven.
- Retention was never tested in the case data, so its value is a range until a pilot measures it.
- The case data is a sample, so full-scale figures are estimates.

## Credits

Built by the four members of Team Vibbetech: [@NicolasBradley](https://github.com/NicolasBradley), [@BryanGilbert-T](https://github.com/BryanGilbert-T), [@vincentsamuel-cloud](https://github.com/vincentsamuel-cloud) and [@Fincarson](https://github.com/Fincarson).

The cleaner in `backend/vincent/` is used under its own [MIT license](backend/vincent/LICENSE). AI tools helped with the code, the support-note labels and the campaign wording.
