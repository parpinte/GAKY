# ============================================================================
# Push the Wazuh agent to every WINDOWS workstation, using svc_wksadmin.
# svc_wksadmin is local admin on all workstations (member of GG_WorkstationAdmins),
# so it can WinRM in and install remotely. It is NOT admin on DC01 - install the
# agent on DC01 locally (see the bottom of this file).
#
# RUN FROM: DC01 or the ADMIN box (anything domain-joined with WinRM to the targets).
#   powershell -ExecutionPolicy Bypass -File .\push-wazuh-agents-windows.ps1
# ============================================================================

$Manager = "10.12.40.11"
$MsiUrl  = "https://packages.wazuh.com/4.x/windows/wazuh-agent-4.14.6-1.msi"

# Windows workstations where svc_wksadmin is local admin (NetBIOS names from range-config):
$Workstations = @("ADMIN","HELPDSK","DEV-WIN-1","HR-1","HR-USER","HR-2","SF-1","SF-2")

# Prompt once for the svc_wksadmin password (don't hardcode it).
$cred = Get-Credential -UserName "GAKY\svc_wksadmin" -Message "Password for svc_wksadmin"

$install = {
    param($mgr, $msi)
    $tmp = "C:\Windows\Temp\wazuh-agent.msi"
    Invoke-WebRequest -Uri $msi -OutFile $tmp -UseBasicParsing
    # /q silent; agent name = the box's own hostname so it shows up cleanly in the dashboard
    $args = "/i `"$tmp`" /q WAZUH_MANAGER=$mgr WAZUH_REGISTRATION_SERVER=$mgr " +
            "WAZUH_AGENT_NAME=$env:COMPUTERNAME WAZUH_AGENT_GROUP=default"
    Start-Process msiexec.exe -Wait -ArgumentList $args
    Start-Sleep -Seconds 5
    Start-Service WazuhSvc -ErrorAction SilentlyContinue
    Set-Service  WazuhSvc -StartupType Automatic
    "{0}: {1}" -f $env:COMPUTERNAME, (Get-Service WazuhSvc).Status
}

foreach ($ws in $Workstations) {
    Write-Host "== $ws ==" -ForegroundColor Cyan
    try {
        Invoke-Command -ComputerName $ws -Credential $cred -ScriptBlock $install `
                       -ArgumentList $Manager, $MsiUrl -ErrorAction Stop
    } catch {
        Write-Warning "$ws FAILED: $($_.Exception.Message)"
    }
}

Write-Host ""
Write-Host "DC01 is not covered by svc_wksadmin (no local admin on a DC)." -ForegroundColor Yellow
Write-Host "Install on DC01 locally, in an elevated PowerShell ON DC01:" -ForegroundColor Yellow
Write-Host @"
  Invoke-WebRequest $MsiUrl -OutFile C:\Windows\Temp\wazuh-agent.msi -UseBasicParsing
  msiexec.exe /i C:\Windows\Temp\wazuh-agent.msi /q WAZUH_MANAGER=$Manager `
    WAZUH_REGISTRATION_SERVER=$Manager WAZUH_AGENT_NAME=DC01 WAZUH_AGENT_GROUP=default
  Start-Service WazuhSvc
"@
