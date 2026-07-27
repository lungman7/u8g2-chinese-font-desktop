param(
    [string]$Version = "1.0.0"
)

$ErrorActionPreference = "Stop"

# 所有建置路徑都由本腳本位置推算，避免專案複製到其他資料夾後失效。
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PythonExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$ReleaseRoot = Join-Path $ProjectRoot "release"
$BuildRoot = Join-Path $ProjectRoot "build\release"
$PyInstallerDist = Join-Path $BuildRoot "pyinstaller-dist"
$PyInstallerWork = Join-Path $BuildRoot "pyinstaller-work"
$PyInstallerSpec = Join-Path $BuildRoot "pyinstaller-spec"
$PortableName = "OLED_U8g2_Font_Tool_Portable_$Version"
$PortableDir = Join-Path $ReleaseRoot $PortableName
$PortableZip = Join-Path $ReleaseRoot "$PortableName.zip"
$AppExeName = "OLED_U8g2_Font_Tool.exe"
$BuiltExe = Join-Path $PyInstallerDist $AppExeName
$PortableExe = Join-Path $PortableDir $AppExeName

if (-not (Test-Path -LiteralPath $PythonExe)) {
    throw "找不到專案虛擬環境：$PythonExe"
}

# 只清除專案內明確指定的建置與發行目錄，不碰觸原始碼或其他使用者檔案。
foreach ($Target in @($BuildRoot, $ReleaseRoot)) {
    $FullTarget = [IO.Path]::GetFullPath($Target)
    $FullProject = [IO.Path]::GetFullPath($ProjectRoot) + [IO.Path]::DirectorySeparatorChar
    if (-not $FullTarget.StartsWith($FullProject, [StringComparison]::OrdinalIgnoreCase)) {
        throw "拒絕清除專案以外的路徑：$FullTarget"
    }
    if (Test-Path -LiteralPath $FullTarget) {
        Remove-Item -LiteralPath $FullTarget -Recurse -Force
    }
}

New-Item -ItemType Directory -Path $ReleaseRoot, $BuildRoot, $PortableDir -Force | Out-Null

Write-Host "[1/4] 建立 Windows 圖示..."
& $PythonExe (Join-Path $PSScriptRoot "create_icon.py")
if ($LASTEXITCODE -ne 0) {
    throw "圖示建立失敗。"
}

Write-Host "[2/4] 以 PyInstaller 建立免 Python 的單一 EXE..."
& $PythonExe -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --onefile `
    --noupx `
    --name "OLED_U8g2_Font_Tool" `
    --icon (Join-Path $PSScriptRoot "app.ico") `
    --version-file (Join-Path $PSScriptRoot "version_info.txt") `
    --add-binary "$(Join-Path $ProjectRoot 'tools\bdfconv.exe');tools" `
    --distpath $PyInstallerDist `
    --workpath $PyInstallerWork `
    --specpath $PyInstallerSpec `
    (Join-Path $ProjectRoot "app.py")
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $BuiltExe)) {
    throw "PyInstaller 未產生預期的 EXE。"
}

Copy-Item -LiteralPath $BuiltExe -Destination $PortableExe
Copy-Item -LiteralPath (Join-Path $PSScriptRoot "可攜版使用說明.txt") -Destination $PortableDir
Copy-Item -LiteralPath (Join-Path $ProjectRoot "README.md") -Destination $PortableDir
Copy-Item -LiteralPath (Join-Path $ProjectRoot "LICENSE") -Destination $PortableDir
Copy-Item -LiteralPath (Join-Path $ProjectRoot "THIRD_PARTY_NOTICES.md") -Destination $PortableDir

Write-Host "[3/4] 壓縮可攜版 ZIP..."
Compress-Archive -LiteralPath $PortableDir -DestinationPath $PortableZip -CompressionLevel Optimal

Write-Host "[4/4] 建立 Windows 安裝版..."
$InnoCandidates = @(
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
)
$InnoCompiler = $InnoCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $InnoCompiler) {
    throw "找不到 Inno Setup 6。請先安裝後再執行本腳本。"
}

& $InnoCompiler `
    "/DMyAppVersion=$Version" `
    "/DSourceExe=$PortableExe" `
    "/DOutputDir=$ReleaseRoot" `
    (Join-Path $PSScriptRoot "installer.iss")
if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup 安裝版建立失敗。"
}

$InstallerExe = Join-Path $ReleaseRoot "OLED_U8g2_Font_Tool_Setup_$Version.exe"
if (-not (Test-Path -LiteralPath $InstallerExe)) {
    throw "找不到預期的安裝版：$InstallerExe"
}

# 為兩個實際交付檔案建立 SHA-256，方便使用者驗證複製或下載後是否完整。
$ChecksumPath = Join-Path $ReleaseRoot "SHA256SUMS.txt"
$ChecksumLines = foreach ($Artifact in @($PortableZip, $InstallerExe)) {
    $Hash = Get-FileHash -Algorithm SHA256 -LiteralPath $Artifact
    "{0} *{1}" -f $Hash.Hash, (Split-Path -Leaf $Artifact)
}
$ChecksumLines | Set-Content -LiteralPath $ChecksumPath -Encoding ASCII

Write-Host ""
Write-Host "建置完成："
Write-Host "  可攜版：$PortableZip"
Write-Host "  安裝版：$InstallerExe"
Write-Host "  校驗檔：$ChecksumPath"
