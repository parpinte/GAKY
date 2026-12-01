#!/usr/bin/env bash
# =============================================================================
# activate-windows.sh — MAK-activate every Windows VM in the GAKY range (+ Office)
# =============================================================================
# Runs from your Mac/control host. Talks to the Proxmox API and runs slmgr/ospp
# on each Windows guest via the QEMU guest agent (no WinRM/SSH — avoids fail2ban).
# Windows OS activation is intentionally MANUAL (not in the Ansible deploy); this
# script is the manual step. The boxes reach Microsoft's activation servers over
# the Ludus NAT, so MAK /ato works.
#
# USAGE:
#   export PVE_PASS='<proxmox password>'
#   export WIN11_MAK='XXXXX-XXXXX-XXXXX-XXXXX-XXXXX'     # Windows 11 Enterprise MAK (workstations)
#   export WINSRV_MAK='XXXXX-XXXXX-XXXXX-XXXXX-XXXXX'    # Windows Server MAK (DCs + member servers)
#   export OFFICE_MAK='XXXXXXXXXXXXXXXXXXXXXXXXX'        # Office LTSC 2024 MAK (optional, no dashes)
#   bash deploy-activation/activate-windows.sh
#
#   # options:
#   #   ONLY='GK-WS-FIN01,GK-DC01'   limit to these VM names (comma-separated)
#   #   SKIP_OFFICE=1                 skip Office activation
#   #   DRY_RUN=1                     show what would run, change nothing
#
# Defaults below match this range; override via env if they ever change.
# =============================================================================
set -uo pipefail

PVE_URL="${PVE_URL:-https://198.51.100.1:8006}"
PVE_USER="${PVE_USER:-root@pam}"
PVE_PASS="${PVE_PASS:?export PVE_PASS=<proxmox password>}"
PVE_NODE="${PVE_NODE:-proxmox02}"
RANGE_PREFIX="${RANGE_PREFIX:-YR-}"
WIN11_MAK="${WIN11_MAK:-}"
WINSRV_MAK="${WINSRV_MAK:-}"
OFFICE_MAK="${OFFICE_MAK:-}"
ONLY="${ONLY:-}"
SKIP_OFFICE="${SKIP_OFFICE:-0}"
DRY_RUN="${DRY_RUN:-0}"

if [ -z "$WIN11_MAK" ] && [ -z "$WINSRV_MAK" ]; then
  echo "ERROR: set at least one of WIN11_MAK / WINSRV_MAK (MAK keys)." >&2; exit 1
fi

PVE_URL="$PVE_URL" PVE_USER="$PVE_USER" PVE_PASS="$PVE_PASS" PVE_NODE="$PVE_NODE" \
RANGE_PREFIX="$RANGE_PREFIX" WIN11_MAK="$WIN11_MAK" WINSRV_MAK="$WINSRV_MAK" \
OFFICE_MAK="$OFFICE_MAK" ONLY="$ONLY" SKIP_OFFICE="$SKIP_OFFICE" DRY_RUN="$DRY_RUN" \
python3 - <<'PYEOF'
import os, ssl, json, time, base64, urllib.request, urllib.parse

URL=os.environ["PVE_URL"]; USER=os.environ["PVE_USER"]; PW=os.environ["PVE_PASS"]
NODE=os.environ["PVE_NODE"]; PREFIX=os.environ["RANGE_PREFIX"]
WIN11=os.environ["WIN11_MAK"]; WINSRV=os.environ["WINSRV_MAK"]; OFFICE=os.environ["OFFICE_MAK"]
ONLY=[x.strip() for x in os.environ["ONLY"].split(",") if x.strip()]
SKIP_OFFICE=os.environ["SKIP_OFFICE"]=="1"; DRY=os.environ["DRY_RUN"]=="1"
CTX=ssl.create_default_context(); CTX.check_hostname=False; CTX.verify_mode=ssl.CERT_NONE

import re
def req(path, data=None, headers=None, method=None):
    body=urllib.parse.urlencode(data, doseq=True).encode() if data is not None else None
    last=None
    for _attempt in range(3):   # retry transient API drops (e.g. 596 Broken pipe)
        try:
            r=urllib.request.Request(URL+path, data=body, headers=headers or {})
            if method: r.get_method=lambda: method
            with urllib.request.urlopen(r, context=CTX, timeout=60) as resp:
                return json.loads(resp.read().decode())
        except Exception as e:
            last=e; time.sleep(3)
    raise last

