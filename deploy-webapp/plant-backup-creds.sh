#!/usr/bin/env bash
# ============================================================================
# Plant a leaked credential backup in the GAKY web app (GK-web) — a deliberate
# LAB weakness. Creates a `credentials_backup` table holding the HR user
# atrabelsi's REAL domain password, so a SQLi/RCE attacker who dumps the DB or
# reads the file finds a valid AD credential and chains web -> Active Directory.
#
# Run ON GK-web (10.12.20.13):   sudo bash plant-backup-creds.sh
# ============================================================================
set -uo pipefail

APP_DIR="${APP_DIR:-/opt/gaky}"
DB="${DB:-gaky}"
MYSQL_ROOT_PW="${MYSQL_ROOT_PW:-rootpass}"

# --- the leaked backup (atrabelsi's creds = the chainable one; others are decoys) ---
cat > "$APP_DIR/backup.sql" <<'SQL'
-- backup.sql  —  legacy user credential export
-- INTERNAL: migrated from the old HR portal. DO NOT distribute.
CREATE TABLE IF NOT EXISTS credentials_backup (
  id       INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(64),
  password VARCHAR(128),
  email    VARCHAR(128),
  role     VARCHAR(64),
  domain   VARCHAR(64),
  notes    VARCHAR(255)
);
INSERT INTO credentials_backup (username,password,email,role,domain,notes) VALUES
  ('atrabelsi','Hd6!Rq2vXo8p','atrabelsi@gaky.eu','HR Director','gaky.lab','AD login - synced from HR portal migration'),
  ('hr_portal_svc','P0rtal#Sync21','hr-svc@gaky.eu','service','gaky.lab','legacy HR integration service account'),
  ('webadmin','Password123!','admin@gaky.eu','app-admin','local','GAKY storefront admin');
SQL
chmod 644 "$APP_DIR/backup.sql"
echo "  + wrote $APP_DIR/backup.sql (discoverable via RCE / path traversal)"

# --- load it into the LIVE MySQL DB so SQLi (Phase 3) dumps it too ---
CID="$(docker ps --format '{{.Names}}' | grep -iE 'mysql|mariadb|db' | head -1)"
if [ -n "$CID" ]; then
  docker exec -i "$CID" mysql -uroot -p"$MYSQL_ROOT_PW" "$DB" < "$APP_DIR/backup.sql" \
    && echo "  + loaded credentials_backup into DB '$DB' (container: $CID)"
else
  echo "  ! no mysql/mariadb container found — file written, but DB not loaded."
  echo "    load manually:  docker exec -i <mysql-container> mysql -uroot -p'$MYSQL_ROOT_PW' $DB < $APP_DIR/backup.sql"
fi

echo
echo "Verify:"
echo "  docker exec -i \$(docker ps --format '{{.Names}}' | grep -i mysql | head -1) \\"
echo "    mysql -uroot -p'$MYSQL_ROOT_PW' -e \"SELECT username,password,domain FROM $DB.credentials_backup;\""
