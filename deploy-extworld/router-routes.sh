#!/bin/sh
# Rotating visible IPs — ROUTER side. The extworld box binds GEO-correct client source IPs (EU/
# Africa/US /24s via AnyIP). The router must route replies to those /24s back to the box, and allow
# forwarding from the external VLAN (bound sources aren't in 10.12.0.0/16, which the default
# inter-VLAN ACCEPT requires). Installs a boot service so routes survive reboots. Run ON the router.
#   sh router-routes.sh [ens8]
set -e
IFACE="${1:-ens8}"; BOX="10.12.98.10"
NETS="81.2.69.0/24 212.185.1.0/24 90.0.0.0/24 81.228.0.0/24 91.176.0.0/24 79.0.0.0/24 91.152.0.0/24 84.80.0.0/24 105.0.0.0/24 197.210.0.0/24 41.226.1.0/24 72.21.1.0/24 24.0.0.0/24"
# remove the previous documentation-range routes if present
ip route del 203.0.113.16/28 2>/dev/null || true
ip route del 198.51.100.0/24 2>/dev/null || true
# allow forwarding from the external VLAN (any bound source IP) + route client /24s back to the box
iptables -C FORWARD -i "$IFACE" -j ACCEPT 2>/dev/null || iptables -I FORWARD -i "$IFACE" -j ACCEPT
EXEC=""
for net in $NETS; do
  ip route replace "$net" via "$BOX" dev "$IFACE"
  EXEC="${EXEC}ExecStart=/sbin/ip route replace $net via $BOX dev $IFACE\n"
done
printf '[Unit]\nDescription=GAKY extworld client return routes (geo rotating IPs)\nAfter=network-online.target\nWants=network-online.target\n[Service]\nType=oneshot\nRemainAfterExit=true\n%b[Install]\nWantedBy=multi-user.target\n' "$EXEC" > /etc/systemd/system/gaky-extworld-routes.service
systemctl daemon-reload
systemctl enable --now gaky-extworld-routes.service >/dev/null 2>&1 || true
echo "client return routes installed on $IFACE -> $BOX ($(echo $NETS | wc -w) nets)"
