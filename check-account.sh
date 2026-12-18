#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ ${1:-} == --snapshot ]]; then
  shift
  if [[ -z ${GOLD_SNAPSHOT:-} ]]; then
    mapfile -t files < <(find "${WINEPREFIX:-$HOME/.mt5}/drive_c" -name GoldRiskSnapshot.json -type f)
    if [[ ${#files[@]} != 1 ]]; then echo 'Set GOLD_SNAPSHOT to the path of GoldRiskSnapshot.json.'; exit 1; fi
    GOLD_SNAPSHOT=${files[0]}
  fi
  docker compose -f compose.yaml exec -T agent python -B -c "$(cat feasibility.py)" --snapshot "$@" < "$GOLD_SNAPSHOT"
else
  docker compose -f compose.yaml exec -T agent python -B - "$@" < feasibility.py
fi
