<#
.SYNOPSIS
Installs Maxse into a user-owned virtual environment without administrator rights.

.DESCRIPTION
If PowerShell blocks running unsigned scripts, run this one-time bypass command:
  powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1

To allow local scripts for your current user only:
  Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
#>

$ErrorActionPreference = "Stop"

$SourceDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$HomeDir = if ($env:MAXSE_HOME) { $env:MAXSE_HOME } else { Join-Path $env:LOCALAPPDATA "Maxse" }

function Find-Python311 {
  $pyCmd = Get-Command py -ErrorAction SilentlyContinue
  if ($pyCmd) {
    foreach ($ver in @("-3.13", "-3.12", "-3.11")) {
      & py $ver -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
      if ($LASTEXITCODE -eq 0) {
        return @("py", $ver)
      }
    }
  }
  $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
  if ($pythonCmd) {
    & python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
    if ($LASTEXITCODE -eq 0) {
      return ,@("python")
    }
  }
  throw "Maxse requires Python 3.11 or newer. Install Python 3.11+ from python.org and try again."
}

$PyArgs = Find-Python311
$VenvDir = Join-Path $HomeDir "venv"
New-Item -ItemType Directory -Force -Path $HomeDir | Out-Null

if ($PyArgs.Count -eq 2) {
  & $PyArgs[0] $PyArgs[1] -m venv $VenvDir
} else {
  & $PyArgs[0] -m venv $VenvDir
}
if ($LASTEXITCODE -ne 0) {
  throw "Failed to create Python virtual environment in '$VenvDir'."
}

$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$VenvPythonW = Join-Path $VenvDir "Scripts\pythonw.exe"
$MaxseExe = Join-Path $VenvDir "Scripts\maxse.exe"

& $VenvPython -m pip install --upgrade pip -q
if ($LASTEXITCODE -ne 0) {
  throw "Failed to upgrade pip in '$VenvDir'."
}
& $VenvPython -m pip install -q "$SourceDir[app,documents]"
if ($LASTEXITCODE -ne 0) {
  throw "Failed to install Maxse from '$SourceDir'."
}
& $MaxseExe --version
if ($LASTEXITCODE -ne 0) {
  throw "Installed maxse.exe failed to run (--version returned exit code $LASTEXITCODE)."
}

$ProgramsDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
New-Item -ItemType Directory -Force -Path $ProgramsDir | Out-Null
$ShortcutPath = Join-Path $ProgramsDir "Maxse.lnk"
$Shell = New-Object -ComObject WScript.Shell
$Shortcut = $Shell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $VenvPythonW
$Shortcut.Arguments = "-m maxse tray"
$Shortcut.WorkingDirectory = $HomeDir
$Shortcut.Save()

$OllamaCmd = Get-Command ollama -ErrorAction SilentlyContinue
if ($OllamaCmd) {
  Write-Host "Ollama is installed. Pull the default model if needed: ollama pull llama3.2:3b"
} else {
  Write-Host "Ollama was not found. Install it from https://ollama.com, then run: ollama pull llama3.2:3b"
}

Write-Host "To remove Maxse, delete '$HomeDir' and '$ShortcutPath'."
