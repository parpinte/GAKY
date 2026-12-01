# BEN-19 / Wazuh 100253: an admin running a routine AD inventory with the native ActiveDirectory
# cmdlets. Same domain-enumeration shape (4104 script block, bulk Get-ADUser/Computer) as the
# attacker's PowerView run (ATK-19), but legit cmdlets from an admin account -> benign false positive.
# Run on an admin/DC box as a domain admin on a daily schedule.
$ErrorActionPreference = 'SilentlyContinue'
Start-Sleep -Seconds (Get-Random -Maximum 1800)
Import-Module ActiveDirectory
$log = "C:\gaky\ad-inventory.log"; New-Item -ItemType Directory -Force -Path C:\gaky | Out-Null
"[{0:u}] routine AD inventory" -f (Get-Date) | Out-File -Append $log
Get-ADUser     -Filter * -Properties Department,Title | Select SamAccountName,Department,Title | Out-File -Append $log
Get-ADComputer -Filter * -Properties OperatingSystem | Select Name,OperatingSystem               | Out-File -Append $log
Get-ADGroup    -Filter * | Select Name                                                           | Out-File -Append $log
Get-ADGroupMember -Identity "Domain Admins" | Select name                                        | Out-File -Append $log
"[{0:u}] inventory complete" -f (Get-Date) | Out-File -Append $log
