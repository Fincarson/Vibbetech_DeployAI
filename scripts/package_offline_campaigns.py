"""Package the offline app using an explicit source allowlist."""
import argparse
import zipfile
from pathlib import Path

EXCLUDED = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache", "rerun_outputs", "campaign_packs", "pilot_readouts"}


def tree(root, target):
    for file in sorted(root.rglob("*")):
        rel = file.relative_to(root)
        if not file.is_file() or file.is_symlink() or any(p in EXCLUDED for p in rel.parts):
            continue
        if file.name.startswith((".env", "~$", ".portfolio", "secrets")) or file.suffix in (".pyc", ".db", ".sqlite3", ".key", ".pem") or file.name == ".DS_Store":
            continue
        yield file, target / rel


def app_files(repo, engine):
    yield from tree(repo / "frontend/dist", Path("frontend/dist"))
    names = ("open_dashboard.py", "analysis_bridge.py", "dashboard_notes.py", "run.py", "campaign_bridge.py", "case_paths.py", "Open_Dashboard.command", "Open_Dashboard.bat",
             "run_notebook.py", "formosa_notes.py", "Formosa_Telecom_Analysis_v7.ipynb", "requirements-notebook.txt",
             "scripts/run_campaign_brief.py", "docs/COMBINED_APP.md")
    for name in names:
        yield repo / name, Path(name)
    yield repo / "docs/COMBINED_APP.md", Path("README.md")
    code, target = engine / "handin/2_code", Path("campaign_engine/handin/2_code")
    for name in ("formosa", "prompts", "briefs", "tests/fixtures/campaign_drafts"):
        yield from tree(code / name, target / name)
    for name in ("run.py", "export_proposals.py", "requirements.txt", "README.md", "data/raw_checksums.csv", "make_campaigns.bat", "make_campaigns.command", "recheck_campaigns.bat", "recheck_campaigns.command"):
        yield code / name, target / name
    yield repo / "campaign_engine/handin/2_code/Data/brand_guidelines.md", target / "Data/brand_guidelines.md"


def main():
    repo = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, default=repo / "campaign_engine")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not (repo / "frontend/dist/index.html").is_file() or not (args.engine / "handin/2_code/export_proposals.py").is_file():
        parser.error("Build the frontend and supply the repaired engine source first.")
    args.out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.out / "Vibbetech-Combined-App.zip", "x", zipfile.ZIP_DEFLATED) as archive:
        for file, rel in app_files(repo, args.engine):
            archive.write(file, (Path("Vibbetech-App") / rel).as_posix())
    print("Created the combined app. Private inputs and generated state are excluded.")


if __name__ == "__main__":
    main()
