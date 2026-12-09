#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -f .env ]]; then cp .env.example .env; fi
if [[ ! -x .venv/bin/python ]]; then python3 -m venv .venv; fi
if [[ ! -x .venv/bin/uvicorn ]]; then .venv/bin/pip install -r requirements.txt; fi
if [[ ! -d frontend/node_modules ]]; then npm install --prefix frontend; fi
trap 'kill 0 2>/dev/null || true' EXIT INT TERM
.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000 &
npm --prefix frontend run dev
