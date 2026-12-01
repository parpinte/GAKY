<#
  apply-patches.ps1 — GAKY source patches to the GHOSTS Windows client (tag v9.0.0).
  Reconstructed from the ghosts-tier3-source-fixes memory + the exact v9.0.0 source.
  Idempotent: each replace no-ops once applied.

  1. BrowserFirefox.cs — pin the geckodriver service to the client dir so Selenium SKIPS
     Selenium Manager (which shelled out `cmd /c wmic ...` + `cmd /c geckodriver --version`
     on EVERY browse = ~118k cmd.exe/day, 98% of all cmd.exe). Chrome/Edge already pin it.
  2. BrowserFirefox.cs — cookies 2 (hard-block) -> 1 (allow). Blocking is a forensic tell and
     broke logins. (The persistent-profile change was REVERTED; fresh temp profile kept.)
  3. BrowserEdge.cs — it created a driver service on :295 then discarded it on :297; use it.

  Only ghosts.exe + ghosts.domain.dll change; everything else in bin\Release is NuGet.
#>
param([Parameter(Mandatory=$true)][string]$SrcRoot)  # e.g. C:\build\GHOSTS\src
$ErrorActionPreference = 'Stop'
$ff = Join-Path $SrcRoot 'Ghosts.Client.Windows\Handlers\BrowserFirefox.cs'
$ed = Join-Path $SrcRoot 'Ghosts.Client.Windows\Handlers\BrowserEdge.cs'

function Replace-Once($path, $find, $repl, $label) {
  $c = Get-Content -Raw $path
  if ($c.Contains($repl)) { Write-Host "[patch] $label already applied"; return }
  if (-not $c.Contains($find)) { throw "[patch] $label: anchor not found in $path (wrong version?)" }
  ($c -replace [regex]::Escape($find), $repl) | Set-Content -NoNewline -Encoding UTF8 $path
  Write-Host "[patch] $label applied"
}

# 1. Firefox: pin the driver service (matches Chrome/Edge)
Replace-Once $ff `
  '            var driver = new FirefoxDriver(options);' `
  ('            var service = FirefoxDriverService.CreateDefaultService(AppDomain.CurrentDomain.BaseDirectory);' + "`n" +
   '            service.HideCommandPromptWindow = true;' + "`n" +
   '            var driver = new FirefoxDriver(service, options);') `
  'Firefox driver-service pin'

# 2. Firefox: cookies 2 -> 1
Replace-Once $ff `
  '            options.SetPreference("permissions.default.cookies", 2);' `
  '            options.SetPreference("permissions.default.cookies", 1);' `
  'Firefox cookies=1'

# 3. Edge: use the created service
Replace-Once $ed `
  '            var driver = new EdgeDriver(options);' `
  '            var driver = new EdgeDriver(service, options);' `
  'Edge driver-service pin'

Write-Host "[patch] done."
