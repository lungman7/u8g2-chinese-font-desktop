# Windows local setup script.
# This file intentionally contains ASCII only so Windows PowerShell 5.1 can
# parse it correctly even when the repository stores text as UTF-8 without BOM.
$ErrorActionPreference = "Stop"

$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonCandidates = @(
    "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe",
    (Get-Command python -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
) | Where-Object { $_ -and (Test-Path -LiteralPath $_) }

if (-not $pythonCandidates) {
    throw "Full Python 3.13 with Tkinter was not found."
}

$python = $pythonCandidates[0]
$venvPython = Join-Path $projectDir ".venv\Scripts\python.exe"
$venvPythonw = Join-Path $projectDir ".venv\Scripts\pythonw.exe"

# Keep all third-party Python packages inside this project.
if (-not (Test-Path -LiteralPath $venvPython)) {
    & $python -m venv (Join-Path $projectDir ".venv")
}
& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install -r (Join-Path $projectDir "requirements.txt")

# Build the Chinese shortcut name from Unicode code points. This keeps the
# source file ASCII-compatible while the visible shortcut remains Chinese.
$chineseName = -join @(
    [char]0x4E2D, [char]0x6587, [char]0x5B57, [char]0x578B,
    [char]0x5DE5, [char]0x5177
)
$desktop = [Environment]::GetFolderPath("Desktop")
$shortcutPath = Join-Path $desktop ("OLED U8g2 " + $chineseName + ".lnk")
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $venvPythonw
$shortcut.Arguments = '"' + (Join-Path $projectDir "app.py") + '"'
$shortcut.WorkingDirectory = $projectDir
$shortcut.Description = "Windows local U8g2 Chinese font generator"
$shortcut.IconLocation = "$env:SystemRoot\System32\shell32.dll,14"
$shortcut.Save()

Write-Host "Setup complete: $shortcutPath"
