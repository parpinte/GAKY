#!/usr/bin/env bash
# BEN-03/04/05/11: an internal admin doing legitimate maintenance on the storefront admin panel.
# On the wire (zeek.http) these GET /admin, POST /admin/ping and /admin/quote-preview requests are
# identical to the attacker's BAC / RCE / SSTI hits -- but they carry no injection payload and the
# app layer labels them benign (no gaky_vuln_class) -> benign false positives for ATK-03/04/05.
# Run on an internal admin workstation (e.g. 10.12.10.x). Logs in as a real admin, then uses the tools.
set -u
H=$(date +%H); [ "$H" -lt 8 -o "$H" -ge 18 ] && exit 0
sleep $(( RANDOM % 600 ))
BASE="https://web.gaky.eu"; J=$(mktemp)
curl -ksS -c "$J" "$BASE/login" >/dev/null
curl -ksS -b "$J" -c "$J" -d "username=admin&password=Password123!" "$BASE/login" >/dev/null
# legit admin browsing + diagnostics (benign hostnames, no shell metacharacters / templates)
curl -ksS -b "$J" "$BASE/admin" >/dev/null
for host in web.gaky.eu mail.gaky.eu files.gaky.eu 10.12.20.14; do
  curl -ksS -b "$J" -X POST --data-urlencode "host=$host" "$BASE/admin/ping" >/dev/null
  sleep $(( RANDOM % 30 ))
done
curl -ksS -b "$J" -X POST --data-urlencode "subject=Monthly quote for Nordic Oak" \
     --data-urlencode "body=Dear customer, please find your quote attached. Regards, GAKY." \
     "$BASE/admin/quote-preview" >/dev/null
# BEN-11: a benign file upload (a real PDF), same endpoint as the webshell upload
echo "%PDF-1.4 benign quote" > /tmp/quote.pdf
curl -ksS -b "$J" -F "file=@/tmp/quote.pdf" "$BASE/admin/upload" >/dev/null 2>&1
rm -f "$J" /tmp/quote.pdf
echo "$(date -u +%FT%TZ) gaky benign admin maintenance complete" >> /var/log/gaky-adminweb.log
