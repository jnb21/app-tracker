#!/usr/bin/env bash
# Build the checked-out code and restart what changed. Run on the server after `git pull`
# (README.md, "Updating"). The API applies new migrations when it starts.
set -euo pipefail
cd "$(dirname "$0")"

test -f .env || { echo "No .env here: copy .env.example to .env and fill it in." >&2; exit 1; }

docker compose build --pull
docker compose up -d --remove-orphans
docker image prune -f >/dev/null
docker compose ps
