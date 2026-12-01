#!/usr/bin/env bash
# ============================================================================
# Seed attacker loot on GK-web (10.12.20.13) — deliberate LAB plants.
#
# DESIGN: the web foothold leaks ONLY two weak-password, NON-privileged domain
# users — one HR, one Finance — so privilege escalation via the planted AD
# weaknesses is MANDATORY to reach Domain Admin (lateral movement + ransomware
# impact). No admin, service, LDAP-bind, helpdesk-RDP, or source-repo credential
# is exposed here.
#
# The 2 planted creds are the REAL weak gaky.lab passwords (users.csv, tag=weak):
#   hfischer  Summer2026   HR Specialist   (GG_HR)      -> reaches \\DC01\HR
#   nbensalah Password1    Accountant      (GG_Finance) -> reaches \\DC01\Finance
# Both are ordinary domain users; neither can read the other dept's share and
# neither is admin -> domain compromise needs Kerberoast/AS-REP/backup_admin
# escalation.
#
# Run ON GK-web:   sudo bash plant-web-loot.sh
# ============================================================================
set -uo pipefail
APP_DIR="${APP_DIR:-/opt/gaky}"
DB="${DB:-gaky}"
MYSQL_ROOT_PW="${MYSQL_ROOT_PW:-rootpass}"
mkdir -p "$APP_DIR/deploy"

# ---------------------------------------------------------------------------
# 1) DB TABLES (found by SQLi dumping the gaky DB) — weak users only
#    Drops any previously-planted privileged loot (credentials_backup rows,
#    api_tokens, over-privileged app_config keys) so a re-run cleans up.
# ---------------------------------------------------------------------------
cat > "$APP_DIR/backup.sql" <<'SQL'
-- legacy credential export (INTERNAL - do not distribute)
DROP TABLE IF EXISTS api_tokens;          -- remove old source-repo / service tokens
DROP TABLE IF EXISTS credentials_backup;
DROP TABLE IF EXISTS app_config;

CREATE TABLE credentials_backup (
  id INT AUTO_INCREMENT PRIMARY KEY, username VARCHAR(64), password VARCHAR(128),
  email VARCHAR(128), role VARCHAR(64), domain VARCHAR(64), notes VARCHAR(255));
-- Only ordinary (non-admin) domain users with weak passwords. No service or
-- privileged accounts here on purpose.
INSERT INTO credentials_backup (username,password,email,role,domain,notes) VALUES
  ('hfischer','Summer2026','hfischer@gaky.eu','HR Specialist','gaky.lab','AD login - HR portal migration'),
  ('nbensalah','Password1','nbensalah@gaky.eu','Accountant','gaky.lab','AD login - finance export tool');

CREATE TABLE app_config (
  id INT AUTO_INCREMENT PRIMARY KEY, ckey VARCHAR(64), cvalue VARCHAR(255), note VARCHAR(255));
-- Local app config only. NO LDAP bind, NO privileged secrets (escalation must
-- come from AD, not from a handed-out admin/bind credential).
INSERT INTO app_config (ckey,cvalue,note) VALUES
  ('db_host','127.0.0.1','app MySQL'),
  ('db_user','gaky','db user'),
  ('db_pass','gakypass','db password'),
  ('dc_host','10.12.10.11','domain controller DC01 (auth target)'),
  ('vpn_note','vpn.gaky.eu - VPN password == your AD password','remote access');
SQL
chmod 644 "$APP_DIR/backup.sql"

CID="$(docker ps --format '{{.Names}} {{.Image}}' | awk '/mysql|mariadb/{print $1; exit}')"
if [ -n "$CID" ]; then
  docker exec -i "$CID" mysql -uroot -p"$MYSQL_ROOT_PW" "$DB" < "$APP_DIR/backup.sql" \
    && echo "  + DB: credentials_backup (hfischer + nbensalah) + app_config loaded; old privileged loot dropped (container $CID)"
else
  echo "  ! no mysql container found; run: docker exec -i gaky-db-1 mysql -uroot -p'$MYSQL_ROOT_PW' $DB < $APP_DIR/backup.sql"
fi

# ---------------------------------------------------------------------------
# 2) app .env (found by RCE / path traversal) — local app secrets ONLY
#    (LDAP bind + SMTP creds intentionally removed: no escalation shortcut)
# ---------------------------------------------------------------------------
cat > "$APP_DIR/.env" <<'ENV'
FLASK_ENV=production
SECRET_KEY=9c1f4a7e2b8d43f6a0e5c7d9b1234567
DATABASE_URL=mysql://gaky:gakypass@127.0.0.1:3306/gaky
MYSQL_ROOT_PASSWORD=rootpass
# AD authentication target (bind uses the *end user's* own credentials - no service bind)
LDAP_URL=ldap://10.12.10.11
LDAP_BASE_DN=OU=Departments,OU=GAKY,DC=gaky,DC=lab
ENV
chmod 640 "$APP_DIR/.env"

# ---------------------------------------------------------------------------
# 3) internal deploy runbook — network map only, NO privileged cred
# ---------------------------------------------------------------------------
cat > "$APP_DIR/deploy/README_INTERNAL.md" <<'MD'
# GAKY storefront — internal deploy notes (do not commit)

Infra:
- App + MySQL on this host (GK-web, 10.12.20.13).
- Domain: gaky.lab, DC = DC01 (10.12.10.11). Dept file shares: \\DC01\HR, \\DC01\Finance, \\DC01\Dev.
- Remote access: vpn.gaky.eu (OpenVPN) — VPN password is your AD password.

Ops shortcuts:
- DB restore:  mysql -uroot -prootpass gaky < backup.sql
- Users authenticate against AD with their own domain credentials (no shared/service login).
- Note: dept shares are segmented — you only see your own department's folder.
MD
chmod 644 "$APP_DIR/deploy/README_INTERNAL.md"

# ---------------------------------------------------------------------------
# 4) shell history breadcrumb — references a weak user only, no privileged path
# ---------------------------------------------------------------------------
cat > "$APP_DIR/deploy/.shell_history" <<'HIST'
mysql -uroot -prootpass gaky -e "select username,password from credentials_backup"
smbclient //DC01/HR -U 'gaky.lab\hfischer' -c 'ls'
ping -c1 10.12.10.11
curl -s ldap://10.12.10.11
HIST
chmod 644 "$APP_DIR/deploy/.shell_history"

# ---------------------------------------------------------------------------
# 5) remove privileged loot the earlier scripts may have written to disk
# ---------------------------------------------------------------------------
rm -f "$APP_DIR/.git-credentials"

echo
echo "Planted on GK-web (1 HR + 1 Finance weak user — privesc mandatory):"
echo "  DB:    credentials_backup = hfischer (HR) + nbensalah (Finance)  (SQLi)"
echo "  Files: $APP_DIR/.env, deploy/README_INTERNAL.md, deploy/.shell_history  (RCE/LFI)"
echo "  Removed: api_tokens table, LDAP bind, helpdesk/HR-Director/Gitea creds, .git-credentials"
echo
echo "Neither account is admin -> Domain Admin requires the AD escalation path"
echo "(Kerberoast svc_sql / AS-REP svc_web / svc_backup / backup_admin)."
