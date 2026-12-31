# Online campaign preview

Open the online demo and use username `team` and the separately shared site password when your browser prompts you. Vercel Preview deployments may also ask you to sign in as a team member.

## Upload support notes and create a campaign

1. Open **Try an AI campaign → Upload support notes**. Download the sample CSV or choose your own fictional CSV with `ticket_id,sub_id,date,category,free_text_note`. The online preview accepts up to 25 notes with dates in YYYY-MM-DD format. Use the combined offline app for real or larger files.
2. Select **Label CSV with AI**. The app sends note text one row at a time and leaves unaccepted labels marked **Unknown**. Review the results and download the saved JSONL labels if needed. CSV ticket and customer IDs stay in the browser.
3. Select **Continue to create campaign**. Choose a goal, brief date and budget. The demo uses the accepted labels dated before the brief and links them to invented customers. The goal selects a starting idea and channel. For paid acquisition, enter a media budget within the overall cap.
4. Keep **Draft campaign wording with live AI** selected and choose **Create campaign pack**. The generator reads Formosa's brand guidelines and checks each variant. The engine inserts the approved offer and exact legal footer.
5. Review the title, target, offer and customer wording in **Campaign preview** below the form. The preview identifies AI and template wording. Download the pack or select **Open Campaigns** to review the proposal.

The online engine uses invented customers, baseline support-note labels and costs. Each run starts a fresh reservation calculation.

## Review an offline campaign

1. Follow the [Python hand-in README](../campaign_engine/handin/2_code/README.md). From `2_code`, export aggregate proposals from the new run folder (substitute the folder printed by your run):

   ```sh
   python export_proposals.py --run "rerun_outputs/<your-run-folder>" --out proposals.json
   ```

   Use the same Python environment you used for the rerun. You can also use `--packs PATH` for reviewed private campaign packs.

2. In the preview, choose **Try AI campaign → Campaign proposals** and open `proposals.json`. The file stays in your browser. The initial dashboard uses demonstration figures.
3. In **Campaigns**, review the reserved budget, planned contacts and forecast range. They remain proposals. Review the Excel pack and send list separately in the private offline workspace.

Use the offline hand-in for competition data, the full pipeline rebuild and shared campaign reservations. The preview leaves all sending to the marketer.

## Preview configuration

To use your own OpenRouter key, open **Connectors → AI connection**, choose a model, enter the key and select **Use API key**. Your selection applies to fictional note labeling and AI campaign drafts until you reload the page, close the tab or select **Turn off**. OpenRouter checks your key when you run an AI action.

Set `CAMPAIGN_PREVIEW_PASSWORD` and `OPENROUTER_API_KEY` as server secrets on the `deployai` project for the intended deployment environment, then redeploy. The OpenRouter connection defaults to DeepSeek V4.1 Flash 1017. The optional server setting `FORMOSA_OPENROUTER_MODEL` selects a different OpenRouter model. Without an OpenRouter key, the app can use an existing Anthropic key or the project's Vercel AI Gateway identity. Keep all credentials in Vercel. A model runs when someone requests a label or creates a brief with AI drafting selected.

`npm test` at the repository root checks the password gate. `npm test --prefix frontend` checks the dashboard. `VITE_CAMPAIGN_VIEWER=1 npm run build --prefix frontend` builds the preview; omit the flag to build the offline app.
