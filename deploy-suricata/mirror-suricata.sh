#!/usr/bin/env bash
# ============================================================================
# GAKY Suricata SPAN mirror — RECEIVER end, RUNS ON THE SURICATA BOX (GK-suricata,
# 10.12.40.12). Creates the far end of the router's GRE tap tunnel (mirror0) and
# restarts Suricata so its af-packet capture re-binds to the fresh interface.
#
# Pairs with mirror-router.sh on the router. BOTH ends are non-persistent (a reboot
# deletes the gretap), so install the companion systemd unit to rebuild at boot.
# Idempotent.
# ============================================================================
set -uo pipefail

ROUTER_IP="${ROUTER_IP:-10.12.40.254}"   # router's SOC-VLAN IP (gretap remote)
LOCAL_IP="${LOCAL_IP:-10.12.40.12}"      # this Suricata box (gretap local)

modprobe ip_gre 2>/dev/null || true

ip link del mirror0 2>/dev/null || true
ip link add mirror0 type gretap remote "$ROUTER_IP" local "$LOCAL_IP"
ip link set mirror0 up
ip link set mirror0 promisc on           # accept mirrored frames not addressed to us

# Rebind Suricata's af-packet capture to the newly created mirror0
systemctl restart suricata 2>/dev/null || true

echo "mirror0 receiver up (from ${ROUTER_IP}); suricata restarted"
