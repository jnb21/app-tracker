#!/usr/bin/env bash
# Dump the database and upload it to S3. Run nightly by cron (README.md, "Backups"):
#   BACKUP_BUCKET=<bucket name> ./backup.sh
# The server's IAM role may only add files under daily/ (not list, read or delete them); bucket
# versioning keeps anything overwritten, and a lifecycle rule removes backups after 30 days.
set -euo pipefail
cd "$(dirname "$0")"
bucket="${BACKUP_BUCKET:?set BACKUP_BUCKET}"

file="$(mktemp /tmp/apptracker-XXXXXX.dump)"
trap 'rm -f "$file"' EXIT

# Custom format (-Fc): compressed, restored with pg_restore.
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$file"
if [ ! -s "$file" ]; then
  echo "backup failed: empty dump" >&2
  exit 1
fi

name="daily/apptracker-$(date -u +%Y-%m-%dT%H%M%SZ).dump"
aws s3 cp "$file" "s3://$bucket/$name" --only-show-errors
echo "backed up $(du -h "$file" | cut -f1) to s3://$bucket/$name"
