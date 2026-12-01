#!/usr/bin/env bash
# BEN-09: authorized IT/SOC asset scan. Same nmap fingerprint as the attacker's pivot scan, but from
# the SOC subnet (10.12.40.0/24) on a schedule -> a benign false positive for ATK-09.
# Run on the SOC box (10.12.40.11). Needs nmap (apt-get install -y nmap).
set -u
H=$(date +%H); [ "$H" -lt 8 -o "$H" -ge 18 ] && exit 0          # business hours only
sleep $(( RANDOM % 900 ))                                        # 0-15 min jitter off the cron grid
LOG=/var/log/gaky-itscan.log
# -sV triggers the NSE user-agent "Mozilla/5.0 (compatible; Nmap Scripting Engine; ...)" that the rule keys on
for NET in 10.12.10.0/24 10.12.20.0/24 10.12.30.0/24; do
  nmap -sV --top-ports 50 -T3 "$NET" >> "$LOG" 2>&1
  sleep $(( RANDOM % 120 ))
done
echo "$(date -u +%FT%TZ) gaky benign IT asset scan complete" >> "$LOG"
