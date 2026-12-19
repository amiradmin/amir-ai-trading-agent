#!/usr/bin/env bash
set -euo pipefail
set +x
cd "$(dirname "$0")"
if [[ ${1:-} == --once ]]; then
  shift
  unset terminal_secret
  read -rs -p 'MT5 Terminal token (hidden, without Bearer): ' terminal_secret
  echo
  if [[ -z "$terminal_secret" || "$terminal_secret" == *[[:space:]]* ]]; then
    echo 'Enter only the Terminal token without spaces.'
    exit 1
  fi
  printf '%s' "$terminal_secret" | docker compose -f compose.yaml run --rm --no-deps -T agent python -B -c "$(cat feasibility.py)" --token-stdin "$@"
  exit 0
fi
if [[ ${1:-} == --prepare-snapshot ]]; then
  # Local source copy only. Never replace an existing script.
  if [[ -z ${MT5_SCRIPTS:-} ]]; then
    mapfile -t dirs < <(find "${WINEPREFIX:-$HOME/.mt5}/drive_c" -type d -ipath '*/MQL5/Scripts')
    if [[ ${#dirs[@]} != 1 ]]; then
      echo 'Choose the Scripts folder for your terminal using MT5_SCRIPTS or copy GoldRiskSnapshot.mq5 manually.'
      exit 1
    fi
    MT5_SCRIPTS=${dirs[0]}
  fi
  target="$MT5_SCRIPTS/GoldRiskSnapshot.mq5"
  if [[ ! -e "$target" && ! -L "$target" ]]; then
    ( set -C; cat GoldRiskSnapshot.mq5 > "$target" )
  fi
  if ! cmp -s GoldRiskSnapshot.mq5 "$target"; then
    echo 'Existing file differs. No overwrite. Compare GoldRiskSnapshot.mq5 manually.'
    exit 1
  fi
  echo 'Ready. Compile Scripts/GoldRiskSnapshot.mq5 in MetaEditor (F7). Run it once on XAUUSD_l, then within five minutes run bash check-account.sh --snapshot'
  exit 0
fi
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
