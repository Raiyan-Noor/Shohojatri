#!/bin/sh
# Dumps the database to ~/backups and keeps 14 days. cron runs it nightly (setup.sh).
# These files sit on the Droplet's own disk: the weekly Droplet backups copy them off-machine.
# Restore: docs/DEPLOY.md, "Backups".
set -eu
cd "$(dirname "$0")"

DIR="$HOME/backups"
mkdir -p "$DIR"
FILE="$DIR/shohojatri-$(date -u +%Y%m%dT%H%MZ).dump"

# Written to .tmp first, so a failed dump never looks like a good one.
docker compose -f compose.yml exec -T db pg_dump -U shohojatri -d shohojatri -Fc > "$FILE.tmp"
mv "$FILE.tmp" "$FILE"
find "$DIR" -name 'shohojatri-*.dump' -mtime +14 -delete
echo "$(date -u +%FT%TZ) backed up $(du -h "$FILE" | cut -f1) to $FILE"
