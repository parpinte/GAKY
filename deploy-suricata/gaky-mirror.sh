#!/usr/bin/env bash
# GAKY SPAN mirror — runs ON the Ludus router. Mirrors every VLAN interface's
# traffic into a GRE tap (mirror0) whose far end is the SOC sensor (Suricata+Zeek).
# Excludes: the WAN, the SOC VLAN carrying the mirror GRE itself (10.12.50.254 =
# avoids a feedback loop), and the GHOSTS mgmt VLAN (10.12.100.254 = kept out of
# the dataset). Idempotent: `tc qdisc replace ... ingress` clears old filters each run.
#
# Interface NAMES are DERIVED BY IP, not hardcoded: the Ludus router template changed
# NIC names between generations (debian-11 enp2sN -> debian-13 ensN), so a static list
# silently mirrored nothing after a template bump. We select every uplink holding a
# 10.12.<vlan>.254 address except the SOC-carrier and GHOSTS mgmt ones.
set -uo pipefail

SURI_IP="10.12.50.17"       # SOC sensor (gretap remote)
LOCAL_IP="10.12.50.254"     # router's SOC-VLAN IP (gretap local)
# Every 10.12.x.254 VLAN uplink EXCEPT the SOC carrier (.50) and GHOSTS mgmt (.100).
MIRROR_IFACES="$(ip -o -4 addr show \
  | awk '$4 ~ /^10\.12\.[0-9]+\.254\// && $4 !~ /^10\.12\.50\.254\// && $4 !~ /^10\.12\.100\.254\// {print $2}' \
  | sort -u | tr '\n' ' ')"
[ -n "$MIRROR_IFACES" ] || { echo "ERROR: no VLAN uplinks (10.12.x.254) found to mirror"; exit 1; }
echo "mirroring interfaces: $MIRROR_IFACES"

modprobe ip_gre act_mirred cls_u32 sch_ingress 2>/dev/null || true

ip link del mirror0 2>/dev/null || true
ip link add mirror0 type gretap remote "$SURI_IP" local "$LOCAL_IP"
ip link set mirror0 up

for IF in $MIRROR_IFACES; do
  ip link show "$IF" >/dev/null 2>&1 || { echo "skip missing $IF"; continue; }
  tc qdisc replace dev "$IF" handle ffff: ingress
  tc filter add dev "$IF" parent ffff: protocol all u32 match u8 0 0 \
     action mirred egress mirror dev mirror0
  echo "mirroring $IF -> mirror0"
done
echo "mirror0 -> ${SURI_IP} applied"
