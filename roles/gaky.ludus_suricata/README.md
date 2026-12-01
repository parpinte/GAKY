# gaky.ludus_suricata

Installs **Suricata** IDS on a Debian SOC box and (optionally) **EveBox** as a local alert
viewer. Ships `eve.json` to ELK via `gaky.filebeat` with `log_profile: nids`.

## What it does
1. `apt install suricata suricata-update`.
2. Sets `HOME_NET = 10.12.0.0/16`, `EXTERNAL_NET = any`, and points AF-PACKET capture at the
   box's monitor interface (auto-detected, or `suricata_monitor_interface`).
3. `suricata-update` pulls the ET Open ruleset.
4. Enables/starts the `suricata` service (writes `/var/log/suricata/eve.json` + `fast.log`).
5. Installs **EveBox** (web UI on `:5636`, sqlite datastore reading `eve.json`).

## ⚠️ Traffic visibility — the host-side mirror
A passive IDS on VLAN 40 only sees VLAN 40 traffic. To inspect attacks against DMZ/AD/Windows
hosts you must **mirror** their traffic to the Suricata VM. Ludus can't do bridge mirroring from
inside the guest, so run a `tc mirred` step on the **Proxmox host** (see the test config header,
`range-config.suricata.yml`). Suricata's NIC is put in promiscuous mode by AF-PACKET, so it
accepts the mirrored frames.

## Key variables
| Variable | Default | Meaning |
|---|---|---|
| `suricata_home_net` | `[10.12.0.0/16]` | Internal networks. |
| `suricata_monitor_interface` | `""` (auto) | NIC to sniff; empty = primary NIC. |
| `suricata_update_rules` | `true` | Run `suricata-update` (ET Open) on deploy. |
| `suricata_install_evebox` | `true` | Install the EveBox web viewer. |
| `suricata_evebox_port` | `5636` | EveBox UI port. |

## Viewing alerts on the box
- Console: `tail -f /var/log/suricata/fast.log`
- Full events: `jq . /var/log/suricata/eve.json`
- Web UI: `http://<suricata-ip>:5636` (EveBox)
- In Kibana: the `nids` filebeat profile ships `eve.json` events to ELK.

## Usage
```yaml
roles:
  - name: gaky.ludus_suricata
  - name: gaky.filebeat
    depends_on:
      - vm_name: "{{ range_id }}-elasticsearch"
        role: gaky.ludus_elk
role_vars:
  log_profile: nids     # ship eve.json to ELK
```
