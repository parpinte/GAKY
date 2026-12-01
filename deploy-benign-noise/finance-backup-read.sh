#!/usr/bin/env bash
# BEN-08: nightly backup / app job reading the config + a backup table over MySQL. Zeek decodes the
# same SELECT shape as the attacker's credential theft (ATK-08), but the source is the app host
# (10.12.20.13), not an external client -> benign false positive.
# Run on the web/app box (10.12.20.13). Uses the app's own DB creds from config.py (gaky/gakypass).
set -u
sleep $(( RANDOM % 600 ))
DBH=127.0.0.1; U=gaky; P=gakypass
mysql -h "$DBH" -u "$U" -p"$P" --ssl=DISABLED gaky -e "
  SELECT COUNT(*) FROM app_config;
  SELECT setting_key FROM app_config LIMIT 20;
  SELECT COUNT(*) FROM orders;
" >> /var/log/gaky-backup.log 2>&1
# a real mysqldump of non-sensitive tables (backup job)
mysqldump -h "$DBH" -u "$U" -p"$P" --ssl=DISABLED gaky orders products 2>/dev/null | wc -c \
  >> /var/log/gaky-backup.log
echo "$(date -u +%FT%TZ) gaky benign nightly backup read complete" >> /var/log/gaky-backup.log
