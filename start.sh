#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then python3 -m venv .venv; fi
if ! cmp -s requirements.txt .venv/installed; then
  .venv/bin/python -m pip install -r requirements.txt
  cp requirements.txt .venv/installed
fi
if [ "${FEED:-demo}" = file ] && [ -z "${GOLD_FILE:-}" ]; then
  mapfile -t feeds < <(find "${WINEPREFIX:-$HOME/.mt5}/drive_c" -name 'GoldFeed_XAUUSD_l.csv' -type f)
  if [ "${#feeds[@]}" != 1 ]; then echo 'Set GOLD_FILE to the path of your exported CSV.'; exit 1; fi
  export GOLD_FILE="${feeds[0]}"
fi
exec .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 5186