tk=req("/api2/json/access/ticket", {"username":USER,"password":PW})["data"]
H={"Cookie":"PVEAuthCookie="+tk["ticket"], "CSRFPreventionToken":tk["CSRFPreventionToken"]}

def _clean(s):
    # drop the PowerShell CLIXML progress-stream preamble so captions/output are readable
    return re.sub(r"#< CLIXML.*?</Objs>", "", s, flags=re.S).strip()

def ps_exec(vmid, script, wait=180):
    """Run PowerShell on a Windows guest via the QEMU agent; return cleaned stdout+stderr.
    Resilient: any API/agent error (incl. a non-Windows guest with no powershell) returns ''
    so one bad VM can never abort the whole run."""
    script="$ProgressPreference='SilentlyContinue';"+script   # kill the CLIXML progress noise
    enc=base64.b64encode(script.encode("utf-16-le")).decode()
    try:
        pid=req(f"/api2/json/nodes/{NODE}/qemu/{vmid}/agent/exec",
                {"command":["powershell","-NoProfile","-EncodedCommand",enc]}, H, "POST")["data"]["pid"]
    except Exception:
        return ""   # guest agent not answering / no powershell (Linux) -> skip
    for _ in range(wait//2):
        time.sleep(2)
        try:
            st=req(f"/api2/json/nodes/{NODE}/qemu/{vmid}/agent/exec-status?pid={pid}", headers=H)["data"]
        except Exception:
            continue   # transient; keep polling
        if st.get("exited"): return _clean((st.get("out-data") or "")+(st.get("err-data") or ""))
    return "(timeout)"

# ---- discover Windows VMs in the range ----
vms=[v for v in req(f"/api2/json/nodes/{NODE}/qemu", headers=H)["data"]
     if (v.get("name") or "").startswith(PREFIX) and v.get("status")=="running"]
if ONLY: vms=[v for v in vms if v["name"] in ONLY]
vms.sort(key=lambda v: v["name"])

print(f"Scanning {len(vms)} running {PREFIX}* VMs for Windows...\n")
for v in vms:
    vmid, name = v["vmid"], v["name"]
    # classify by live OS caption (most reliable); non-Windows guests error out -> skip
    cap=ps_exec(vmid, "(Get-CimInstance Win32_OperatingSystem).Caption", wait=40).strip()
    if "Windows" not in cap:
        continue  # Linux/other guest or agent not answering
    is_server = "Server" in cap
    key = WINSRV if is_server else WIN11
    kind = "server" if is_server else "client"
    print(f"=== {name} (vmid {vmid}) — {cap} [{kind}] ===")
    if not key:
        print(f"  ! no {kind} MAK provided (set {'WINSRV_MAK' if is_server else 'WIN11_MAK'}); skipping OS activation")
    else:
        if DRY:
            print(f"  DRY: slmgr /ipk {key[:5]}..... ; slmgr /ato")
        else:
            ps=(f"$ErrorActionPreference='Continue';"
                f"cscript //B //Nologo $env:windir\\System32\\slmgr.vbs /ipk {key} | Out-Null;"
                f"Start-Sleep 3;"
                f"cscript //B //Nologo $env:windir\\System32\\slmgr.vbs /ato | Out-Null;"
                f"Start-Sleep 5;"
                f"$s=cscript //B //Nologo $env:windir\\System32\\slmgr.vbs /dli;"
                f"($s | Select-String 'License Status','Error') -join '; '")
            out=ps_exec(vmid, ps, wait=120).strip()
            print(f"  OS: {out or '(no status returned)'}")

    # ---- Office (if installed + a key given) ----
    if OFFICE and not SKIP_OFFICE:
        office_ps=(r"$o=Get-ChildItem 'C:\Program Files\Microsoft Office','C:\Program Files (x86)\Microsoft Office' -Recurse -Filter ospp.vbs -ErrorAction SilentlyContinue | Select-Object -First 1;"
                   r"if(-not $o){'no-office'}else{"
                   fr"cscript //B //Nologo $($o.FullName) /inpkey:{OFFICE} | Out-Null; Start-Sleep 3;"
                   r"$r=cscript //B //Nologo $($o.FullName) /act; ($r | Select-String 'successful','ERROR','Office') -join '; '}")
        if DRY:
            print(f"  DRY: ospp.vbs /inpkey:{OFFICE[:5]}..... /act")
        else:
            oout=ps_exec(vmid, office_ps, wait=120).strip()
            print(f"  Office: {oout or '(no status)'}")
    print()

print("Done. Re-run any box that shows 'Error' or '(timeout)'. 'Licensed' = activated.")
PYEOF
