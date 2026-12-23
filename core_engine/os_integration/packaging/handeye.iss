; HandEye Tracker installer (Inno Setup 6 or 7). Compiled by build_package.ps1, which passes AppVersion and Stage.
#ifndef AppVersion
  #error Run build_package.ps1 instead of compiling this file directly.
#endif

[Setup]
AppId={{6B0F3C52-8E0D-4B0C-9E57-5D3D2C1A7F41}
AppName=HandEye Tracker
AppVersion={#AppVersion}
AppPublisher=HandEye Tracker graduation project
DefaultDirName={autopf}\HandEye Tracker
DefaultGroupName=HandEye Tracker
DisableProgramGroupPage=yes
VersionInfoVersion={#AppVersion}
VersionInfoDescription=HandEye Tracker Setup
PrivilegesRequired=admin
; "HandEye-Setup.exe /CURRENTUSER" installs without administrator rights, into the user's own Programs folder.
PrivilegesRequiredOverridesAllowed=commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputBaseFilename=HandEye-Setup-{#AppVersion}
SetupIconFile=launcher\handeye.ico
UninstallDisplayIcon={app}\HandEye.exe
WizardStyle=modern
Compression=lzma2/normal
SolidCompression=yes
; The running app holds these; Setup asks the user to close it first.
AppMutex=Local\HandEyeLauncher,Local\HandEyeTrackerTray,Local\HandEyeTester

[Tasks]
Name: desktopicon; Description: "HandEye Tracker"; GroupDescription: "Desktop shortcuts:"
Name: testericon; Description: "HandEye Tester (test bench)"; GroupDescription: "Desktop shortcuts:"; Flags: unchecked

[InstallDelete]
; An upgrade must not mix old and new library files.
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\ai_pipeline"
Type: filesandordirs; Name: "{app}\core_engine"

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\HandEye Tracker"; Filename: "{app}\HandEye.exe"; Comment: "Control the mouse with your hand or eyes. Starts paused: press Ctrl+Alt+P."
Name: "{group}\HandEye Practice (mouse not moved)"; Filename: "{app}\HandEye.exe"; Parameters: "--practice"; Comment: "Shows the camera and tracking without touching the mouse."
Name: "{group}\HandEye Tester"; Filename: "{app}\HandEyeTester.exe"; Comment: "Test bench: try hand, gestures, gaze and winks one at a time. The mouse is only simulated unless you choose otherwise."
Name: "{group}\Check HandEye"; Filename: "{app}\HandEye.exe"; Parameters: "--check"; Comment: "Finds problems with the camera or the installation."
Name: "{group}\Uninstall HandEye Tracker"; Filename: "{uninstallexe}"
Name: "{autodesktop}\HandEye Tracker"; Filename: "{app}\HandEye.exe"; Tasks: desktopicon
Name: "{autodesktop}\HandEye Tester"; Filename: "{app}\HandEyeTester.exe"; Tasks: testericon

[Run]
Filename: "{app}\HandEye.exe"; Parameters: "--practice"; Description: "Open practice mode now (your mouse is not moved)"; Flags: postinstall nowait skipifsilent unchecked

[Code]
// MediaPipe crashes when its files are under a path with non-English letters.
function PathProblem(): String;
var
  I: Integer;
begin
  Result := '';
  for I := 1 to Length(WizardDirValue) do
    if Ord(WizardDirValue[I]) > 127 then
      Result := 'HandEye cannot run from a folder with non-English letters in its path. Please choose another folder.';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpSelectDir) and (PathProblem() <> '') then
  begin
    MsgBox(PathProblem(), mbError, MB_OK);
    Result := False;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := PathProblem();
end;
