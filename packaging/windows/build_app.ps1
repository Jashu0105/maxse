$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location $Root

python -m pip install --upgrade pip pyinstaller
python -m pip install ".[app,documents]"

if (Test-Path build) { Remove-Item -Recurse -Force build }
if (Test-Path dist) { Remove-Item -Recurse -Force dist }

python -m PyInstaller `
  --noconfirm `
  --windowed `
  --name Maxse `
  --collect-data maxse `
  --collect-submodules maxse `
  packaging\launcher.py

$Iscc = if ($env:ISCC) { $env:ISCC } else { "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" }
if (-not (Test-Path $Iscc)) {
  throw "Inno Setup compiler not found at: $Iscc"
}

& $Iscc packaging\windows\maxse.iss
Write-Host "Built dist\MaxseSetup.exe"
