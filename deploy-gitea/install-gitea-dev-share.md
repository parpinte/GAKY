# Gitea on GK-dev-share (10.12.30.13) — install runbook

A self-hosted Git service for the Dev department. Native binary + SQLite (light enough for the 2 GB box,
no Docker needed). AD-joined already, so it ships logs to ELK and can authenticate devs against `gaky.lab`.
Run all of this on GK-dev-share (`ssh <devuser>@10.12.30.13`).

## 1. Prereqs + service user
```bash
sudo apt-get update && sudo apt-get install -y git
sudo adduser --system --group --disabled-password --shell /bin/bash --home /home/git git
```

## 2. Install the Gitea binary (1.26.1)
```bash
VER=1.26.1
sudo wget -O /usr/local/bin/gitea "https://dl.gitea.com/gitea/${VER}/gitea-${VER}-linux-amd64"
sudo chmod +x /usr/local/bin/gitea
gitea --version
```

## 3. Directories
```bash
sudo mkdir -p /var/lib/gitea/{custom,data,log} /etc/gitea
sudo chown -R git:git /var/lib/gitea
sudo chmod -R 750 /var/lib/gitea
sudo chown root:git /etc/gitea && sudo chmod 770 /etc/gitea    # writable during setup, locked after
```

## 4. Headless config (skip the web wizard) — /etc/gitea/app.ini
```bash
sudo tee /etc/gitea/app.ini >/dev/null <<'INI'
APP_NAME = GAKY Dev Git
RUN_USER = git
RUN_MODE = prod

[server]
DOMAIN           = 10.12.30.13
HTTP_PORT        = 3000
ROOT_URL         = http://10.12.30.13:3000/
DISABLE_SSH      = false
SSH_PORT         = 22
LFS_START_SERVER = true

[database]
DB_TYPE = sqlite3
PATH    = /var/lib/gitea/data/gitea.db

[repository]
ROOT = /var/lib/gitea/data/gitea-repositories

[service]
DISABLE_REGISTRATION = true          ; devs come from AD, not self-signup

[security]
INSTALL_LOCK = true

[log]
ROOT_PATH = /var/lib/gitea/log
MODE      = file
LEVEL     = Info
INI
sudo chown root:git /etc/gitea/app.ini && sudo chmod 640 /etc/gitea/app.ini
```

## 5. systemd service
```bash
sudo tee /etc/systemd/system/gitea.service >/dev/null <<'UNIT'
[Unit]
Description=Gitea (GAKY Dev)
After=network-online.target
Wants=network-online.target

[Service]
User=git
Group=git
WorkingDirectory=/var/lib/gitea/
ExecStart=/usr/local/bin/gitea web --config /etc/gitea/app.ini
Restart=always
Environment=USER=git HOME=/home/git GITEA_WORK_DIR=/var/lib/gitea

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now gitea
sudo systemctl status gitea --no-pager | head -5
```

## 6. Create the admin + AD login (optional but realistic)
```bash
# local admin
sudo -u git gitea admin user create --admin --username gitadmin \
  --password 'Gitea@GAKY2026!' --email gitadmin@gaky.eu --config /etc/gitea/app.ini

# AD/LDAP auth: devs log in to Gitea with their gaky.lab credentials (a cracked AD cred => repo access)
sudo -u git gitea admin auth add-ldap --config /etc/gitea/app.ini \
  --name gaky-ad --security-protocol unencrypted \
  --host 10.12.10.11 --port 389 \
  --bind-dn 'CN=svc_scan,OU=ServiceAccounts,OU=GAKY,DC=gaky,DC=lab' --bind-password '<svc_scan_pw>' \
  --user-search-base 'OU=GAKY,DC=gaky,DC=lab' \
  --user-filter '(&(objectClass=user)(sAMAccountName=%s))' \
  --username-attribute sAMAccountName --email-attribute mail --allow-deactivate-all
```

## 7. Browse + seed a couple of realistic repos
Open **http://10.12.30.13:3000** → log in as `gitadmin` (or an AD dev). Create repos like
`gaky-storefront`, `internal-tools`, `infra-scripts` and push some code so the box has real activity
(and so GHOSTS/dev workstations have something to `git clone`/`git push` against for benign traffic).

## 8. Telemetry / dataset notes
- The box already ships `system.syslog` + `system.auth` to ELK (AD-joined, elastic_agent `linux_server`).
- Gitea's own log is `/var/lib/gitea/log/gitea.log` — add it as an extra input if you want auth/repo
  events in ELK (tell me and I'll add a `gaky.elastic_agent` input for it).
- As an **attack surface** this is nice: a cracked dev AD password (from the SANDGROUSE spray/roast)
  now also grants Gitea access → source-code theft as a follow-on objective.

## Make it reproducible
Say the word and I'll wrap steps 1–6 into a `gaky.ludus_gitea` role and wire it onto dev-share in
`range-config.yml` so a rebuild installs it automatically.
