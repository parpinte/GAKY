#!/usr/bin/env bash
# BEN-06: a developer box pulling a build/deploy script from the internal Gitea over HTTP. Zeek sees
# "host fetched a .sh/.py over HTTP" -- the same ingress-tool-transfer shape as the implant pull
# (ATK-06) -- but the destination is internal Gitea, not the attacker VLAN -> benign false positive.
# Run on a dev box (10.12.30.x). Point GITEA at your internal git host.
set -u
H=$(date +%H); [ "$H" -lt 8 -o "$H" -ge 18 ] && exit 0
sleep $(( RANDOM % 1200 ))
GITEA="http://gitea.gaky.eu"      # internal; adjust to your host/IP (10.12.x) if DNS differs
TMP=$(mktemp -d)
for f in deploy/build.sh scripts/release.py tools/setup.sh deploy/install.sh; do
  curl -fsS "$GITEA/gaky/ops/raw/branch/main/$f" -o "$TMP/$(basename "$f")" 2>/dev/null
  sleep $(( RANDOM % 60 ))
done
ls -l "$TMP" >> /var/log/gaky-devpull.log 2>&1
rm -rf "$TMP"
echo "$(date -u +%FT%TZ) gaky benign dev build-script fetch complete" >> /var/log/gaky-devpull.log
