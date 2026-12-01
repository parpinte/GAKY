#!/usr/bin/env bash
# Wire up every benign-noise generator on its host. EDIT THE HOST MAP BELOW for your range, then run
# from the Mac/Ludus host with SSH/WinRM reach. Linux => cron.d, Windows => schtasks over the DC or WinRM.
# Idempotent-ish: re-running overwrites the cron/task. Everything deployed here is authorized lab noise.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"

# ---- host map (edit) ----
SOC_BOX=10.12.40.11          # it-asset-scan.sh
WEB_BOX=10.12.20.13          # finance-backup-read.sh
DEV_BOX=10.12.30.11          # dev-fetch-build-script.sh
ADMIN_LINUX=10.12.10.13      # admin-web-maintenance.sh (any internal linux w/ curl)
SSH_USER=debian              # linux ssh user (key-based)

push_linux () {  # host script "cronspec"
  local host="$1" script="$2" cron="$3" name; name="$(basename "$script")"
  scp -o StrictHostKeyChecking=no "$HERE/$script" "${SSH_USER}@${host}:/tmp/$name" && \
  ssh -o StrictHostKeyChecking=no "${SSH_USER}@${host}" \
    "sudo install -m755 /tmp/$name /opt/gaky/$name 2>/dev/null || { sudo mkdir -p /opt/gaky && sudo install -m755 /tmp/$name /opt/gaky/$name; }; \
     echo '$cron ${SSH_USER} /opt/gaky/$name' | sudo tee /etc/cron.d/gaky-${name%.sh} >/dev/null" \
  && echo "  [ok] $name on $host ($cron)"
}

echo "== Linux benign-noise generators =="
push_linux "$SOC_BOX"     it-asset-scan.sh        "0 */4 * * 1-5"
push_linux "$WEB_BOX"     finance-backup-read.sh  "30 2 * * *"
push_linux "$DEV_BOX"     dev-fetch-build-script.sh "15 * * * 1-5"
push_linux "$ADMIN_LINUX" admin-web-maintenance.sh  "0 */2 * * 1-5"

cat <<'EOF'

== Windows benign-noise generators (run on a DC or via your WinRM helper) ==
Copy the .ps1 files to C:\gaky\ on the target and register the tasks (as a suitable account):

  ad-inventory.ps1          -> admin/DC box, daily 09:30, a Domain Admin account:
    schtasks /create /tn "GAKY-AD-Inventory"  /tr "powershell -ep bypass -f C:\gaky\ad-inventory.ps1"          /sc daily  /st 09:30
  benign-service-install.ps1 -> any Win host, weekly, SYSTEM:
    schtasks /create /tn "GAKY-Updater-Svc"   /tr "powershell -ep bypass -f C:\gaky\benign-service-install.ps1" /sc weekly /d MON /st 03:00 /ru SYSTEM
  helpdesk-cshare-check.ps1 -> helpdesk box, every 3h, a helpdesk/support account:
    schtasks /create /tn "GAKY-Helpdesk-Check" /tr "powershell -ep bypass -f C:\gaky\helpdesk-cshare-check.ps1"  /sc hourly /mo 3
EOF
echo "done."
