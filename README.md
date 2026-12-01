# GAKY — Enterprise Cyber Range & Labelled Security Dataset

GAKY is a realistic multi-domain enterprise cyber range built on **[Ludus](https://ludus.cloud/)**
(Proxmox-based). It stands up a full Active Directory estate with a DMZ, developer, SOC, HR, Finance
and executive segments, drives **realistic benign background activity** with simulated users, and lets
you overlay **adversarial activity** — all captured by a SOC stack (Elastic + Wazuh + Suricata/Zeek) to
produce a **labelled dataset** of intermixed benign and malicious events.

The range is a GOAD-rethemed Active Directory lab with three domains:

| Domain | Role |
|---|---|
| `gaky.lab` (HQ) | primary org — IT, SOC, Dev, HR, Finance, Executive |
| `mfg.gaky.lab` | manufacturing subsidiary |
| `mobilia.lab` | partner/subsidiary |

A DMZ hosts a deliberately-vulnerable B2B storefront, mail, VPN, DNS and file services. A SOC segment
runs the detection stack. Simulated users and outside companies generate day-to-day traffic.

## Network architecture

![GAKY logical network architecture](images/gaky-network.png)

*Logical topology: a Ludus router/firewall segments the estate into per-function VLANs (AD/servers,
DMZ, Finance, HR, SOC, Dev, Executive, IT, external-world, attacker), with the SOC stack capturing
traffic across the estate. ([vector PDF](images/gaky-network.pdf))*

---

## Repository layout

```
range-config.yml         Ludus range definition (VMs, VLANs, templated roles)
roles/                   Ansible roles (gaky.ludus_*) that provision every service
relationship-gen/        Relationship-driven benign-traffic generator (persona graph → activity)
deploy-wazuh/            Wazuh all-in-one SOC install + agent rollout
deploy-suricata/         Suricata/Zeek sensor + traffic-mirror helpers
deploy-gitea/            Internal Gitea + developer workstation setup
deploy-webapp/           Vulnerable web storefront helpers
deploy-finance-share/    Finance file-share helpers
deploy-activation/       Windows/Office activation helper (keys supplied via env — see below)
deploy-benign-noise/     Scheduled benign look-alike activity (false-positive generators)
deploy-extworld/         External-world (outside companies) traffic helpers
users.csv / employees.csv  AD roster (lab accounts; intentionally weak passwords by design)
ANSIBLE-ROLES-GUIDE.md   Reference for the gaky.ludus_* roles
```

> **Note on secrets.** No real credentials, API keys or product keys are committed. Deployment-time
> secrets (Windows/Office activation keys, the n8n LLM credential, Ludus/Proxmox access) are supplied
> via environment variables or your own local files at deploy time — see below.

---

## Prerequisites

- A working **Ludus** install on a Proxmox host, with the base templates built
  (`ludus templates list` — Kali, Windows Server, Windows 11, Debian 12).
- The Ludus CLI configured on your workstation (`LUDUS_API_KEY` set in your environment — never commit it).
- Sufficient host resources for the range (Windows guests are the RAM ceiling).

## Deploy

```bash
# 1. Register the GAKY roles with Ludus (run once; --force to update)
for r in roles/gaky.*; do ludus ansible role add -d "$r" --force; done

# 2. Load the range definition
ludus range config set -f range-config.yml

# 3. Deploy and watch
ludus range deploy && ludus range logs -f
ludus range status -w
```

Provisioning is fully role-driven: AD (users, groups, GPOs, department shares, intentional weaknesses),
DMZ services, the SOC stack (Elastic + Wazuh + Suricata/Zeek), the GHOSTS traffic server and the
per-workstation agents all come up from the roles. See `ANSIBLE-ROLES-GUIDE.md` for per-role detail.

## Post-deploy

- **Benign traffic** is generated automatically by the GHOSTS server + the relationship-driven
  generator (`relationship-gen/`). Additional benign look-alike activity (for detection false-positives)
  is in `deploy-benign-noise/`.
- **SOC stack**: Elastic (detection engine + dashboards) and Wazuh are provisioned by their roles; the
  Suricata/Zeek sensor needs the traffic mirror applied (`deploy-suricata/`).
- **The n8n LLM credential** (used by the traffic workflows) is **not** shipped. Supply your own n8n
  credentials export as `roles/gaky.ludus_ghosts/files/n8n-creds.json` and set
  `ghosts_n8n_llm_api_key` (role default / Ludus extra-vars) before deploy, or the workflows import
  without a working LLM credential.

## Windows / Office activation (manual, keys via environment)

OS/Office activation is intentionally **not** part of the Ansible deploy. Run the helper and pass your
own MAK keys as environment variables — **no keys are stored in this repository**:

```bash
export PVE_PASS='<proxmox password>'
export WIN11_MAK='XXXXX-XXXXX-XXXXX-XXXXX-XXXXX'    # Windows 11 Enterprise MAK
export WINSRV_MAK='XXXXX-XXXXX-XXXXX-XXXXX-XXXXX'   # Windows Server MAK
export OFFICE_MAK='XXXXXXXXXXXXXXXXXXXXXXXXX'       # Office LTSC MAK (optional)
bash deploy-activation/activate-windows.sh
```

---

*This is a security research/training lab. It contains deliberately weak configurations and
accounts by design; deploy it only on isolated infrastructure.*
