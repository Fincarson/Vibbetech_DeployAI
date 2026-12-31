# Research atlas

Research & decisions extends the existing Formosa visual system with a searchable SVG knowledge map, a folder-based research tree, a source inspector and a team reading sheet with a Markdown download.

The atlas imports a research-only projection of Foundation's saved 31 October graph. It includes source filenames, concept labels and documented/inferred relationships. It excludes case records, raw documents and private profile folders. The graph is an index, not validated evidence, and can contain outdated or disputed concepts. Open the named original source before citing a claim.

```sh
python3 scripts/import_foundation.py "/path/to/Vibbetech_Foundation"
```

The importer writes `frontend/src/data/foundation.json`. It does not modify Foundation's graph. Search matches labels and source paths. Topic filters apply to map and tree. Selection reveals the source and connections. Inferred links are identified separately. The reading sheet is maintained in `frontend/src/data/reading.ts`.

If you have a local link at `work/foundation`, pass that path to the importer. For the notebook and dashboard pipeline, use the [case data setup](NOTEBOOK.md) to read the organizer's separate exports.

Design work followed Foundation's `SkillsMD/impeccable/SKILL.md`, Operate/Read guidance and craft floor. The launcher was not executable in this checkout, so existing DESIGN.md and implementation context were read directly under the skill's fallback. Off-white and charcoal surfaces use restrained green accents, square panels and larger self-hosted DM Sans typography. Technical source details remain available through the inspector, with reduced-motion behavior preserved.
