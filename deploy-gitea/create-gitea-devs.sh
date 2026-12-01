#!/usr/bin/env bash
# ============================================================================
# Create local Gitea accounts for the DEV department users, using the SAME
# passwords as their AD/laptop credentials (from users.csv). Run on GK-dev-share:
#     bash create-gitea-devs.sh
#
# Passwords are single-quoted here so $ & # ! stay literal (and this is a script
# file, so ! doesn't trigger history expansion). Each account is created via the
# git service user; --must-change-password=false lets them log in directly.
# ============================================================================
set -uo pipefail
CFG=/etc/gitea/app.ini

mk() {   # mk <username> <password> <email> <full name>
  local u=$1 p=$2 e=$3 n=$4
  sudo su -s /bin/bash git -c \
    "GITEA_WORK_DIR=/var/lib/gitea gitea admin user create --username '$u' --email '$e' --password '$p' --must-change-password=false --config $CFG" \
    && echo "  + created $u ($n)" \
    || echo "  ! $u already exists or failed"
}

mk apetrov 'Vd2&Rq7zLp9c' apetrov@gaky.eu 'Alex Petrov'
mk psharma 'Tm6!Wb3xKn8r' psharma@gaky.eu 'Priya Sharma'
mk lmoreau 'gaky123'       lmoreau@gaky.eu 'Lucas Moreau'
mk ikacem  'Zk9$Ht4vRm2p'  ikacem@gaky.eu  'Ines Kacem'
mk jberg   'Qn5#Lc8yWt6b'  jberg@gaky.eu   'Jonas Berg'

echo
echo "Done. Log in at http://10.12.30.13:3000 with any dev username + their password."
echo "(admin console: gitadmin / Gitea@GAKY2026!)"
