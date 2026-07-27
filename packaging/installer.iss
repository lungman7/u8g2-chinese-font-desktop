; OLED U8g2 中文字型工具－Inno Setup 安裝腳本
; SourceExe 與 OutputDir 由 build_release.ps1 在編譯時傳入，讓來源專案
; 不需要寫死任何使用者電腦路徑。

#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#ifndef SourceExe
  #error SourceExe 未定義
#endif
#ifndef OutputDir
  #error OutputDir 未定義
#endif

#define MyAppName "OLED U8g2 中文字型工具"
#define MyAppExeName "OLED_U8g2_Font_Tool.exe"
#define ProjectRoot AddBackslash(SourcePath) + ".."

[Setup]
AppId={{7B115D90-6E1B-46D5-8AE6-2BCE362FD3F4}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=lungman7
AppPublisherURL=https://github.com/lungman7/u8g2-chinese-font-desktop
AppSupportURL=https://github.com/lungman7/u8g2-chinese-font-desktop/issues
AppUpdatesURL=https://github.com/lungman7/u8g2-chinese-font-desktop/releases
DefaultDirName={localappdata}\Programs\OLED U8g2 Font Tool
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=OLED_U8g2_Font_Tool_Setup_{#MyAppVersion}
SetupIconFile={#ProjectRoot}\packaging\app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
SetupLogging=yes
LicenseFile={#ProjectRoot}\LICENSE
VersionInfoVersion={#MyAppVersion}
VersionInfoDescription={#MyAppName} 安裝程式
VersionInfoCompany=lungman7
VersionInfoCopyright=Copyright © 2026 lungman7

[Tasks]
Name: "desktopicon"; Description: "建立桌面捷徑"; GroupDescription: "其他選項："; Flags: checkedonce

[Files]
Source: "{#SourceExe}"; DestDir: "{app}"; DestName: "{#MyAppExeName}"; Flags: ignoreversion
Source: "{#ProjectRoot}\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ProjectRoot}\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ProjectRoot}\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\解除安裝 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "啟動 {#MyAppName}"; Flags: nowait postinstall skipifsilent
