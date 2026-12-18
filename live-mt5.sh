#!/usr/bin/env bash
set -euo pipefail
set +x
cd "$(dirname "$0")"
umask 077
dir="${XDG_RUNTIME_DIR:-/dev/shm}/amir-gold-$UID"
if [[ ! -e "$dir" ]]; then mkdir -m700 "$dir"; fi
[[ -d "$dir" && -O "$dir" && ! -L "$dir" && $(stat -c %a "$dir") == 700 ]] || exit 1
if [[ ${1:-} == demo ]]; then
  FEED=demo docker compose up -d --force-recreate agent
  rm -f "$dir"/terminal.*
  exit 0
fi
export MT5_SECRET_PATH
MT5_SECRET_PATH=$(mktemp "$dir/terminal.XXXXXXXX")
trap 'rm -f "$MT5_SECRET_PATH"' EXIT
unset terminal_secret
read -rs -p 'New Terminal token (hidden, without Bearer): ' terminal_secret
echo
[[ -n "$terminal_secret" && "$terminal_secret" != *[[:space:]]* ]] || exit 1
printf '%s' "$terminal_secret" > "$MT5_SECRET_PATH"
unset terminal_secret
dc=(docker compose -f compose.yaml -f compose.mt5.yaml)
"${dc[@]}" build agent
echo 'Checking history before changing the running dashboard...'
"${dc[@]}" run --rm --no-deps -T agent python mt5_history.py
"${dc[@]}" up -d --no-build --force-recreate agent
trap - EXIT
for old in "$dir"/terminal.*; do [[ "$old" == "$MT5_SECRET_PATH" ]] || rm -f "$old"; done
echo 'Checking dashboard...'
for i in {1..35}; do
  if "${dc[@]}" exec -T agent python -c 'import json,urllib.request
s=json.load(urllib.request.urlopen("http://127.0.0.1:5186/state", timeout=2))
assert s.get("mode")=="mcp" and s.get("rows")
print("MCP connected • http://localhost:5186 • Last closed M5",s["rows"][0]["close"])' 2>/dev/null; then exit 0; fi
  sleep 1
done
echo 'Dashboard has not confirmed MCP. Check its status or run bash live-mt5.sh demo.'
exit 1
