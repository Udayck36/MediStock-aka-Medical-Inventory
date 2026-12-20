; ============================================================================
; MediStock - Inno Setup Installer Script (Inno Setup 6 / 7 compatible)
; ============================================================================
; Source : ..\dist\MediStock_Portable\  (standalone PyInstaller bundle)
; Output : ..\installer_output\MediStock_Setup.exe
;
; Data protection guarantee:
;   Application files install to {autopf}\MediStock
;     (per-user default: %LOCALAPPDATA%\Programs\MediStock).
;   Persistent user data lives separately in %LOCALAPPDATA%\MediStock\
;     (guest DB, account DBs, registry, settings, logs, backups, notification
;      history, email config).
;   Uninstalling or upgrading NEVER deletes %LOCALAPPDATA%\MediStock\.
; ============================================================================

#ifndef MyAppName
  #define MyAppName "MediStock"
#endif
#ifndef MyAppVersion
  #define MyAppVersion "1.1.0"
#endif
#ifndef MyAppPublisher
  #define MyAppPublisher "MediStock"
#endif
#ifndef MyAppExeName
  #define MyAppExeName "MediStock.exe"
#endif
#ifndef PortableDir
  #define PortableDir "..\dist\MediStock_Portable"
#endif
#ifndef IconPath
  #define IconPath "..\assets\medistock.ico"
#endif

[Setup]
; Fixed GUID so future upgrades replace the existing installation cleanly.
AppId={{8C4F2B6A-3E19-4D5A-9C7E-2A8B6F1D4E90}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
VersionInfoVersion={#MyAppVersion}.0
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}
VersionInfoDescription={#MyAppName} Medical Inventory Management Installer

; Per-user install by default (no admin required); admins can still pass /ALLUSERS.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=commandline
DisableWelcomePage=no
DefaultDirName={autopf}\{#MyAppName}
DisableDirPage=no
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
AllowNoIcons=yes

; Remember user's chosen directory/tasks across upgrades.
UsePreviousAppDir=yes
UsePreviousGroup=yes
UsePreviousTasks=yes

; Match 64-bit Python / PyInstaller bootloader.
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

; Output & compression.
OutputDir=..\installer_output
OutputBaseFilename=MediStock_Setup
Compression=lzma2/max
SolidCompression=yes

; Branding & wizard appearance.
WizardStyle=modern
SetupIconFile={#IconPath}
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}

; Upgrade & uninstall safety when MediStock is running.
CloseApplications=yes
RestartApplications=no

; Do not touch user data folders on upgrade/uninstall.
CreateUninstallRegKey=yes
Uninstallable=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Messages]
WelcomeLabel1=Welcome to [name] Setup
WelcomeLabel2=This will install [name/ver] on your computer.%n%nNo separate Python, SQLite, or software installation is required.%n%nYour inventory data is stored safely in %LOCALAPPDATA%\MediStock\ and is preserved during upgrades and uninstalls.
FinishedHeadingLabel=[name] has been successfully installed.
FinishedLabelNoIcons=Setup has finished installing [name] on your computer.%n%nYour store data is saved separately at %LOCALAPPDATA%\MediStock\.
FinishedLabel=Setup has finished installing [name] on your computer. The application may be launched by selecting the installed shortcuts.%n%nYour store data is saved separately at %LOCALAPPDATA%\MediStock\.

[Tasks]
Name: "desktopicon"; Description: "Create a &Desktop shortcut"; GroupDescription: "Additional shortcuts:"
Name: "startmenuicon"; Description: "Create a &Start Menu shortcut"; GroupDescription: "Additional shortcuts:"

[Files]
; Bundle entire standalone portable build; defense-in-depth Excludes block any secrets/DBs.
Source: "{#PortableDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: ".env,.env.*,*.db,*.sqlite,*.sqlite3,settings.json,*serviceAccount*,*service-account*,client_secret*.json"

[Icons]
; Start Menu shortcut (user-selectable, enabled by default)
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Comment: "MediStock - Medical Inventory Management"; Tasks: startmenuicon
; Desktop shortcut (user-selectable, enabled by default)
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Comment: "MediStock - Medical Inventory Management"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Code]
// Prevent installing application binaries directly into the persistent user-data folder.
function NextButtonClick(CurPageID: Integer): Boolean;
var
  SelectedDir: String;
  UserDataDir: String;
begin
  Result := True;
  if CurPageID = wpSelectDir then
  begin
    SelectedDir := Lowercase(RemoveBackslashUnlessRoot(ExpandConstant('{app}')));
    UserDataDir := Lowercase(RemoveBackslashUnlessRoot(ExpandConstant('{localappdata}\MediStock')));
    if (SelectedDir = UserDataDir) or (Pos(UserDataDir + '\', SelectedDir) = 1) then
    begin
      MsgBox(
        'Please choose a different installation folder.' + #13#10 + #13#10 +
        'MediStock stores your persistent inventory databases and backups in:' + #13#10 +
        ExpandConstant('{localappdata}\MediStock') + #13#10 + #13#10 +
        'Installing program files there is blocked to protect your data.',
        mbError,
        MB_OK
      );
      Result := False;
    end;
  end;
end;
