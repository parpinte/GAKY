# BEN-13 / Wazuh 100254: helpdesk/backup legitimately accessing a workstation C$ admin share for
# support (checking free space, pushing a fix, reading a log). Produces the same 5140/admin-share
# access as the attacker's Finance exfil (ATK-13) -- but from a helpdesk account to a non-Finance
# host for a benign purpose -> benign false positive.
# Run on a helpdesk box as a helpdesk/support account, every few hours.
$ErrorActionPreference = 'SilentlyContinue'
Start-Sleep -Seconds (Get-Random -Maximum 1200)
$log = "C:\gaky\helpdesk.log"; New-Item -ItemType Directory -Force -Path C:\gaky | Out-Null
# rotate across ordinary workstations (NOT the Finance host) for routine support
$targets = @("HQ-WS-IT01","HQ-WS-HR01","HQ-WS-DEV01","HQ-WS-SOC01")
$t = $targets | Get-Random
$unc = "\\$t\C$"
"[{0:u}] helpdesk support check on {1}" -f (Get-Date), $t | Out-File -Append $log
Get-ChildItem "$unc\Windows\Temp" -ErrorAction SilentlyContinue | Select -First 5 Name | Out-File -Append $log
Get-ChildItem "$unc\Users" -ErrorAction SilentlyContinue | Select Name | Out-File -Append $log
(Get-PSDrive -Name ($unc) -ErrorAction SilentlyContinue) | Out-Null
"[{0:u}] helpdesk check complete" -f (Get-Date) | Out-File -Append $log
