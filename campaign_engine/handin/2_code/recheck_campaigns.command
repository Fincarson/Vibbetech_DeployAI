#!/bin/bash
# Formosa campaign engine: rechecks every campaign pack whose messages you edited. Double-click to run.
cd "$(dirname "$0")" || exit 2
if [ ! -x ".venv/bin/python" ]; then
    echo "Run the install steps in README.md first (section Install and run)."
    read -r -p "Press Enter to close this window."
    exit 2
fi
".venv/bin/python" run.py recheck-campaigns
code=$?
packs=$(".venv/bin/python" -c 'from formosa.paths import Paths; print(Paths.resolve().campaign_packs_dir)')
if [ -d "$packs" ]; then open "$packs"; fi
read -r -p "Press Enter to close this window."
exit $code
