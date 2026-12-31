"""Import research-only graph labels and relationships, never private case records."""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("foundation", type=Path)
args = parser.parse_args()
graph = json.loads((args.foundation / "graphify-out/graph.json").read_text())
groups = [
    ("retention", "Retention", "#74d9af", "Churn, customer signals and response", ["1_Churn/"]),
    ("growth", "Customer growth", "#a8a0e4", "Upsell, acquisition and win-back", ["2_Upsell/", "3_New_Customers/"]),
    ("measurement", "Measurement", "#83b4dc", "Experiments, uncertainty and incremental value", ["4_Pilot_and_Measurement/", "Marketing_Measurement/"]),
    ("product", "Product & adoption", "#d4bd80", "Usable workflows and human decisions", ["User_Experience/", "How_to_Handle_Client/"]),
    ("strategy", "Business & story", "#e29d91", "Commercial judgment and clear communication", ["Hackathon_Strategy/", "Presentation_and_QA/", "Make_Report/", "People_and_Companies/", "AI_in_Business_and_PE/", "Telecom/"]),
    ("methods", "Research & methods", "#a3ba9d", "Sound analysis and reproducible work", ["Research_Method/", "Data_and_ML_Methods/", "Python/"]),
]
nodes = []
for n in graph["nodes"]:
    path, label = n.get("source_file", ""), n.get("label", "")
    if not path.startswith("Research/") or "_Archive/" in path:
        continue
    # Import concepts, not internal conclusions, personal profiles, case figures or text.
    if re.search(r"Formosa|DeployAI|judge|NT\$|\b(?:Su|Han|Mou|Bitter)\b|our |we |\d{2,}", label, re.I):
        continue
    group = next((g[0] for g in groups if any(p in path for p in g[4])), None)
    if group:
        nodes.append({"id": n["id"], "label": label, "group": group, "source": path,
                      "kind": "source" if n.get("file_type") == "document" else "concept"})
ids = {n["id"] for n in nodes}
edges = [{"source": e["source"], "target": e["target"], "relation": e.get("relation", "related_to"),
          "confidence": e.get("confidence", "INFERRED")}
         for e in graph["links"] if e["source"] in ids and e["target"] in ids]
degree = Counter(v for e in edges for v in (e["source"], e["target"]))
for n in nodes:
    n["degree"] = degree[n["id"]]
nodes.sort(key=lambda n: (-n["degree"], n["label"]))
out = Path(__file__).resolve().parents[1] / "frontend/src/data/foundation.json"
out.write_text(json.dumps({"snapshotDate": "2026-10-31", "origin": "Vibbetech Foundation / graphify",
    "description": "Research-only projection. Labels and relationships from the saved graph; no customer records or private profiles.",
    "originalNodes": len(graph["nodes"]), "originalEdges": len(graph["links"]),
    "groups": [{"id": g[0], "label": g[1], "color": g[2], "description": g[3]} for g in groups],
    "nodes": nodes, "edges": edges}, ensure_ascii=False, separators=(",", ":")) + "\n")
print(f"Imported {len(nodes)} research nodes and {len(edges)} relationships.")
