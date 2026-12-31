# Formosa Campaign Engine | DeployAI Case Competition 2026

So basically, this helps a telecom marketing team figure out three things: who to contact, what to offer them, and did the campaign actually work or did it just look like it worked.

Our team, Vibbetech, built this for [DeployAI](https://deployai-case.com), an AI case competition at National Tsing Hua University in late 2026.

Formosa Telecom isn't a real company, by the way. All the case data is made up too, but it's messy on purpose, just like real data.

<br>

## What it does

- **Cleans the messy data.** Duplicates, mixed date formats, weird codes, you name it. Every fix gets logged, so nothing changes behind your back.
- **Reads the support notes.** It uses labels the AI already made and we saved. If a note has no label, it stays "unknown" and waits for a person. No guessing.
- **Picks who to contact.** It uses written rules, so you can always check why someone is on the list.
- **Turns a short Excel brief into a full campaign.** The AI only helps with the wording. The offer, prices, legal footer and budget all come from code, because we don't trust AI with money.
- **Says no to bad briefs.** Offer not approved? No. Banned claim? No. Over budget? Also no.
- **Checks if old campaigns really worked.** Some customers were randomly left out of past campaigns, so we compare against them instead of just believing the credited sales.
- **Plans a 90-day pilot.** With the costs, the group sizes, and rules for when to stop.

Also, it never sends anything by itself. A person has to approve every campaign.

<br>

## Try the dashboard

This is the easiest way to see it. You only need Node.js 22.22 or newer, and it opens with fake demo data.

```bash
cd frontend
npm ci
npm run dev
```

Then open http://127.0.0.1:5173 and click around.

<br>

## Run the whole thing

You can't run the full pipeline with just this repo, sorry. The case files and customer data belong to the organizers, so we left them out.

If you do have an approved copy, just follow the [engine guide](campaign_engine/handin/2_code/README.md). The results you see in there came from the original case data.

One more thing: the [brand guide](campaign_engine/handin/2_code/Data/brand_guidelines.md) in this repo is a short replacement, not the organizers' original.

<br>

## Run the tests

```bash
python -m pip install -r requirements-processor.txt
python -m unittest discover -s tests -p "test_*.py"
npm ci
npm test
npm ci --prefix frontend
npm test --prefix frontend
```

<br>

## If you want to read more

- [Running the dashboard and engine together](docs/COMBINED_APP.md)
- [How the analysis works](docs/PIPELINE.md)
- [The notebook](docs/NOTEBOOK.md)
- [Making campaigns offline](docs/OFFLINE_CAMPAIGNS.md)
- [The online demo](docs/ONLINE_PREVIEW.md)
- [Measuring campaigns and the pilot](docs/MEASUREMENT_PILOT.md)
- [Support-note sentiment](docs/SENTIMENT.md)
- [The research map](docs/RESEARCH_ATLAS.md)

<br>

## What it can't tell you

- We can only say a campaign *caused* something if some customers were randomly left out of it. Paid ads didn't have that, so those numbers are only what the ad channels got credit for.
- Nobody at Formosa ever tried targeted retention, so we don't know how many customers it would save. That's why it's a range, and why the pilot exists.
- The data is only a sample of the customers, so the full-size numbers are estimates.

<br>

## Credits

Made by the four of us in Team Vibbetech:

- [@Fincarson](https://github.com/Fincarson)
- [@NicolasBradley](https://github.com/NicolasBradley)
- [@BryanGilbert-T](https://github.com/BryanGilbert-T)
- [@vincentsamuel-cloud](https://github.com/vincentsamuel-cloud)

The cleaner in `backend/cleaner/` has its own [MIT license](backend/cleaner/LICENSE). We used AI tools for the code, the support-note labels and the campaign wording.
