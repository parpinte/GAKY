# Finance SMB share on GK-fin-share (10.12.60.13) — Samba AD member

A dedicated Finance department file server: SMB share bound to `gaky.lab`, access gated on
`GG_Finance`, every file access audited to ELK, seeded with financial docs (a 2nd exfil target for the
SANDGROUSE scenario). The box is already AD-joined via SSSD (realmd) for SSH; here we add Samba+winbind
so it can serve SMB with AD authentication. Run on GK-fin-share (`ssh <finuser>@10.12.60.13`).

## 1. Install Samba + winbind
```bash
sudo apt-get update && sudo apt-get install -y samba winbind libnss-winbind libpam-winbind krb5-user
```
(If prompted for a Kerberos realm, enter `GAKY.LAB`.)

## 2. smb.conf — ADS domain member + audited Finance share
```bash
sudo cp /etc/samba/smb.conf /etc/samba/smb.conf.bak 2>/dev/null
sudo tee /etc/samba/smb.conf >/dev/null <<'SMB'
[global]
   workgroup = GAKY
   realm = GAKY.LAB
   security = ADS
   kerberos method = secrets and keytab
   winbind use default domain = yes
   winbind refresh tickets = yes
   template shell = /bin/bash

   idmap config * : backend = tdb
   idmap config * : range = 3000-7999
   idmap config GAKY : backend = rid
   idmap config GAKY : range = 10000-999999

   # audit every share access -> syslog(local5) -> ELK system.syslog (benign + exfil telemetry)
   vfs objects = full_audit
   full_audit:prefix = %u|%I|%m|%S
   full_audit:success = connect disconnect opendir mkdir open read pread write pwrite rename unlink
   full_audit:failure = connect
   full_audit:facility = local5
   full_audit:priority = notice
   log level = 1

[Finance]
   comment = Finance Department Share
   path = /srv/finance
   read only = no
   valid users = @"GAKY\GG_Finance"
   force group = "GAKY\GG_Finance"
   create mask = 0660
   directory mask = 0770
SMB
```

## 3. Confirm the AD join, then start Samba
```bash
sudo net ads testjoin                 # 'Join is OK' = reuse the realmd join
# if it fails: sudo net ads join -U Administrator    (or any account that can join computers)
sudo systemctl enable --now winbind smbd nmbd
sudo systemctl restart winbind smbd nmbd

# sanity: domain users/groups resolve through winbind
getent group  'GAKY\GG_Finance'
wbinfo -u | head
```

## 4. Create the share + seed content (as a Finance target)
```bash
sudo mkdir -p /srv/finance
sudo chgrp "GAKY\GG_Finance" /srv/finance
sudo chmod 2770 /srv/finance          # setgid so new files inherit the group

# seed realistic financial bait (the exfil objective)
cd /srv/finance
sudo tee "Q3_budget_2026.csv" >/dev/null <<'F'
cost_center,category,budget_eur,spent_eur
CC-100,Salaries,1850000,1420300
CC-200,Marketing,320000,210500
CC-300,Facilities,145000,131200
F
sudo tee "vendor_payments_July.csv" >/dev/null <<'F'
vendor,invoice,amount_eur,status
NordOffice BV,INV-3391,48250,PAID
Timber&Co,INV-3392,17600,PENDING
F
sudo tee "payroll_adjustments_confidential.txt" >/dev/null <<'F'
CONFIDENTIAL - payroll adjustments Q3
CEO bonus, exec raises, severance (see HR). Do not distribute.
F
# optional PLANTED WEAKNESS: a stray creds file (extra-juicy exfil bait)
sudo tee "_backup/db_restore_creds.txt" >/dev/null 2>&1 || (sudo mkdir -p _backup && sudo tee "_backup/db_restore_creds.txt" >/dev/null <<'F'
finance-db  sa / F1nanceDB!restore   (temporary - remove after migration)
F
)
sudo chgrp -R "GAKY\GG_Finance" /srv/finance && sudo chmod -R g+rwX /srv/finance
sudo systemctl restart smbd
```

## 5. Route the audit log to its own file (cleaner ELK parsing) — optional
```bash
echo 'local5.*  -/var/log/samba/audit.log' | sudo tee /etc/rsyslog.d/35-samba-audit.conf
sudo systemctl restart rsyslog
```
(Default without this: the `smbd_audit` lines land in `/var/log/syslog` → already shipped as `system.syslog`.)

## 6. Test from a Finance workstation (SF-1/SF-2)
```
\\10.12.60.13\Finance      # a Finance AD user gets in; an HR user is denied
```
Reads/writes there generate `smbd_audit` lines (user|src_ip|machine|share|op) in ELK.

## 7. Dataset / attack-surface value
- **Benign baseline:** GHOSTS Finance personas can browse/save here → normal SMB access telemetry.
- **Attack target:** in SANDGROUSE Phase 7, once a Finance cred (spray/roast) or DA is obtained, this is
  a second exfil source alongside `\\DC01\Finance` — with its own audit trail (`system.syslog` +
  Suricata SMB on the wire).
- **Planted weakness:** the `_backup/db_restore_creds.txt` gives an attacker a bonus credential to chain.

## Make it reproducible
Want it baked in? I'll wrap this as a `gaky.ludus_finance_share` role (Samba member + audited share +
seeded content) and wire it onto GK-fin-share in `range-config.yml` so a rebuild provisions it.
