# gaky-docgen.ps1 — write LLM-generated CONTENT into a copied Office template, WITHOUT Office
# automation (no COM / no WINWORD /Automation -Embedding fingerprint). Office files are OpenXML
# ZIP packages, so we edit the main part's XML directly. The result is a real .docx/.xlsx/.pptx
# whose body is the model's text, opened afterwards via explorer.exe (-> WINWORD child of
# explorer, like a human double-click). Previously the document activity copied one of three
# STATIC templates and threw the model text away, so every file read identically — this fixes it.
param(
  [Parameter(Mandatory=$true)][string]$Template,
  [Parameter(Mandatory=$true)][string]$Out,
  [Parameter(Mandatory=$true)][string]$ContentB64,   # base64(UTF8) of the document body text
  [string]$TitleB64 = '',                            # optional base64(UTF8) heading / sheet title
  [ValidateSet('Word','Excel','PowerPoint')][string]$Kind = 'Word'
)
$ErrorActionPreference = 'Stop'
function Dec($b){ if(-not $b){return ''}; [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($b)) }
function Esc($s){ ($s -replace '&','&amp;' -replace '<','&lt;' -replace '>','&gt;' -replace '"','&quot;') }

$content = Dec $ContentB64
$title   = Dec $TitleB64
$lines   = @($content -split "`r?`n" | ForEach-Object { $_.TrimEnd() } | Where-Object { $_ -ne '' })
if($lines.Count -eq 0){ $lines = @('(no content)') }

Copy-Item -LiteralPath $Template -Destination $Out -Force
Add-Type -AssemblyName System.IO.Compression.FileSystem

$zip = [IO.Compression.ZipFile]::Open($Out,'Update')
try {
  function ReadEntry($zip,$name){
    $e=$zip.GetEntry($name); if(-not $e){ return $null }
    $sr=New-Object IO.StreamReader($e.Open()); $t=$sr.ReadToEnd(); $sr.Dispose(); return $t
  }
  function WriteEntry($zip,$name,$xml){
    $e=$zip.GetEntry($name); if($e){ $e.Delete() }
    $n=$zip.CreateEntry($name)
    $s=$n.Open(); $sw=New-Object IO.StreamWriter($s,(New-Object Text.UTF8Encoding($false)))
    $sw.Write($xml); $sw.Flush(); $sw.Dispose()
  }

  if($Kind -eq 'Word'){
    $name='word/document.xml'; $xml=ReadEntry $zip $name
    if($xml){
      # preserve the section properties (page size/margins) that live at the end of the body
      $sect=''; $m=[regex]::Match($xml,'<w:sectPr[\s\S]*?</w:sectPr>'); if($m.Success){ $sect=$m.Value }
      $body=''
      if($title){ $body += '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="32"/></w:rPr><w:t xml:space="preserve">'+(Esc $title)+'</w:t></w:r></w:p>' }
      foreach($ln in $lines){ $body += '<w:p><w:r><w:t xml:space="preserve">'+(Esc $ln)+'</w:t></w:r></w:p>' }
      $newBody='<w:body>'+$body+$sect+'</w:body>'
      $xml=[regex]::Replace($xml,'<w:body>[\s\S]*</w:body>',{ param($x) $newBody })
      WriteEntry $zip $name $xml
    }
  }
  elseif($Kind -eq 'Excel'){
    $name='xl/worksheets/sheet1.xml'; $xml=ReadEntry $zip $name
    if($xml){
      $rows=''; $r=1
      if($title){ $rows += '<row r="'+$r+'"><c r="A'+$r+'" t="inlineStr"><is><t xml:space="preserve">'+(Esc $title)+'</t></is></c></row>'; $r++ }
      foreach($ln in $lines){
        # split a line on 2+ spaces, tabs, pipes or semicolons into columns (so figures land in cells)
        $cols=@($ln -split '\t|\s{2,}|\s*\|\s*|\s*;\s*' | Where-Object { $_ -ne '' })
        if($cols.Count -eq 0){ $cols=@($ln) }
        $cells=''; $ci=0
        foreach($col in $cols){
          $colLetter=[char](65+$ci); if($ci -gt 25){ $colLetter='A'+[char](65+($ci-26)) }
          $cells += '<c r="'+$colLetter+$r+'" t="inlineStr"><is><t xml:space="preserve">'+(Esc $col)+'</t></is></c>'; $ci++
        }
        $rows += '<row r="'+$r+'">'+$cells+'</row>'; $r++
      }
      $xml=[regex]::Replace($xml,'<sheetData>[\s\S]*?</sheetData>','<sheetData>'+$rows+'</sheetData>')
      WriteEntry $zip $name $xml
    }
  }
  else { # PowerPoint — replace the FIRST text body's paragraphs with our lines (templates have
         # only 1-2 <a:t> runs, so a run-by-run swap drops most content). Fall back to swapping
         # <a:t> nodes if the txBody shape can't be located.
    $name='ppt/slides/slide1.xml'; $xml=ReadEntry $zip $name
    if($xml){
      $texts=@(); if($title){ $texts+=$title }; $texts+=$lines
      $paras=''
      foreach($ln in $texts){ $paras += '<a:p><a:r><a:t xml:space="preserve">'+(Esc $ln)+'</a:t></a:r></a:p>' }
      $done=$false
      # inject paragraphs right after the first <p:txBody>...<a:bodyPr/> (+ optional <a:lstStyle/>)
      $rx=[regex]'(<p:txBody>\s*<a:bodyPr[^>]*/>\s*(?:<a:lstStyle\s*/>)?)([\s\S]*?)(</p:txBody>)'
      if($rx.IsMatch($xml)){
        $xml=$rx.Replace($xml, { param($m) $m.Groups[1].Value + $paras + $m.Groups[3].Value }, 1)
        $done=$true
      }
      if(-not $done){
        $i=0
        $xml=[regex]::Replace($xml,'(<a:t>)([\s\S]*?)(</a:t>)',{
          param($m) $v = if($i -lt $texts.Count){ $texts[$i] } else { '' }; $i++
          return $m.Groups[1].Value + (Esc $v) + $m.Groups[3].Value
        })
      }
      WriteEntry $zip $name $xml
    }
  }
}
finally { $zip.Dispose() }
Write-Output ("docgen: wrote {0} lines into {1}" -f $lines.Count,$Out)
