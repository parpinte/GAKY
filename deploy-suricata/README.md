# Suricata traffic mirror — the REAL method (router GRE tap)

Suricata (GK-suricata, 10.12.40.12) is passive: it only sees packets that reach its NIC.
The mirror is done **on the Ludus router** (GK-router, 10.12.99.254), NOT on the Proxmox host:
the router `tc mirred`-mirrors every VLAN interface's ingress into a **GRE tap tunnel `mirror0`**
whose far end is the Suricata box. Suricata sniffs its own `mirror0` interface
(`"in_iface":"mirror0"` in eve.json).

> The Proxmox host `tc mirred` snippet in `range-config.yml` / `range-config.suricata.yml` headers
> was an earlier idea and is **not** what's deployed. This GRE-tap-on-the-router method is.

## Why it breaks on reboot
`tc` qdiscs/filters and the `mirror0` gretap interface are **not persistent** — a router reboot
(or `ludus power on` after a host reboot) wipes them, and Suricata goes quiet (eve.json only shows
`stats`/`flow` with `"reason":"shutdown"`, no fresh packets).

## BOTH ends must exist
The GRE tap needs an interface at each end: the **router** (sender: mirrors the VLAN interfaces into
`mirror0`) AND the **Suricata box** (receiver: the far end of the tunnel that Suricata sniffs). A reboot
of EITHER box deletes its `mirror0` and the mirror goes dark. Suricata can be "running fine" for days
yet see nothing, because its af-packet capture lost the `mirror0` interface out from under it.

## Re-apply now (one-off)
On the **router**:
```bash
sudo bash mirror-router.sh
```
On the **Suricata box** (creates the receiver + rebinds Suricata):
```bash
sudo bash mirror-suricata.sh
```

## Make it survive reboots
On the **router**:
```bash
sudo cp mirror-router.sh /usr/local/bin/mirror-router.sh
sudo chmod +x /usr/local/bin/mirror-router.sh
sudo cp suricata-mirror.service /etc/systemd/system/suricata-mirror.service
sudo systemctl daemon-reload && sudo systemctl enable --now suricata-mirror
```
On the **Suricata box**:
```bash
sudo cp mirror-suricata.sh /usr/local/bin/mirror-suricata.sh
sudo chmod +x /usr/local/bin/mirror-suricata.sh
sudo cp suricata-mirror-recv.service /etc/systemd/system/suricata-mirror-recv.service
sudo systemctl daemon-reload && sudo systemctl enable --now suricata-mirror-recv
```
Now both ends of `mirror0` are rebuilt automatically on every boot.
> NOTE: this lives on the router's filesystem. A **`ludus range deploy -t router`** re-provisions
> the router and would remove it — re-run the install block after any router redeploy. (It survives
> ordinary reboots / `ludus power on`, which is the case that was biting you.)

## Parameters (override via env if the topology changes)
- `SURI_IP` (default `10.12.40.12`) — Suricata box, gretap remote.
- `LOCAL_IP` (default `10.12.40.254`) — router's SOC-VLAN IP, gretap local.
- `MIRROR_IFACES` (default `ens19 ens20 ens21 ens22 enp2s1 enp2s2 enp2s3`) — the VLAN interfaces to
  mirror (everything except the WAN/NAT iface `ens18`).

## Verify
- Router: `ip -br link | grep mirror0` = UP; `tc filter show dev ens19 ingress` shows `mirred … dev mirror0`.
- Suricata: `sudo tcpdump -ni mirror0 -c 20` shows cross-VLAN traffic; `tail -f /var/log/suricata/eve.json`
  shows fresh alerts; Kibana `event.dataset:"suricata.eve"` / EveBox fill again.
