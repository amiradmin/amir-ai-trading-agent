#!/usr/bin/env bash
# Sourced by the launchers. Never print or export the credential.
set +x
token_dir="${HOME:?}/.amir-ai-trading-agent"
token_path="$token_dir/terminal.token"

check_token_dir() {
  [[ -d "$token_dir" && ! -L "$token_dir" && -O "$token_dir" && $(stat -c %a "$token_dir") == 700 ]] ||
    { echo "Expected a private, user-owned directory (700) at $token_dir" >&2; return 1; }
}

validate_token() {
  [[ -n "$terminal_secret" && "$terminal_secret" != *[[:space:][:cntrl:]]* ]] ||
    { echo 'Expected the Terminal token alone without spaces or Bearer.' >&2; return 1; }
}

prompt_token() {
  unset terminal_secret
  IFS= read -rs -p 'MT5 Terminal token (hidden, without Bearer): ' terminal_secret
  echo >&2
  validate_token
}

load_terminal_token() {
  unset terminal_secret
  if [[ -e "$token_dir" || -L "$token_dir" ]]; then check_token_dir; fi
  if [[ ! -e "$token_path" && ! -L "$token_path" ]]; then
    prompt_token
    return
  fi
  [[ -f "$token_path" && ! -L "$token_path" && -O "$token_path" && $(stat -c '%a:%h' "$token_path") == 600:1 ]] ||
    { echo 'Unsafe Terminal token file. Expected a private regular file (600).' >&2; return 1; }
  terminal_secret=$(<"$token_path")
  validate_token
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
  set -euo pipefail
  umask 077
  case "${1:-}" in
    save)
      if [[ ! -e "$token_dir" ]]; then mkdir -m700 -- "$token_dir"; fi
      check_token_dir
      prompt_token
      tmp=$(mktemp "$token_dir/.terminal.XXXXXXXX")
      trap 'rm -f -- "$tmp"' EXIT
      printf '%s' "$terminal_secret" > "$tmp"
      unset terminal_secret
      mv -fT -- "$tmp" "$token_path"
      echo 'Saved Terminal token for future launches. Restart any live dashboard to use it.'
      ;;
    forget)
      if [[ -e "$token_dir" || -L "$token_dir" ]]; then
        check_token_dir
        rm -f -- "$token_path"
      fi
      echo 'Saved token removed. A running dashboard retains its runtime copy until switched to demo.'
      ;;
    *) echo 'Usage: bash mt5-token.sh save | forget' >&2; exit 2 ;;
  esac
fi
