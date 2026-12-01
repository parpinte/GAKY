# GAKY benign-noise generators — deliberate false positives

> **SUPERSEDED (2026-11-23) for the user-action twins.** BEN-04/05/06/09/11/19 are now driven by the
> GHOSTS+n8n engine as data-table rows (`commands` + `ssh_targets`, seeded in
> `roles/gaky.ludus_ghosts/files/n8n-data-tables.sql`), so the benign FPs share provenance with the
> rest of the baseline and fire scattered in time. Only the **automated/privileged** twins still belong
> here as scheduled jobs: **BEN-08** (`app_config` backup read — a DB-host cron; MySQL is loopback-only),
> **BEN-16** (service install — needs elevation), **BEN-13** (`C$` access — needs admin on target).
> NOTE: the host-map IPs below are stale/original VLANs; the live map is SOC=10.12.50, Dev=10.12.60,
> IT=10.12.80 (see memory `gaky-vlan-subnet-map`). Fix them before using the remaining three.

These scheduled jobs produce **legitimate** activity that trips the `GAKY-BEN-*` benign look-alike
rules, so the dataset contains benign and malicious events that fire the *same* detections and can
only be separated by cross-stage correlation. Each generator pairs 1:1 with a benign rule in
`roles/gaky.ludus_elk/files/gaky-demo-scenario-rules.ndjson` (and the Wazuh `GAKY-BEN-*` rules in
`deploy-wazuh/gaky-demo-rules.xml`).

They run on **benign, authorized source hosts** (not the attacker VLAN 10.12.99.x), on a jittered
schedule inside business hours, so they interleave with the real attack when it runs.

| Generator | Runs on | Schedule | Benign activity | Fires rule | Overlaps attacker rule |
|---|---|---|---|---|---|
| `it-asset-scan.sh` | SOC box 10.12.40.11 | every ~4 h, 08–18 | `nmap` sweep of the estate | BEN-09 / 100255 | ATK-09 nmap scan |
| `finance-backup-read.sh` | web box 10.12.20.13 | nightly + ad-hoc | `SELECT` on `app_config` / backup table | BEN-08 | ATK-08 MySQL cred exfil |
| `dev-fetch-build-script.sh` | dev box 10.12.30.x | hourly, 08–18 | `curl` a `.sh` from Gitea over HTTP | BEN-06 | ATK-06 implant pull |
| `admin-web-maintenance.sh` | admin box 10.12.10.x | every ~2 h | GET /admin, POST /admin/ping, /admin/quote-preview | BEN-03/04/05 | ATK-03/04/05 web RCE |
| `ad-inventory.ps1` | admin/DC box | daily | `Get-ADUser` / `Get-ADComputer` inventory | BEN-19 / 100253 | ATK-19 PowerView |
| `benign-service-install.ps1` | any Win host | weekly | install + remove a dummy service from Program Files | BEN-16 / 100251 | ATK-16 GodPotato service |
| `helpdesk-cshare-check.ps1` | helpdesk box | every ~3 h | access a workstation `C$` share for "support" | BEN-13 / 100254 | ATK-13 Finance exfil |

Naturally occurring (no generator needed): **BEN-02** (GHOSTS browsers hit dead links), **BEN-07**
(workstation update/telemetry polling + GHOSTS client poll to :5000), **BEN-12** (real DC↔DC AD
replication). **BEN-11** (benign uploads) is covered by `admin-web-maintenance.sh` posting a PDF.

## Deploy
Push the matching script to its host and schedule it. Linux (cron) example on the SOC box:
```bash
scp it-asset-scan.sh root@10.12.40.11:/opt/gaky/ && \
ssh root@10.12.40.11 'echo "0 */4 * * 1-5 /opt/gaky/it-asset-scan.sh" > /etc/cron.d/gaky-itscan'
```
Windows (scheduled task) example:
```powershell
schtasks /create /tn "GAKY-AD-Inventory" /tr "powershell -ep bypass -f C:\gaky\ad-inventory.ps1" /sc daily /st 09:30 /ru SYSTEM
```
`install-benign-noise.sh` wires all of them at once (edit the host map at the top first). Everything
here is authorized lab activity — it is the *benign* half of the labelled dataset, on purpose.

## Labelling
Generator traffic is benign ground truth: it originates from the authorized subnets above, never
10.12.99.0/24. Join on source host + the `GAKY-BEN-*` rule id to label an alert benign; a `GAKY-ATK-*`
signal from 10.12.99.0/24 within the attack window is malicious. The point of the demo is that at the
feature-poor layers (zeek/suricata/wazuh, no app label) these two classes overlap, so a correlation
model — not a single rule — is needed.
