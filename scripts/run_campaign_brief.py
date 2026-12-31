"""Run a local dashboard brief in a separate, offline Python process."""
import contextlib
import datetime as dt
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path


def main():
    job, data, ai, packs = map(Path, sys.argv[1:])
    code = Path(__file__).resolve().parents[1] / "campaign_engine/handin/2_code"
    sys.path.insert(0, str(code))
    for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[key] = "1"
    os.environ["MPLBACKEND"] = "Agg"
    os.environ["MPLCONFIGDIR"] = str(job / "matplotlib")
    with (job / "engine.log").open("w", encoding="utf-8") as log, contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        try:
            from formosa.core.offline import block_network
            from formosa.engine import brief, service
            from formosa.paths import Paths
            from export_proposals import proposal

            values = json.loads((job / "brief.json").read_text())
            with block_network(), tempfile.TemporaryDirectory(dir=job, prefix="scratch_") as scratch:
                tempfile.tempdir = scratch
                paths = Paths.resolve(data_dir=data, ai_dir=ai)
                file = service.write_template(job / "brief.xlsx", paths=paths)
                from openpyxl import load_workbook
                wb = load_workbook(file)
                for row in wb[brief.SHEET].iter_rows():
                    if row[0].value in values:
                        row[1].value = values[row[0].value]
                        row[1].data_type = "s"
                wb.save(file)
                wb.close()
                outcome = service.brief_to_pack(file, out_dir=packs, paths=paths)
            folder = packs / Path(outcome.folder).name
            result = {"status": outcome.status, "verdict": outcome.verdict, "message": outcome.message,
                      "questions": outcome.questions, "needsLiveRun": outcome.needs_live_run,
                      "files": [str(folder / name) for name in outcome.files]}
            if outcome.verdict == "pass":
                result["preview"] = outcome.copy_preview
                with sqlite3.connect((packs / ".portfolio.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
                    payload = db.execute("SELECT payload FROM reservations WHERE id = ?", (outcome.brief_id,)).fetchone()[0]
                result["proposals"] = {"schemaVersion": 1, "kind": "campaign-proposals",
                    "generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
                    "campaigns": [proposal(json.loads(payload)["summary"])]}
        except Exception:
            import traceback
            traceback.print_exc()
            result = {"error": "The engine could not complete this brief. Check the brief, case inputs and engine.log in the private jobs folder."}
        (job / "result.json").write_text(json.dumps(result, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
