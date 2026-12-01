#!/usr/bin/env bash
# ============================================================================
# GAKY Suricata SPAN mirror — RUNS ON THE LUDUS ROUTER (GK-router, 10.12.99.254).
#
# The router routes all inter-VLAN traffic, so we mirror every VLAN interface's
# packets into a GRE tap tunnel (mirror0) whose far end is the Suricata box.
# Suricata sniffs its own mirror0 interface. This is the ACTUAL mirror method in
# use (the Proxmox host-side `tc mirred` snippet in range-config.yml was never used).
#
# NON-persistent by nature (tc + gretap are wiped on reboot) → install the
# companion systemd unit (suricata-mirror.service) so it re-applies at every boot.
# Idempotent: safe to run repeatedly.
# ============================================================================
set -uo pipefail

SURI_IP="${SURI_IP:-10.12.50.17}"      # Suricata/NSM sensor box (gretap remote)
LOCAL_IP="${LOCAL_IP:-10.12.50.254}"   # this router's SOC-VLAN IP (gretap local)
# VLAN interfaces to mirror. Exclude: ens18 (WAN/NAT), enp2s1 (SOC VLAN 50 = the
# sensor's own segment, mirroring it would loop the gretap), enp2s7 (VLAN 100 =
# GHOSTS mgmt/C2 channel, deliberately kept out of the capture). Covers AD(10),
# attacker(99), 80, DEV(60), 30, HR/40, DMZ(20), 70, MFG(110), Mobilia(120).
MIRROR_IFACES="${MIRROR_IFACES:-ens19 ens20 ens21 ens22 ens23 enp2s2 enp2s3 enp2s4 enp2s5 enp2s6}"

modprobe ip_gre act_mirred cls_u32 sch_ingress 2>/dev/null || true

# (Re)create the GRE tap tunnel to Suricata
ip link del mirror0 2>/dev/null || true
ip link add mirror0 type gretap remote "$SURI_IP" local "$LOCAL_IP"
ip link set mirror0 up

# Mirror each VLAN interface's ingress into mirror0 (idempotent via qdisc replace)
for IF in $MIRROR_IFACES; do
  ip link show "$IF" >/dev/null 2>&1 || { echo "skip missing $IF"; continue; }
  tc qdisc replace dev "$IF" handle ffff: ingress
  tc filter add dev "$IF" parent ffff: protocol all u32 match u8 0 0 \
     action mirred egress mirror dev mirror0
  echo "mirroring $IF -> mirror0"
done

echo "mirror0 -> ${SURI_IP} restored"
