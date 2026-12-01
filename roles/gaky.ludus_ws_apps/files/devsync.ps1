# devsync.ps1 — realistic developer "sync my work" helper (Windows).
# Runs PLAIN git (clone/pull/commit/push) against origin, using the git credential store
# (.git-credentials) for auth — NO inline password, NO -EncodedCommand/base64 wrapper. Invoked
# by the GHOSTS/n8n code activity so the SIEM sees ordinary git.exe child processes.
#
# The actual file CONTENT is the model-drafted code passed as -ContentB64 (base64 UTF8) and is
# written to a realistic repo-relative path (-PathRel, e.g. api/orders/service.py). Previously
# this wrote a 4-line "def run(): return True" stub and discarded the model code, so every push
# was identical — -ContentB64 fixes that. Re-using a stable -PathRel across runs produces real
# evolving diffs; a fresh path adds a new module.
param(
  [Parameter(Mandatory=$true)][string]$Owner,
  [Parameter(Mandatory=$true)][string]$Repo,
  [string]$PathRel = ("modules/mod_" + (Get-Date -Format yyyyMMdd) + "_" + (Get-Random -Maximum 1000000) + ".py"),
  [string]$Msg  = "Update module",
  [string]$ContentB64 = ""
)
$ErrorActionPreference = 'SilentlyContinue'
$env:GIT_TERMINAL_PROMPT = '0'
$git = 'C:\Program Files\Git\cmd\git.exe'
if (-not (Test-Path $git)) { $git = 'git' }
$remote = "http://git.gaky.eu:3000/$Owner/$Repo.git"
$dir    = Join-Path $env:USERPROFILE ("dev\" + $Repo)
if (-not (Test-Path (Join-Path $dir '.git'))) {
  Remove-Item $dir -Recurse -Force -ErrorAction SilentlyContinue
  & $git clone -q $remote $dir
}
Set-Location $dir
& $git remote set-url origin $remote          # ensure a clean URL (no embedded secret)
& $git pull -q --rebase origin 2>$null
$rel  = ($PathRel -replace '\\','/').TrimStart('/')
$file = Join-Path $dir ($rel -replace '/','\')
$sub  = Split-Path $file -Parent
New-Item -ItemType Directory -Force $sub | Out-Null
if ($ContentB64) {
  $txt = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($ContentB64))
  [IO.File]::WriteAllText($file, $txt)
} else {
  [IO.File]::WriteAllText($file, "# $rel`r`n# $Msg`r`n`r`ndef run():`r`n    return True`r`n")
}
& $git add -A
& $git commit -q -m $Msg
for ($i = 0; $i -lt 3; $i++) {
  & $git pull -q --rebase origin 2>$null
  & $git push -q origin HEAD
  if ($LASTEXITCODE -eq 0) { break }
  Start-Sleep 2
}
