<#
.SYNOPSIS
  The last step of FreeDive-Setup.exe: prepares the brain (Python) in the
  install folder. Run by the installer, not by hand.

.DESCRIPTION
  The installer has already copied the app, the native client, uv and the
  brain's wheel into -Dest. This step uses that uv to fetch a Python made for
  FreeDive into -Dest\python (nothing goes elsewhere on the PC), makes the
  runtime in -Dest\runtime, installs the wheel with on-device speech, and,
  with -VoiceModel, downloads the speech model (about 670 MB, checked against
  its SHA-256). Everything it prints goes to -Dest\data\logs\setup.log.
  Exit code 0: ready. Anything else: the log says why.
#>
param(
  [Parameter(Mandatory = $true)] [string] $Dest,
  [switch] $VoiceModel
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$Logs = Join-Path $Dest "data\logs"
New-Item -ItemType Directory -Force -Path $Logs | Out-Null
$Log = Join-Path $Logs "setup.log"
Start-Transcript -LiteralPath $Log -Force | Out-Null

function Fail($text) {
  Write-Host "ERRO: $text"
  Stop-Transcript | Out-Null
  exit 1
}

try {
  $Setup = Join-Path $Dest "setup"
  $Uv = Join-Path $Setup "uv.exe"
  $Wheel = Get-ChildItem -LiteralPath $Setup -Filter "freedive-*.whl" | Select-Object -First 1
  if (-not (Test-Path -LiteralPath $Uv)) { Fail "uv.exe não está em $Setup" }
  if (-not $Wheel) { Fail "o pacote do cérebro não está em $Setup" }

  # Python and uv's cache stay inside the install folder: the uninstaller removes them.
  $env:UV_PYTHON_INSTALL_DIR = Join-Path $Dest "python"
  $env:UV_CACHE_DIR = Join-Path $Dest "cache"
  $env:UV_PYTHON_PREFERENCE = "only-managed"  # never a Python already on the PC
  $env:UV_LINK_MODE = "copy"
  $env:UV_NO_PROGRESS = "1"

  $Runtime = Join-Path $Dest "runtime"
  $Py = Join-Path $Runtime "Scripts\python.exe"
  Write-Host "[1/3] Python 3.12 em $Runtime"
  if (-not (Test-Path -LiteralPath $Py)) {
    & $Uv venv --quiet --python 3.12 $Runtime
    if ($LASTEXITCODE -ne 0) { Fail "não consegui preparar o Python (sem internet?)" }
  }

  Write-Host "[2/3] Cérebro do FreeDive ($($Wheel.Name)) com a voz local"
  $Spec = "freedive[local-stt,shield] @ " + ([Uri]$Wheel.FullName).AbsoluteUri
  & $Uv pip install --quiet --python $Py --reinstall-package freedive $Spec
  if ($LASTEXITCODE -ne 0) { Fail "a instalação do cérebro falhou (sem internet?)" }
  & $Py -B -c "import freedive.cli, pydantic_core; print('  cérebro ok')"
  if ($LASTEXITCODE -ne 0) { Fail "o cérebro não carrega" }
  & $Py -B -c "from freedive.audio import local_speech as l; import sys; sys.exit(0 if l.runtime_available() else 1)"
  if ($LASTEXITCODE -ne 0) { Fail "a voz local não carrega" }

  if ($VoiceModel) {
    Write-Host "[3/3] Modelo de voz local (cerca de 670 MB, uma vez só)"
    & $Py -B -c "from freedive.audio import local_speech as l; import sys; sys.exit(0 if l.installed('parakeet:v3') else 1)"
    if ($LASTEXITCODE -ne 0) {
      & $Py -B -m freedive.cli speech-model install parakeet:v3 | Select-Object -Last 1
      if ($LASTEXITCODE -ne 0) { Write-Host "  o modelo de voz não baixou agora; o FreeDive oferece de novo em Configurações > Voz" }
    }
  } else {
    Write-Host "[3/3] Modelo de voz: fica para depois (Configurações > Voz)"
  }

  Remove-Item -LiteralPath (Join-Path $Dest "cache") -Recurse -Force -ErrorAction SilentlyContinue
  Write-Host "FreeDive pronto em $Dest"
  Stop-Transcript | Out-Null
  exit 0
} catch {
  Fail $_.Exception.Message
}
