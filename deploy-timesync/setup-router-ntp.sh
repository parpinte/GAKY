#!/usr/bin/env bash
# setup-router-ntp.sh — make the Ludus router a reliable NTP server for the whole range.
#
# Run ON the router (GK-router). The router has WAN egress, so chrony disciplines it to upstream
# public NTP (true UTC) AND serves the range subnet, giving every VLAN one authoritative clock.
# Every Windows box then pins its w32time to it via roles/gaky.ludus_timesync. Linux guests
# already hold true UTC from the host kvm-clock, so they need nothing.
#
# This is the durable fix for the "Windows telemetry is ~1h ahead" problem: the PDC emulator was
# free-running with no NTP source and drifted an hour, and every domain member inherited it.
#
# NON-PERSISTENT across a full router re-provision: `ludus range deploy -t router` rebuilds the
# router and removes chrony — re-run this afterwards. (It survives ordinary reboots: chrony is a
# normal systemd service.) Idempotent — safe to run repeatedly.
#
# Usage:   sudo bash setup-router-ntp.sh [SUBNET]
#   SUBNET  range CIDR allowed to query NTP (default 10.12.0.0/16)
set -uo pipefail

SUBNET="${1:-10.12.0.0/16}"
export DEBIAN_FRONTEND=noninteractive

echo "[timesync] installing chrony"
apt-get update -qq
apt-get install -y -qq chrony

CONF=/etc/chrony/chrony.conf
if ! grep -q "allow ${SUBNET}" "$CONF" 2>/dev/null; then
  echo "[timesync] configuring chrony to serve ${SUBNET}"
  {
    echo ""
    echo "# --- GAKY range NTP server (added by deploy-timesync/setup-router-ntp.sh) ---"
    echo "allow ${SUBNET}"      # answer NTP queries from the range
    echo "local stratum 8"      # keep serving (from the kvm-disciplined local clock) if upstream blips
  } >> "$CONF"
fi

systemctl enable chrony >/dev/null 2>&1 || true
systemctl restart chrony
sleep 3

echo "[timesync] chronyc tracking:"
chronyc tracking 2>/dev/null | grep -Ei 'Reference ID|Stratum|System time|Last offset' || echo "  (tracking not ready yet)"
echo "[timesync] listening on udp/123:"
ss -ulnp 2>/dev/null | grep ':123' || echo "  WARN: nothing listening on 123 — check chrony started"
echo "[timesync] done."
