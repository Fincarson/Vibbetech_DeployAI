# Support-note sentiment

The optional sentiment job reads `clean/support_tickets.csv` from a completed [dashboard pipeline run](PIPELINE.md). It keeps note-level results local and writes a separate aggregate workspace for Vivian to inspect in Customer signals. It uses two downloadable English models and runs inference on CPU.

- [CardiffNLP RoBERTa](https://huggingface.co/cardiffnlp/twitter-roberta-base-sentiment-latest) is a three-class baseline trained on English tweets. The model is CC BY 4.0. This project uses the [quantized ONNX export](https://huggingface.co/Xenova/twitter-roberta-base-sentiment-latest/tree/f3ec4d0/onnx).
- [ModernBERT zero-shot](https://huggingface.co/MoritzLaurer/ModernBERT-base-zeroshot-v2.0) checks three written hypotheses adapted to support notes. The model is Apache 2.0. This project uses the [quantized ONNX export](https://huggingface.co/MoritzLaurer/ModernBERT-base-zeroshot-v2.0/tree/d421c45/onnx).

## Run

Run from the repository root with Python 3.12. Install the optional dependencies in a local virtual environment. The model downloads are about 280 MB combined.

```sh
python3.12 -m venv work/sentiment-venv
source work/sentiment-venv/bin/activate
python -m pip install -r requirements-sentiment.txt

download_export() {
  model_url="$1"
  model_dir="work/models/$2"
  mkdir -p "$model_dir/onnx"
  for file in config.json tokenizer.json onnx/model_quantized.onnx; do
    curl --fail --location "$model_url/$file" --output "$model_dir/$file" || return 1
  done
}

download_export https://huggingface.co/Xenova/twitter-roberta-base-sentiment-latest/resolve/f3ec4d0 cardiff-sentiment-f3ec4d0
download_export https://huggingface.co/MoritzLaurer/ModernBERT-base-zeroshot-v2.0/resolve/d421c45 modernbert-sentiment-d421c45
```

Then clean the original case exports and run local inference:

```sh
python run.py --data "/path/to/Case pack/Data"
python run_sentiment.py
```

When cleaning into a different folder, pass that folder with `--run-dir`. Use a separate `--output` for sentiment. The model files are checked against pinned SHA-256 hashes. The job scores each distinct nonempty note once and counts each cleaned ticket once. Inference uses local files and disables runtime telemetry. The pipeline's separate DeepSeek stage and the judges' saved-output replay follow the [notebook guide](NOTEBOOK.md).

1. In the dashboard, open **Connectors → Open analysis files** and select `Output/formosa-sentiment/workspace.json`.
2. Go to **Customer signals**. The summary shows how many notes the models classified and how many need review. Expand the month and category tables to explore the distribution.
3. Review `sentiment_review_queue.csv` locally for blank, ambiguous and low-scoring notes. `AI_Output/sentiment/sentiment_predictions.csv` records both model suggestions and scores per ticket. A missing date removes the note from monthly counts and preserves it in the totals and category counts.

## How to establish accuracy

Create a private, reproducible sample with distinct note texts across support categories. The sample omits model predictions so reviewers can label it blind.

```sh
python run_sentiment.py --prepare-review 20 --output work/sentiment-validation
# Fill review_label in the private sample, then run:
python run_sentiment.py --labels work/sentiment-validation/review_sample.csv
```

Label the customer's experience as `negative` for a stated complaint or adverse service experience, `neutral` for routine requests or status, `positive` for explicit satisfaction, and `unknown` for mixed or insufficient evidence. Reviewers should label a fresh sample independently and reconcile differences before scoring it. The script checks the ticket ID and note hash so edited text cannot silently inherit an old label.

A label is assigned when at least one model clears the 0.80 score cutoff and the accepted models agree. Competing contextual hypotheses also trigger review when the second contextual score reaches 0.65. Blank and overlong notes stay unknown. The scores are uncalibrated model signals.

`sentiment_evaluation.json` reports coverage, agreement among scored notes, and precision and recall by label. Recall treats abstentions on a labeled class as misses. Macro F1 requires examples of all three polarities. Evaluate thresholds on a separate calibration sample before quoting results on a held-out, human-reviewed sample. Support-note counts describe the notes people logged. Keep sentiment separate from cancellation intent, complaint resolution, and customer eligibility for outreach.

## First case run

The models classified 4,817 of 8,000 cleaned notes. They assigned 1,204 negative, 3,590 neutral and 23 positive labels. The remaining 3,183 went to review, including 120 blank notes.

A separate 40-note spot check used assistant labels written before inspecting the predictions. The models agreed on 15 of the 20 notes they classified and identified 2 of 18 notes marked negative in that sample. The spot check had no positive examples. Treat these findings as exploratory until a human-reviewed sample establishes accuracy and recall.
