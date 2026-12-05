; Inno Setup script for Benchtop. Built by installers\windows\build.ps1.
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{8C3E6B2A-5F1D-4C7E-9A2B-6E0D4F1A7C33}
AppName=Benchtop
AppVersion={#AppVersion}
AppPublisher=Benchtop contributors
AppPublisherURL=https://github.com/cinegach/benchtop
DefaultDirName={localappdata}\Programs\Benchtop
DefaultGroupName=Benchtop
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
OutputDir=..\..\dist
OutputBaseFilename=BenchtopSetup-{#AppVersion}
SetupIconFile=..\icons\Benchtop.ico
UninstallDisplayIcon={app}\Benchtop.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "resolvemenu"; Description: "Add Benchtop to DaVinci Resolve's Workspace > Scripts menu"; Flags: checkedonce
Name: "desktopicon"; Description: "Desktop shortcut"; Flags: unchecked

[Files]
Source: "..\..\dist\Benchtop\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Benchtop"; Filename: "{app}\Benchtop.exe"
Name: "{userdesktop}\Benchtop"; Filename: "{app}\Benchtop.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Benchtop.exe"; Parameters: "--install-menu"; Flags: runhidden; Tasks: resolvemenu
Filename: "{app}\Benchtop.exe"; Description: "Open Benchtop"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: files; Name: "{userappdata}\Blackmagic Design\DaVinci Resolve\Support\Fusion\Scripts\Utility\Benchtop.lua"
