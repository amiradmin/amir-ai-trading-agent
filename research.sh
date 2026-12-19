#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
root="${WINEPREFIX:-$HOME/.mt5}/drive_c"
if [[ ${1:-} == --prepare ]]; then
  mapfile -t dirs < <(find "$root" -type d -ipath '*/MQL5/Scripts')
  if [[ ${#dirs[@]} != 1 ]]; then echo 'Copy GoldResearch.mq5 to the correct MQL5/Scripts folder manually.'; exit 1; fi
  target="${dirs[0]}/GoldResearch.mq5"
  if [[ ! -e "$target" && ! -L "$target" ]]; then ( set -C; cat GoldResearch.mq5 > "$target" ); fi
  cmp -s GoldResearch.mq5 "$target" || { echo 'Existing script differs. Compare manually.'; exit 1; }
  echo 'Compile GoldResearch.mq5 with F7. Run once on XAUUSD_l and check Experts for Saved.'
  exit
fi
if [[ -z ${GOLD_CSV:-} ]]; then
  mapfile -t files < <(find "$root" -type f -ipath '*/MQL5/Files/GoldResearch.csv')
  if [[ ${#files[@]} != 1 ]]; then echo 'Export history first or set GOLD_CSV to the full file path.'; exit 1; fi
  GOLD_CSV=${files[0]}
fi
[[ -s "$GOLD_CSV" ]] || { echo 'Missing export.'; exit 1; }
v=.venv/research
[[ -x $v/bin/python ]] || python3 -m venv "$v"
py="$v/bin/python"
if [[ ! -f $v/.trees-v1 ]]; then
  "$py" -m pip install numpy==2.3.5 scikit-learn==1.8.0 xgboost-cpu==3.1.3 lightgbm==4.6.0
  touch "$v/.trees-v1"
fi
if [[ " $* " != *" --models "* || " $* " == *" lstm "* || " $* " == *" transformer "* ]]; then
  "$py" -c 'import torch' 2>/dev/null || "$py" -m pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cpu
fi
"$py" research.py "$GOLD_CSV" "$@"
