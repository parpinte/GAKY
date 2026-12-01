# GAKY Ansible roles — Active Directory provisioning

Two Ludus user-defined roles build and enforce the `gaky.lab` domain. They are wired
into `range-config.yml` and run automatically during `ludus range deploy`.

## Roles

### `gaky.ludus_ad` — runs on DC01 (primary-dc)
Builds the directory from `files/users.csv` and `defaults/main.yml`:
- OU tree: `GAKY > Departments{HR,Finance,Dev,IT,Helpdesk,SOC,Management}`, `Computers{HR,Finance,Dev,Admin}-Computers`, `Groups`, `ServiceAccounts`.
- Global groups (AGDLP): `GG_HR, GG_Finance, GG_Dev, GG_IT, GG_Helpdesk, GG_SOC, GG_Mgmt, GG_WorkstationAdmins`.
- 25 employee accounts from `users.csv` (UPN `sam@gaky.lab`), placed in the right OU + department group.
- Service accounts with **intentional weaknesses**: `svc_sql` (Kerberoastable SPN), `svc_web` (AS-REP roastable), `svc_backup` (Backup Operators), `svc_scan` (password in description), `backup_admin` (dormant Domain Admin), `svc_wksadmin` (workstation local admin, NOT DA).
- `lhaddad` (Helpdesk Lead) → **Domain Admins**.
- Weakened domain password policy (complexity off, min length 6) so the planted weak passwords take.

### `gaky.ludus_endpoint` — runs on each domain-joined Windows member
Per-machine privilege enforcement, parameterized in `range-config.yml` `role_vars`:
- `gaky_local_admin_groups` → added to the local **Administrators** group.
- `gaky_deny_logon_groups` → denied interactive + network + RDP logon (`SeDeny*LogonRight`).
Depends on `gaky.ludus_ad` so the domain groups exist first.

## Privilege model (Windows machines only)

| Machine(s) | Local admins | Denied logon |
|---|---|---|
| ADMIN, HELPDSK (VLAN 10) | GG_WorkstationAdmins | — |
| DEV-WIN-1 (VLAN 30) | GG_Dev, GG_WorkstationAdmins | — |
| HR-1/HR-USER/HR-2 (VLAN 50) | GG_WorkstationAdmins | GG_Finance |
| SF-1/SF-2 (VLAN 60) | GG_WorkstationAdmins | GG_HR |

- **Dev users** are local admins of their machines. **HR/Finance users** are not.
- **HR ↔ Finance** machine isolation is **mutual** (each blocked from the other's boxes).
- `svc_wksadmin` + `trivera` (helpdesk tech) are local admin on every workstation via `GG_WorkstationAdmins`, but are **not** Domain Admins.
- `lhaddad` (helpdesk lead) is a full Domain Admin (and therefore admin on all machines).

## `users.csv`
Source of truth for the 25 employees (also copied to `gaky.ludus_ad/files/users.csv`, which the
role actually reads). Columns: `first_name,last_name,sam,upn,department,ou_dn,title,password,
pw_strength,global_group,extra_groups,enabled,description`. Weak passwords: hfischer, nbensalah,
lmoreau, rmansour, irossi (CEO). Edit the CSV and re-run the role to change the roster.

## Required Ansible collections (on the Ludus control node)
`microsoft.ad`, `ansible.windows`, `community.general`. Install if missing:
```
ansible-galaxy collection install microsoft.ad ansible.windows community.general
```

## Deploy
```bash
ludus ansible roles add -d ./roles/gaky.ludus_ad
ludus ansible roles add -d ./roles/gaky.ludus_endpoint
ludus range config set -f range-config.yml
ludus range deploy                       # or: -t user-defined-roles to re-run just the roles
```
Both roles are idempotent — safe to re-run after editing `users.csv` or the privilege vars.
