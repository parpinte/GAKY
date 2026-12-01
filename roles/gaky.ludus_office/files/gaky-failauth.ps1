# gaky-failauth.ps1 — generate ONE benign failed network logon (Security EID 4625), as if a user
# mistyped their password, WITHOUT putting any credential on a process command line (unlike
# `net use \\srv\share /user:<name> <pass>`, which the dataset-realism audit flagged as artificial
# and which also risked locking the box's own autologon persona).
#
# Uses a deliberately-WRONG, random password (never the real secret), a SINGLE attempt, logon
# type 3 (network). The generator calls this rarely and rate-limits it per persona, so it never
# approaches the account-lockout threshold. See the realism audit (remediation #5).
param(
  [string]$Account = $env:USERNAME,
  [string]$Domain  = $(if ($env:USERDNSDOMAIN) { $env:USERDNSDOMAIN } else { $env:USERDOMAIN })
)
Add-Type -Namespace Gaky -Name Auth -MemberDefinition @"
[System.Runtime.InteropServices.DllImport("advapi32.dll", SetLastError=true)]
public static extern bool LogonUser(string user, string domain, string pass, int type, int provider, out System.IntPtr token);
"@
$tok = [IntPtr]::Zero
$wrong = 'x' + (Get-Random -Maximum 2147483647) + '!q'   # random, deliberately wrong (not the real password)
# LOGON32_LOGON_NETWORK = 3, LOGON32_PROVIDER_DEFAULT = 0  -> emits one 4625, then exits
[void][Gaky.Auth]::LogonUser($Account, $Domain, $wrong, 3, 0, [ref]$tok)
