<#
.SYNOPSIS
  Remove o FreeDive: fecha o app, apaga os atalhos, as chaves salvas no
  Gerenciador de Credenciais (FreeDive/...) e a pasta de instalação.
  -KeepKeys mantém as chaves; -KeepData mantém data\ (configurações e logs).
#>
param(
  [string] $Dest = $PSScriptRoot,
  [switch] $KeepKeys,
  [switch] $KeepData
)
$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath (Join-Path $Dest "app\freedive_app.pyw")) -and
    -not (Test-Path -LiteralPath (Join-Path $Dest "app\freedive.pyw"))) {
  Write-Host "Não parece uma instalação do FreeDive: $Dest" -ForegroundColor Red; exit 1
}

Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe' OR Name = 'freedive-windows.exe'" |
  Where-Object { $_.CommandLine -and $_.CommandLine -like "*$Dest*" } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

foreach ($lnk in (Join-Path ([Environment]::GetFolderPath("Programs")) "FreeDive.lnk"),
                 (Join-Path ([Environment]::GetFolderPath("Desktop")) "FreeDive.lnk"),
                 (Join-Path ([Environment]::GetFolderPath("Programs")) "Free Dive.lnk"),
                 (Join-Path ([Environment]::GetFolderPath("Desktop")) "Free Dive.lnk")) {
  if (Test-Path -LiteralPath $lnk) { Remove-Item -LiteralPath $lnk -Force; Write-Host "removido $lnk" }
}

if (-not $KeepKeys) {
  foreach ($k in "OPENROUTER_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY") {
    cmdkey /delete:"FreeDive/$k" 2>$null | Out-Null
  }
  Write-Host "chaves do FreeDive apagadas do Gerenciador de Credenciais"
}

Set-Location -LiteralPath $HOME
foreach ($part in "app", "bin", "runtime", "build", "README.md", "LICENSE.txt") {
  $p = Join-Path $Dest $part
  if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force }
}
if (-not $KeepData) { Remove-Item -LiteralPath (Join-Path $Dest "data") -Recurse -Force -ErrorAction SilentlyContinue }
Remove-Item -LiteralPath (Join-Path $Dest "uninstall.ps1") -Force -ErrorAction SilentlyContinue
if (-not (Get-ChildItem -LiteralPath $Dest -Force)) { Remove-Item -LiteralPath $Dest -Force }
Write-Host "FreeDive removido." -ForegroundColor Green
