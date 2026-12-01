# Wazuh — full stack + agents everywhere

Two-part rollout, no full range redeploy needed.

## Part A — Full Wazuh stack on the SOC box (GK-soc-1, 10.12.40.11)
Installs **indexer + manager + dashboard** on one box (all-in-one assistant), replacing the
manual manager-only install. Its own web UI at `https://10.12.40.11`.

1. **On the Proxmox/Ludus host — bump RAM first** (the all-in-one needs ≥ 8 GB):
   ```
   qm list | grep -i soc-1            # note <VMID>
   qm set <VMID> --memory 8192
   qm resize <VMID> scsi0 +100G       # optional but recommended (indexer storage)
   qm reboot <VMID>
   ```
   Then inside the box, if you grew the disk: `sudo growpart /dev/sda 1 && sudo resize2fs /dev/sda1`
2. **On GK-soc-1:** `sudo bash install-wazuh-server.sh`
3. Open `https://10.12.40.11`, log in `admin` / the password the script printed.

## Part B — Agents on every endpoint
25 boxes get an agent that auto-enrolls to the manager (`:1515`) and reports (`:1514`).
The manager (soc-1), both Kali attackers, and the GHOSTS C2 server are deliberately **excluded**.

- **Windows workstations (8)** — `push-wazuh-agents-windows.ps1`, run on DC01/ADMIN.
  Uses **svc_wksadmin** (local admin on all workstations via GG_WorkstationAdmins) over WinRM.
  DC01 is installed locally (svc_wksadmin isn't admin on a DC — snippet at the end of the script).
- **Linux boxes (16)** — `push-wazuh-agents-linux.sh`, run from your Mac/Ludus host over SSH.

## Reproducible alternative (instead of Part B scripts)
The `gaky.ludus_wazuh_agent` role is now wired into `range-config.yml` on all 25 endpoints, so:
```
ludus ansible role add -d roles/gaky.ludus_wazuh_agent --force
ludus range deploy
```
installs the agent everywhere via Ludus's own admin access (Windows + Linux) — no svc_wksadmin
juggling. Use the scripts for a quick live rollout; use the role for a clean rebuild.

## Verify
- Dashboard → **Agents**: every box shows **Active** (green). ~25 agents + the manager itself.
- On the manager: `sudo /var/ossec/bin/agent_control -l` lists all connected agents.
- ELK still gets the alerts too: `data_stream.dataset: "wazuh.alerts"` in Kibana.
