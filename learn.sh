#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
# Isolated from the running service and its credential and history mounts.
image=$(docker compose -f compose.yaml images -q agent | head -1)
if [[ -z "$image" ]]; then
  echo 'Start the dashboard first, or use python lesson.py in the project venv.' >&2
  exit 1
fi
tty=()
if [[ -t 0 && -t 1 ]]; then tty=(-it); fi
docker run --rm --network none --read-only -w /lesson "${tty[@]}" \
  -v "$PWD/engine.py:/lesson/engine.py:ro" \
  -v "$PWD/feeds.py:/lesson/feeds.py:ro" \
  -v "$PWD/lesson.py:/lesson/lesson.py:ro" \
  "$image" python -B lesson.py "$@"
