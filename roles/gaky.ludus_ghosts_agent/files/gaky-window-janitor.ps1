# gaky-window-janitor.ps1 — keep GHOSTS-driven app windows from piling up.
#
# WHY: GHOSTS opens documents (explorer -> WINWORD/EXCEL/POWERPNT) and drives Outlook, but
# nothing ever CLOSES them. Modern Office is SDI: one WINWORD.EXE process hosts many top-level
# document windows, and Outlook leaks a read/compose "inspector" window per action. Over a day a
# persona accumulates 10+ Office/Outlook windows (and the matching open-handle noise). The guest
# agent runs in session 0 and cannot see the interactive user's windows, so this MUST run inside
# the persona's own session — it is launched by a per-logon scheduled task, exactly like the
# Redemption nag watcher.
#
# Modes:
#   (default)        loop forever; every $LoopSeconds close Office doc windows older than
#                    $MaxAgeMin and surplus/stale Outlook windows. The guaranteed cap.
#   -Once            run a single janitor pass and exit (used for immediate live cleanup).
#   -OnceTitle <s>   close NOW any Office window whose title contains <s> (used by the document
#                    activity to close the file it just opened after a realistic dwell).
param(
  [switch]$Once,
  [switch]$Count,                      # write a window inventory to $CountTo and exit (verification)
  [string]$CountTo = 'C:\ProgramData\GAKY\wincount.txt',
  [string]$OnceTitle = '',
  [int]$MaxAgeMin = 7,                 # a document left open longer than this = "finished reading", close it
  [int]$OutlookInspectorAgeMin = 3,    # a compose/read window older than this is a leak, close it
  [int]$LoopSeconds = 90
)

