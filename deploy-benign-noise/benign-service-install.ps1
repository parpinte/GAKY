# BEN-16 / Wazuh 100251: a legitimate software updater installing (then removing) a Windows service.
# Produces the same "new service installed" event (7045/4697) as the GodPotato persistence (ATK-16),
# but the binary lives in Program Files (packaged software), not Users\Public or Windows\Temp.
# Run weekly on any Windows host. Simulates an updater service lifecycle; cleans up after itself.
$ErrorActionPreference = 'SilentlyContinue'
Start-Sleep -Seconds (Get-Random -Maximum 600)
$dir = "C:\Program Files\GakyUpdater"; New-Item -ItemType Directory -Force -Path $dir | Out-Null
$bin = Join-Path $dir "GakyUpdater.exe"
Copy-Item "C:\Windows\System32\svchost.exe" $bin -Force          # a real signed exe standing in for an updater
$svc = "GakyUpdateSvc"
sc.exe create $svc start= demand binPath= "`"$bin`"" DisplayName= "GAKY Software Update Service" | Out-Null
Start-Sleep -Seconds 5
sc.exe delete $svc | Out-Null                                    # updater removes its transient service
Remove-Item $dir -Recurse -Force
"[{0:u}] benign updater service lifecycle complete" -f (Get-Date) | Out-File -Append C:\gaky\benign-svc.log
