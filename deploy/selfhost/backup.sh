#!/bin/sh
# Back up PictoHarbor to BACKUP_TARGET (the Synology share):
#   db/pictoharbor-YYYY-MM-DD.dump    PostgreSQL, one file per night, kept 30 days
#   photos/current/                   an exact copy of the photo bucket
#   photos/deleted/YYYY-MM-DD/        files removed or replaced that night, kept 30 days
# This is a one-way copy from the PC to the NAS; nothing on the NAS is ever read back automatically.
# --daily: run every night at BACKUP_HOUR (default 3 a.m., server time). Without it: run once now.
set -eu

KEEP_DAYS="${BACKUP_KEEP_DAYS:-30}"
TARGET="${BACKUP_TARGET:-/backup}"

# rclone reads its Garage connection from these variables. It only reads from Garage.
export RCLONE_CONFIG_GARAGE_TYPE=s3
export RCLONE_CONFIG_GARAGE_PROVIDER=Other
export RCLONE_CONFIG_GARAGE_ENDPOINT="${S3_ENDPOINT_URL}"
export RCLONE_CONFIG_GARAGE_REGION="${AWS_REGION}"
export RCLONE_CONFIG_GARAGE_ACCESS_KEY_ID="${AWS_ACCESS_KEY_ID}"
export RCLONE_CONFIG_GARAGE_SECRET_ACCESS_KEY="${AWS_SECRET_ACCESS_KEY}"
export RCLONE_CONFIG_GARAGE_FORCE_PATH_STYLE=true

run_backup() {
  day=$(date +%F)
  mkdir -p "$TARGET/db" "$TARGET/photos/current" "$TARGET/photos/deleted"
  echo "$(date) backup started"
  PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -h db -U pictoharbor -Fc pictoharbor > "$TARGET/db/pictoharbor-$day.dump.tmp"
  mv "$TARGET/db/pictoharbor-$day.dump.tmp" "$TARGET/db/pictoharbor-$day.dump"
  rclone sync "garage:${S3_BUCKET}" "$TARGET/photos/current" --backup-dir "$TARGET/photos/deleted/$day" --checksum
  find "$TARGET/db" -name 'pictoharbor-*.dump' -mtime +"$KEEP_DAYS" -delete
  find "$TARGET/photos/deleted" -mindepth 1 -maxdepth 1 -type d -mtime +"$KEEP_DAYS" -exec rm -rf {} +
  echo "$(date) backup finished"
}

if [ "${1:-}" != "--daily" ]; then
  run_backup
  exit 0
fi

hour="${BACKUP_HOUR:-3}"
while true; do
  # Seconds until the next BACKUP_HOUR:00 in the container's time zone (TZ in .env).
  h=$(date +%H | sed 's/^0//'); m=$(date +%M | sed 's/^0//'); s=$(date +%S | sed 's/^0//')
  now=$(( h * 3600 + m * 60 + s ))
  wait=$(( (hour * 3600 - now + 86400) % 86400 ))
  [ "$wait" -eq 0 ] && wait=86400
  sleep "$wait"
  run_backup || echo "$(date) backup FAILED; will try again tomorrow"
done
