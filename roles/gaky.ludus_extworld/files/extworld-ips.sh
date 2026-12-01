#!/bin/sh
# Rotating VISIBLE + GEO-CORRECT source IPs for the external clients. Instead of hundreds of /32
# aliases we use Linux AnyIP: `ip route add local <net> dev <IFACE>` lets the box bind ANY address
# in each client /24. Clients geolocate to EU / Africa / US only (GeoLite2-verified); the router
# routes these /24s back (gaky-extworld-routes.service). ext-sendmail/gaky-shop bind one per session:
# companies get a STABLE country IP, web visitors a ROTATING one.
IFACE="${1:-ens18}"
# clean up the previous documentation-range scheme if present
for i in $(seq 21 28); do ip addr del 203.0.113.$i/32 dev "$IFACE" 2>/dev/null; done
for i in $(seq 11 50); do ip addr del 198.51.100.$i/32 dev "$IFACE" 2>/dev/null; done
# client /24s (EU + Africa + US), GeoLite2-verified
for net in \
  81.2.69.0/24 212.185.1.0/24 90.0.0.0/24 81.228.0.0/24 91.176.0.0/24 79.0.0.0/24 91.152.0.0/24 84.80.0.0/24 \
  105.0.0.0/24 197.210.0.0/24 41.226.1.0/24 \
  72.21.1.0/24 24.0.0.0/24 ; do
    ip route replace local "$net" dev "$IFACE"
done
exit 0