Add-Type @"
using System;using System.Text;using System.Runtime.InteropServices;
public class WJ {
 public delegate bool EP(IntPtr h, IntPtr l);
 [DllImport("user32.dll")] public static extern bool EnumWindows(EP cb, IntPtr l);
 [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr h, EP cb, IntPtr l);
 [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
 [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
 [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassName(IntPtr h, StringBuilder s, int n);
 [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
 [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
 [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
}
"@
$WM_CLOSE = 0x0010
$BM_CLICK = 0x00F5

function WText($h){ $sb=New-Object Text.StringBuilder 512; [void][WJ]::GetWindowText($h,$sb,512); $sb.ToString() }
function WClass($h){ $sb=New-Object Text.StringBuilder 256; [void][WJ]::GetClassName($h,$sb,256); $sb.ToString() }
function WPid($h){ $p=0; [void][WJ]::GetWindowThreadProcessId($h,[ref]$p); [int]$p }
function TopWins {
  $a=New-Object Collections.ArrayList
  $cb=[WJ+EP]{ param($h,$l) [void]$a.Add($h); return $true }
  [void][WJ]::EnumWindows($cb,[IntPtr]::Zero); return @($a.ToArray())
}
function ChildWins($p){
  $a=New-Object Collections.ArrayList
  $cb=[WJ+EP]{ param($h,$l) [void]$a.Add($h); return $true }
  [void][WJ]::EnumChildWindows($p,$cb,[IntPtr]::Zero); return @($a.ToArray())
}

# Build a pid -> process-name map (cheap, refreshed each pass).
function PidNames {
  $m=@{}
  foreach($p in (Get-Process -ErrorAction SilentlyContinue)){ $m[$p.Id]=$p.ProcessName.ToUpper() }
  return $m
}

# After we ask a window to close, Office may raise "Save changes?" (#32770). The files are
# throwaway template copies / already-sent mail, so always answer DON'T SAVE / NO so nothing stalls.
function DismissSavePrompts {
  param([int]$Sweeps=6)
  # Closing many documents at once raises "Save changes?" dialogs in waves, so sweep repeatedly.
  for($s=0; $s -lt $Sweeps; $s++){
    Start-Sleep -Milliseconds 500
    foreach($h in (TopWins)){
      if(-not [WJ]::IsWindowVisible($h)){ continue }
      if((WClass $h) -ne '#32770'){ continue }
      $txt = (WText $h)
      $isSave = $false
      $btnDontSave=[IntPtr]::Zero; $btnNo=[IntPtr]::Zero
      foreach($c in (ChildWins $h)){
        if((WClass $c) -ne 'Button'){ continue }
        $bt=(WText $c)
        if($bt -match "Save|enregistr"){ $isSave=$true }
        if($bt -match "Don'?t\s*Save|Ne pas enregistrer"){ $btnDontSave=$c }
        elseif($bt -match "^\&?No$|^\&?Non$"){ $btnNo=$c }
      }
      if($txt -match "Save|enregistr"){ $isSave=$true }
      if($isSave){
        $target = if($btnDontSave -ne [IntPtr]::Zero){ $btnDontSave } elseif($btnNo -ne [IntPtr]::Zero){ $btnNo } else { [IntPtr]::Zero }
        if($target -ne [IntPtr]::Zero){ [void][WJ]::SendMessage($target,$BM_CLICK,[IntPtr]::Zero,[IntPtr]::Zero) }
      }
    }
  }
}

function CloseWin($h){ [void][WJ]::PostMessage($h,$WM_CLOSE,[IntPtr]::Zero,[IntPtr]::Zero) }

$DOC_PROCS = @('WINWORD','EXCEL','POWERPNT','MSACCESS','VISIO','WINPROJ')

# ---- verification: inventory visible top-level windows per app (runs in the user session) ----
if($Count){
  $names=PidNames
  $apps=$DOC_PROCS + @('OUTLOOK','FIREFOX','CHROME')
  $rows=@()
  foreach($h in (TopWins)){
    if(-not [WJ]::IsWindowVisible($h)){ continue }
    $t=(WText $h); if(-not $t){ continue }
    $pn=$names[(WPid $h)]
    if($apps -contains $pn){ $rows += [pscustomobject]@{ Proc=$pn; Title=$t } }
  }
  $out=@("=== window inventory $(Get-Date -Format s) (user=$env:USERNAME) ===")
  $out += ($rows | Group-Object Proc | ForEach-Object { "{0,-10} windows={1}" -f $_.Name,$_.Count })
  $out += "--- titles ---"
  $out += ($rows | ForEach-Object { "[{0}] {1}" -f $_.Proc,$_.Title })
  $dir=Split-Path $CountTo; if(-not (Test-Path $dir)){ New-Item -ItemType Directory -Force $dir | Out-Null }
  $out | Set-Content -Encoding UTF8 $CountTo
  exit 0
}

# ---- one-shot: close by title substring (document activity self-close) ----
if($OnceTitle){
  $needle=$OnceTitle.ToLower()
  $names=PidNames
  foreach($h in (TopWins)){
    if(-not [WJ]::IsWindowVisible($h)){ continue }
    $t=(WText $h); if(-not $t){ continue }
    $pn=$names[(WPid $h)]
    if($DOC_PROCS -notcontains $pn){ continue }
    if($t.ToLower().Contains($needle)){ CloseWin $h }
  }
  DismissSavePrompts
  exit 0
}

# ---- janitor pass ----
$seen=@{}   # hwnd(int) -> first-seen DateTime (survives across loop iterations)
function Pass {
  param([int]$DocAge=$MaxAgeMin, [int]$InspAge=$OutlookInspectorAgeMin)
  $now=Get-Date
  $names=PidNames
  $live=@{}
  $wins=@()
  foreach($h in (TopWins)){
    if(-not [WJ]::IsWindowVisible($h)){ continue }
    $t=(WText $h); if(-not $t){ continue }
    $pn=$names[(WPid $h)]
    if(-not $pn){ continue }
    $key=[int]$h
    $live[$key]=$true
    if(-not $seen.ContainsKey($key)){ $seen[$key]=$now }
    $wins += [pscustomobject]@{ H=$h; Title=$t; Proc=$pn; Age=([int]($now-$seen[$key]).TotalMinutes) }
  }
  # prune hwnds that no longer exist
  foreach($k in @($seen.Keys)){ if(-not $live.ContainsKey($k)){ $seen.Remove($k) } }

  $closedAny=$false
  # Office documents: close anything idle at least DocAge minutes
  foreach($w in ($wins | Where-Object { $DOC_PROCS -contains $_.Proc })){
    if($w.Age -ge $DocAge){ CloseWin $w.H; $closedAny=$true }
  }
  # Outlook: keep ONE explorer (the main "... - Outlook" window), close older explorers +
  # every read/compose inspector at least InspAge minutes old.
  $ol=@($wins | Where-Object { $_.Proc -eq 'OUTLOOK' })
  $explorers=@($ol | Where-Object { $_.Title -match ' - Outlook$' } | Sort-Object Age)   # newest first
  $inspectors=@($ol | Where-Object { $_.Title -notmatch ' - Outlook$' })
  for($i=1; $i -lt $explorers.Count; $i++){ CloseWin $explorers[$i].H; $closedAny=$true }   # keep [0]
  foreach($w in $inspectors){ if($w.Age -ge $InspAge){ CloseWin $w.H; $closedAny=$true } }

  if($closedAny){ DismissSavePrompts }
}

# -Once is an immediate cleanup: close everything now (age 0), since a single pass has no history.
if($Once){ Pass -DocAge 0 -InspAge 0; exit 0 }
while($true){ try { Pass } catch {}; Start-Sleep -Seconds $LoopSeconds }
