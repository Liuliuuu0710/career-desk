#!/bin/zsh
set -eu
cd "${0:A:h}"
umask 077
data="${CAREER_DATA:-$PWD/data}"
mkdir -p "$data"
if [[ ! -x "$data/reader" || read.swift -nt "$data/reader" ]]; then
  swiftc read.swift -o "$data/reader"
fi
python3 server.py &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
for i in {1..40}; do
  if curl -fsS "http://127.0.0.1:${CAREER_PORT:-8765}/" >/dev/null 2>&1; then
    open "http://127.0.0.1:${CAREER_PORT:-8765}/"
    break
  fi
  sleep .2
done
wait "$pid"
