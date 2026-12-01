<#
  workday.ps1 — GAKY "Missing Human" workday simulation (Tier-1 realism).
  Reconstructed from the ghosts-tier3-source-fixes memory. Installs:
   1. The SyncForegroundPolicy registry fix so autologon yields 4624 Logon Type 2
      (interactive) instead of Type 11 (CachedInteractive). Winlogon otherwise runs before
      the network is up and falls back to cached creds -> type 11, which both misses the
      AD detections (they key on type 2) and hands a classifier a free benign marker.
   2. Three SYSTEM scheduled tasks that drive a daily logon/logoff cycle so the box shows a
      real interactive session lifecycle (4624 t2 / 4647 / 4608 / explorer-parented apps):
        GAKY-Workday-Start (morning): re-arm autologon, reboot -> persona logs in.
        GAKY-Workday-End   (evening): disable autologon, log off the console -> logon screen.
        GAKY-Workday-Watchdog (hourly): if no console session and uptime > 15 min, re-arm+reboot
                                        (so a failed morning reboot doesn't cost a whole day).
  Params let the role stagger start/end per host (range TZ = Europe/Brussels).
  Requires autologon already configured (DefaultUserName/DefaultPassword in Winlogon);
  the agent role sets those when ghosts_win_autologon is true.
#>
param(
  [string]$StartTime = "08:00",   # HH:mm local; role staggers per host 07:25-08:20
  [string]$EndTime   = "17:30",   # HH:mm local; role staggers per host 17:05-18:10
  [string]$AutologonUser = "",    # informational; re-arm reads the stored DefaultUserName
  [int]$StartRandomDelayMin = 45,
  [int]$EndRandomDelayMin   = 75
)
$ErrorActionPreference = 'Stop'
$WL = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon'
$POL = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\CurrentVersion\Winlogon'

# --- 1. SyncForegroundPolicy: make Winlogon WAIT for the DC so autologon = type 2 ---
New-Item -Path $POL -Force | Out-Null
Set-ItemProperty -Path $POL -Name 'SyncForegroundPolicy' -Type DWord -Value 1
Set-ItemProperty -Path $POL -Name 'GpNetworkStartTimeoutPolicyValue' -Type DWord -Value 60

# --- helper: register a SYSTEM daily task with a native RandomDelay ---
function Register-DailyTask($Name, $Time, $RandMin, $PsCommand) {
  $action  = New-ScheduledTaskAction -Execute 'powershell.exe' `
             -Argument "-NoProfile -ExecutionPolicy Bypass -Command `"$PsCommand`""
  $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At $Time
  $trigger.RandomDelay = (New-TimeSpan -Minutes $RandMin)
  $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
  $settings  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
  Register-ScheduledTask -TaskName $Name -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
}

# Morning: re-arm autologon then reboot so the persona logs in interactively.
$startCmd = "Set-ItemProperty -Path '$WL' -Name AutoAdminLogon -Value 1; Start-Sleep 3; shutdown /r /t 5 /f"
Register-DailyTask 'GAKY-Workday-Start' $StartTime $StartRandomDelayMin $startCmd

# Evening: disable autologon and log off the active console session -> box sits at logon screen.
$endCmd = "Set-ItemProperty -Path '$WL' -Name AutoAdminLogon -Value 0; " +
          "`$s=(quser 2>`$null | Select-String 'console'); if(`$s){ `$id=(`$s -split '\\s+')[2]; logoff `$id }"
Register-DailyTask 'GAKY-Workday-End' $EndTime $EndRandomDelayMin $endCmd

# Watchdog: hourly self-heal if there's no console session and the box has been up > 15 min.
$wd = "`$up=(Get-Date)-(gcim Win32_OperatingSystem).LastBootUpTime; " +
      "`$c=(quser 2>`$null | Select-String 'console'); " +
      "if(-not `$c -and `$up.TotalMinutes -gt 15){ Set-ItemProperty -Path '$WL' -Name AutoAdminLogon -Value 1; shutdown /r /t 5 /f }"
$wdAction  = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -Command `"$wd`""
$wdTrigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Hours 1) -RepetitionDuration ([TimeSpan]::MaxValue)
$wdPrincipal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
Register-ScheduledTask -TaskName 'GAKY-Workday-Watchdog' -Action $wdAction -Trigger $wdTrigger -Principal $wdPrincipal -Force | Out-Null

Write-Host "workday tasks installed (start=$StartTime end=$EndTime); SyncForegroundPolicy set."
