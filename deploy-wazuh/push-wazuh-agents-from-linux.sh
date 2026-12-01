#!/usr/bin/env bash
# ============================================================================
# Install the Wazuh agent on every Windows WORKSTATION, FROM a Linux box,
# using svc_wksadmin over WinRM (no domain-joined Windows box needed).
#
# svc_wksadmin is local admin on all workstations (GG_WorkstationAdmins), so it
# can WinRM in. Creds are embedded below (LAB ONLY).
#
# Run on a Linux box that can reach VLAN 10/30/50/60 (e.g. GK-soc-1 or Kali):
#     chmod +x push-wazuh-agents-from-linux.sh
#     ./push-wazuh-agents-from-linux.sh
# ============================================================================
set -uo pipefail

# ---- svc_wksadmin credentials (LAB) ----
SVC_USER="GAKY\\svc_wksadmin"
SVC_PASS="Wks@dminGaky2026!"

MANAGER="${MANAGER:-10.12.40.11}"
MSI_URL="${MSI_URL:-https://packages.wazuh.com/4.x/windows/wazuh-agent-4.14.6-1.msi}"

echo "[*] Ensuring pip is present..."
if ! python3 -m pip --version >/dev/null 2>&1; then
  sudo apt-get update -qq && sudo apt-get install -y -qq python3-pip
fi
echo "[*] Installing pywinrm..."
python3 -m pip install -q --break-system-packages pywinrm 2>/dev/null \
  || python3 -m pip install -q --user pywinrm

SVC_USER="$SVC_USER" SVC_PASS="$SVC_PASS" MANAGER="$MANAGER" MSI_URL="$MSI_URL" python3 - <<'PY'
import os, winrm

user    = os.environ["SVC_USER"]
passwd  = os.environ["SVC_PASS"]
manager = os.environ["MANAGER"]
msi     = os.environ["MSI_URL"]
print(f"[*] Using {user} -> manager {manager}")

# Windows workstations where svc_wksadmin is local admin (IP, label).
# (DC01 excluded - svc_wksadmin is NOT admin on a domain controller.)
workstations = [
    ("10.12.10.21", "ADMIN"),
    ("10.12.10.22", "HELPDSK"),
    ("10.12.30.14", "DEV-WIN-1"),
    ("10.12.50.11", "HR-1"),
    ("10.12.50.12", "HR-USER"),
    ("10.12.50.13", "HR-2"),
    ("10.12.60.11", "SF-1"),
    ("10.12.60.12", "SF-2"),
]

ps = r'''
$ErrorActionPreference = 'Stop'
$m   = "%s"
$url = "%s"
$tmp = "C:\Windows\Temp\wazuh-agent.msi"
if (Get-Service WazuhSvc -ErrorAction SilentlyContinue) {
    "ALREADY INSTALLED on $env:COMPUTERNAME"; exit 0
}
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Invoke-WebRequest -Uri $url -OutFile $tmp -UseBasicParsing
Start-Process msiexec.exe -Wait -ArgumentList "/i `"$tmp`" /qn WAZUH_MANAGER=$m WAZUH_REGISTRATION_SERVER=$m WAZUH_AGENT_NAME=$env:COMPUTERNAME WAZUH_AGENT_GROUP=default"
Start-Sleep -Seconds 5
Start-Service WazuhSvc
Set-Service  WazuhSvc -StartupType Automatic
"$env:COMPUTERNAME : $((Get-Service WazuhSvc).Status)"
''' % (manager, msi)

ok = fail = 0
for ip, name in workstations:
    print(f"\n== {name} ({ip}) ==")
    try:
        s = winrm.Session(f"http://{ip}:5985/wsman",
                          auth=(user, passwd),
                          transport="ntlm", server_cert_validation="ignore")
        r = s.run_ps(ps)
        out = (r.std_out or b"").decode(errors="replace").strip()
        err = (r.std_err or b"").decode(errors="replace").strip()
        if r.status_code == 0:
            print("  OK:", out); ok += 1
        else:
            print("  FAILED (rc%d):" % r.status_code, err or out); fail += 1
    except Exception as e:
        print("  ERROR:", e); fail += 1

print(f"\n[=] Done. success={ok} failed={fail}")
print("    DC01 needs a Domain Admin (svc_wksadmin can't admin a DC) - install it locally on DC01.")
print("    Verify on the manager: sudo /var/ossec/bin/agent_control -l")
PY
