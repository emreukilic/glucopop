; Inno Setup 6 script — produces dist\GlucoPop-Setup-<version>.exe
; Build: ISCC.exe /DAppVersion=x.y.z build\installer.iss   (after PyInstaller produced the dist\GlucoPop folder)
; The workflow and build\build.bat pass the version from glucopop\config.py; the value below is
; only a fallback for running ISCC by hand.

#define AppName "GlucoPop"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#define AppPublisher "Emre Kılıç · TypeHealthy"
#define AppURL "https://github.com/emreukilic/glucopop"
#define AppExe "GlucoPop.exe"

[Setup]
AppId={{7D3B2C1E-5A64-4F1B-9C0D-2E8F1A6B4C90}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
AppUpdatesURL={#AppURL}/releases
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=GlucoPop-Setup-{#AppVersion}
SetupIconFile=..\assets\glucopop.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=force
RestartApplications=no
LicenseFile=..\LICENSE

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "german"; MessagesFile: "compiler:Languages\German.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[CustomMessages]
turkish.Autostart=Windows ile birlikte başlat
english.Autostart=Start with Windows
german.Autostart=Mit Windows starten
spanish.Autostart=Iniciar con Windows
turkish.Launch=GlucoPop'u şimdi başlat
english.Launch=Launch GlucoPop now
german.Launch=GlucoPop jetzt starten
spanish.Launch=Abrir GlucoPop ahora

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "autostart"; Description: "{cm:Autostart}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Since 0.3.0 the program is a folder (GlucoPop.exe beside _internal\) rather than one file. The
; old libraries are cleared before the new ones go in, so nothing from an earlier version lingers.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\{#AppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#AppName}"; ValueData: """{app}\{#AppExe}"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:Launch}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{userappdata}\{#AppName}"
; Qt's shader cache (the sign-in window draws with it); the program itself is under Programs\
Type: filesandordirs; Name: "{localappdata}\{#AppName}"

[Code]
// GlucoPop lives in the tray with no visible window, so Windows' Restart Manager cannot
// close it politely. Terminate it ourselves before (un)installing; the app restarts after install.
procedure KillApp;
var
  ResultCode: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#AppExe} /T', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(800);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  KillApp;
  Result := '';
end;

function InitializeUninstall(): Boolean;
begin
  KillApp;
  Result := True;
end;

// Silent self-update: GlucoPop runs the installer with /SILENT /RESTARTAPP; relaunch afterwards.
procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
begin
  if (CurStep = ssPostInstall) and WizardSilent() and (ExpandConstant('{param:RESTARTAPP|0}') = '1') then
    Exec(ExpandConstant('{app}\{#AppExe}'), '', '', SW_SHOWNORMAL, ewNoWait, ResultCode);
end;
