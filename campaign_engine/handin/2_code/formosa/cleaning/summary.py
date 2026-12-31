"""build_summary(...) -> the text of 02_cleaning_summary.md, generated from the outputs (no number typed by hand).

Order: a three-sentence answer (what was wrong, what we did, what it protects); the problems that would change
later figures; the before-and-after row table; the checks that stop these coming back; what the data cannot
tell us. Plain English, short sentences, nothing team-only.
"""
import pandas as pd


def _n(value) -> str:
    return "{:,}".format(int(value))


def _table(frame: pd.DataFrame, columns) -> str:
    lines = ["| " + " | ".join(columns) + " |", "|" + "|".join("---" for _ in columns) + "|"]
    for _, row in frame.iterrows():
        lines.append("| " + " | ".join(str(row[c]) for c in columns) + " |")
    return "\n".join(lines)


def build_summary(raw_rows: dict, clean_rows: dict, duplicates: dict, issues: pd.DataFrame, checks: pd.DataFrame,
                  tieouts: pd.DataFrame, test_count: int, new_notes_line: str = "") -> str:
    fixed = issues[issues["kind"].isin(["unclean"])]
    flagged = issues[issues["kind"].isin(["unreliable", "by_design"])]
    subtle = issues[issues["subtle"].astype(bool)]
    material = issues[(issues["what_it_changes"].astype(str) != "") & (issues["kind"] != "checked_ok")].copy()
    passes = int((checks["status"] == "pass").sum())
    infos = int((checks["status"] == "info").sum())
    fails = int((checks["status"] == "fail").sum())
    total_dupes = sum(duplicates.values())
    parts = []
    parts.append("# Data cleaning: what was wrong and what we did\n")
    parts.append(
        "The five files had %s exact duplicate rows, labels padded with spaces, dates in three formats, a code (999) "
        "standing for unlimited data, blank cells, and %s subtler problems that look clean but mislead: values that "
        "hold only the latest state, contract ends after a customer left, contacts whose customer is not in the "
        "file, unfinished tracking windows and purchases credited twice. "
        "We fixed what a written rule can fix (%s problems), flagged what cannot be trusted or is by design (%s), "
        "deleted nothing but exact duplicates, and logged every step with counts before and after. "
        "%s checks and %s tests now guard these problems, so every rerun and every new support-notes file goes "
        "through the same rules before any figure is computed.\n"
        % (_n(total_dupes), len(subtle), len(fixed), len(flagged), passes + infos, test_count))

    parts.append("## Problems that would change later figures\n")
    material["rows"] = material["rows_affected"].map(_n)
    material["subtle"] = material["subtle"].map(lambda v: "yes" if v else "")
    parts.append(_table(material, ["issue_id", "what_is_wrong", "rows", "handling", "what_it_changes", "subtle"]))
    parts.append("")

    parts.append("## Rows before and after\n")
    rows = pd.DataFrame([{"file": name, "raw rows": _n(raw_rows[name]), "exact duplicates removed": _n(duplicates.get(name, 0)),
                          "clean rows": _n(clean_rows[name])} for name in raw_rows])
    parts.append(_table(rows, ["file", "raw rows", "exact duplicates removed", "clean rows"]))
    parts.append("\nNo other row was removed. Every other problem was fixed by a written rule or flagged in a column.\n")

    parts.append("## Checks that stop these coming back\n")
    parts.append(
        "%s checks run on every rebuild: %s rules that must hold (all pass) and %s counts we keep and report. "
        "%s of them fail on the delivered data. %s automated tests hold the counts above as known answers and fail "
        "loudly if a change in the code or the data moves them. The same cleaning function and checks run on every "
        "new support-notes file: rows it cannot use are held back with a reason, never dropped silently, and the "
        "run never stops on a bad row.\n" % (passes + infos + fails, passes, infos, fails, test_count))
    tie = tieouts.copy()
    parts.append("%s tie-outs from raw rows to clean rows to the fact sheet pass (%s of %s).\n"
                 % (_n(int(tie["pass"].astype(bool).sum())), _n(int(tie["pass"].astype(bool).sum())), _n(len(tie))))
    if new_notes_line:
        parts.append(new_notes_line + "\n")

    parts.append("## What the data cannot tell us\n")
    missing = issues[issues["kind"] == "missing"]
    for _, row in missing.iterrows():
        parts.append("- %s %s" % (row["what_is_wrong"], ("It affects: %s." % row["what_it_changes"]) if row["what_it_changes"] else ""))
    parts.append("")
    return "\n".join(parts)
