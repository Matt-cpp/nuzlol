#!/bin/sh
# Sauvegarde quotidienne de PostgreSQL (format custom, restaurable avec pg_restore).
# Variables : PGHOST, PGUSER, PGPASSWORD, PGDATABASE, BACKUP_KEEP_DAYS (défaut 14),
# BACKUP_INTERVAL_SECONDS (défaut 86400).
set -eu
mkdir -p /backups
while true; do
  file="/backups/nuzlol-$(date +%Y%m%d-%H%M%S).dump"
  if pg_dump --format=custom --file="$file.tmp"; then
    mv "$file.tmp" "$file"
    echo "Sauvegarde : $file ($(du -h "$file" | cut -f1))"
  else
    rm -f "$file.tmp"
    echo "Échec de la sauvegarde" >&2
  fi
  find /backups -name 'nuzlol-*.dump' -mtime +"${BACKUP_KEEP_DAYS:-14}" -delete
  sleep "${BACKUP_INTERVAL_SECONDS:-86400}"
done
