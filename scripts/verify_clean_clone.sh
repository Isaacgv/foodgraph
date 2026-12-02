#!/usr/bin/env bash
# Clones the working tree into a temp dir, installs, seeds, runs the unit/API tests and (with --e2e) the browser tests.
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"; TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
git -C "$SRC" ls-files -z --cached --others --exclude-standard | (cd "$SRC" && xargs -0 -I{} cp --parents {} "$TMP")
cd "$TMP"
${PYTHON:-python3} -m venv .venv && . .venv/bin/activate
pip install -q -e '.[dev,mcp,viz]'
python -m backend.graph.seed data/store/foodgraph.rl
pytest -q
if [ "${1:-}" = "--e2e" ]; then (cd frontend && npm install --silent && npx playwright test); fi
echo "clean clone OK"
