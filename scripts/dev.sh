#!/usr/bin/env bash
# Starts the API (:8100) and the UI (:5180). Ctrl+C stops both. Needs: .venv, frontend/node_modules, data/store/foodgraph.rl
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f data/store/foodgraph.rl ] || .venv/bin/python -m backend.graph.seed data/store/foodgraph.rl
.venv/bin/uvicorn backend.api:app --port "${API_PORT:-8100}" & API=$!
(cd frontend && FOODGRAPH_API="http://127.0.0.1:${API_PORT:-8100}" npx vite --port "${UI_PORT:-5180}" --strictPort) & UI=$!
trap 'kill $API $UI 2>/dev/null' EXIT INT TERM
wait
