#!/usr/bin/env bash
# Clones the working tree into a temp dir, installs, seeds, runs the unit/API tests and (with --e2e) the browser tests.
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"; TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
# the working tree as it is now: tracked and new files, skipping tracked files deleted locally (for example an old build in backend/web)
git -C "$SRC" ls-files -z --cached --others --exclude-standard | (cd "$SRC" && while IFS= read -r -d '' f; do [ -e "$f" ] && cp --parents "$f" "$TMP"; done; true)
cd "$TMP"
${PYTHON:-python3} -m venv .venv && . .venv/bin/activate
pip install -q -e '.[dev,mcp,viz]'
python -m backend.graph.seed data/store/foodgraph.rl
pytest -q
# one command, Python only: the app and the API on one port
foodgraph --port 8399 >/dev/null 2>&1 & SRV=$!
for _ in $(seq 1 40); do curl -sf localhost:8399/api/health >/dev/null && break; sleep 0.5; done
curl -sf localhost:8399/ | grep -q '<div id="root">' && curl -sf localhost:8399/api/v1/stats >/dev/null; kill $SRV
echo "foodgraph one-command start OK"
if [ "${1:-}" = "--e2e" ]; then (cd frontend && npm install --silent && npx playwright test); fi
echo "clean clone OK"
