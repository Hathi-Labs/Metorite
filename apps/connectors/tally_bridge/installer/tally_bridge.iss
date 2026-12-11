; Inno Setup script of the Tally bridge (TLY-5 PR B, brief §6.7). One EXE
; installs the program as a Windows service that restarts itself, applies the
; firewall rule and the sign-in setting, and opens the setup page.
; Run it through installer/build.ps1. Signing waits for the owner's
; certificate (brief §10 question 8).

#define AppVersion GetEnv("TALLY_BRIDGE_VERSION")
; CONN-D1: the file name takes the product name. build.ps1 passes
; /DSetupBase=<Brand>ConnectorSetup from its -Brand.
#ifndef SetupBase
  #define SetupBase "MetoriteConnectorSetup"
#endif
; CONN-9b: the shown name ("<brand> Connector") of the folder and the Apps
; list. build.ps1 passes /DProductName=<Brand>. The service name, the AppId
; and the data folders keep their old spelling, so an upgrade finds them.
#ifndef ProductName
  #define ProductName "Metorite"
#endif
#define ConnectorName ProductName + " Connector"
#define OldDirName "Tally Bridge"

[Setup]
AppId={{6C1E2A1D-5B0F-4E9A-9C3B-2F7D8A4E1B60}
AppName={#ConnectorName}
AppVersion={#AppVersion}
DefaultDirName={autopf}\{#ConnectorName}
; An upgrade moves to the new folder. CurStepChanged removes the old one.
UsePreviousAppDir=no
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist
OutputBaseFilename={#SetupBase}-{#AppVersion}
UninstallDisplayName={#ConnectorName}
Compression=lzma2
SolidCompression=yes

[Files]
Source: "..\dist\TallyBridge\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Run]
Filename: "{app}\tally_bridge_service.exe"; Parameters: "--startup auto install"; Flags: runhidden waituntilterminated
Filename: "{sys}\sc.exe"; Parameters: "failure TallyBridge reset= 86400 actions= restart/5000/restart/15000/restart/60000"; Flags: runhidden waituntilterminated
Filename: "{sys}\sc.exe"; Parameters: "failureflag TallyBridge 1"; Flags: runhidden waituntilterminated
Filename: "{app}\tally_bridge.exe"; Parameters: "apply-windows --windows"; Flags: runhidden waituntilterminated
; CONN-7h: record the person signed in to this session, before the service
; starts. Its setup pipe then gives that person a setup key with no prompt.
Filename: "{app}\tally_bridge.exe"; Parameters: "set-installer-sid --windows --from-session"; Flags: runhidden waituntilterminated
Filename: "{app}\tally_bridge_service.exe"; Parameters: "start"; Flags: runhidden waituntilterminated
Filename: "{app}\tally_bridge.exe"; Parameters: "setup-link --windows --wait --url-file ""{tmp}\setup-url.txt"""; Flags: runhidden waituntilterminated
; The program starts now for the person who ran the setup, and not as
; administrator. CONN-7g: it shows the setup page in its own window (the
; browser only when WebView2 is missing), never in the administrator's browser.
Filename: "{app}\tally_bridge_tray.exe"; Parameters: "--open-url ""{code:SetupUrl}"""; Flags: runasoriginaluser postinstall nowait skipifsilent; Description: "Open the connector and its setup"; Check: HasSetupUrl
Filename: "{app}\tally_bridge_tray.exe"; Flags: runasoriginaluser postinstall nowait skipifsilent; Description: "Show the connector icon"; Check: not HasSetupUrl

; TLY-3: the tray icon starts at each sign-in, for every user of this PC.
[Registry]
Root: HKLM; Subkey: "SOFTWARE\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "TallyBridgeTray"; ValueData: """{app}\tally_bridge_tray.exe"""; Flags: uninsdeletevalue

[UninstallDelete]
Type: filesandordirs; Name: "{commonappdata}\TallyBridge"
Type: filesandordirs; Name: "{commonappdata}\TallyBridgeStatus"

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM tally_bridge_tray.exe"; Flags: runhidden waituntilterminated; RunOnceId: "StopTray"
Filename: "{app}\tally_bridge_service.exe"; Parameters: "stop"; Flags: runhidden waituntilterminated; RunOnceId: "StopService"
Filename: "{app}\tally_bridge_service.exe"; Parameters: "remove"; Flags: runhidden waituntilterminated; RunOnceId: "RemoveService"
Filename: "{app}\tally_bridge.exe"; Parameters: "uninstall-windows --windows"; Flags: runhidden waituntilterminated; RunOnceId: "UndoChanges"

[Code]
const
  ServiceKey = 'SYSTEM\CurrentControlSet\Services\TallyBridge';
  GrantOnly = ' /inheritance:r /grant:r *S-1-5-18:(OI)(CI)F *S-1-5-32-544:(OI)(CI)F';
  // Inno Setup 6.7 defines FILE_ATTRIBUTE_REPARSE_POINT itself, and a second
  // const of that name stops the compile (task 5221). This name is our own.
  BRIDGE_REPARSE_POINT = $400;

// Review finding 1. %ProgramData% lets every user create a folder or a file,
// and the LocalSystem service trusts what it reads there. PrepareToInstall
// runs before [Files] and before every [Run] step, and an error text that it
// returns cancels the setup. So the folder is safe before anything reads it.

function Icacls(Params: String): Boolean;
var
  Code: Integer;
begin
  Result := Exec(ExpandConstant('{sys}\icacls.exe'), Params, '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
end;

function HasChildren(Dir: String): Boolean;
var
  Find: TFindRec;
begin
  Result := False;
  if FindFirst(Dir + '\*', Find) then
  begin
    try
      repeat
        if (Find.Name <> '.') and (Find.Name <> '..') then
          Result := True;
      until Result or not FindNext(Find);
    finally
      FindClose(Find);
    end;
  end;
end;

// True when the path is a junction or a symbolic link (re-review finding).
function IsReparsePoint(Path: String): Boolean;
var
  Find: TFindRec;
begin
  Result := False;
  if FindFirst(Path, Find) then
  begin
    try
      Result := (Find.Attributes and BRIDGE_REPARSE_POINT) <> 0;
    finally
      FindClose(Find);
    end;
  end;
end;

// Only SYSTEM and the administrators have any right. A user may not even
// read: machine-scope DPAPI lets any reader unprotect link.bin (TLY-2). A
// fresh install never follows what a user left at the path: it removes the
// path (a junction as a link only), makes a new folder, closes it with no
// /T, and only then deletes any child. An upgrade refuses a folder that is a
// link, closes the folder first, and then walks its items.
function ProtectDataDir(Fresh: Boolean): String;
var
  Dir: String;
begin
  Result := '';
  Dir := ExpandConstant('{commonappdata}\TallyBridge');
  if Fresh or not DirExists(Dir) then
  begin
    if FileExists(Dir) then
      DeleteFile(Dir);
    if DirExists(Dir) then
      DelTree(Dir, True, True, True);
    if not CreateDir(Dir) then
      Result := 'Could not make a new data folder ' + Dir
    else if not Icacls('"' + Dir + '"' + GrantOnly) then
      Result := 'Could not set the rights of ' + Dir
    else
    begin
      DelTree(Dir + '\*', False, True, True);
      // An item that the delete could not remove (a user's folder that
      // denies the administrators) stops the setup here, not the service
      // later.
      if HasChildren(Dir) then
        Result := 'Could not empty the new data folder ' + Dir;
    end;
  end
  else if IsReparsePoint(Dir) then
    Result := 'The data folder is a link. Delete ' + Dir + ' and run the setup again.'
  else if not Icacls('"' + Dir + '"' + GrantOnly) then
    Result := 'Could not set the rights of ' + Dir
  // An earlier build gave Users read on the folder. /grant:r leaves the
  // ACE of a SID that it does not name, so remove it by name.
  else if not Icacls('"' + Dir + '" /remove:g *S-1-5-32-545') then
    Result := 'Could not remove the rights of Users on ' + Dir
  else if HasChildren(Dir) and not (Icacls('"' + Dir + '" /setowner *S-1-5-32-544 /T /C') and Icacls('"' + Dir + '\*" /reset /T /C')) then
    Result := 'Could not reset the rights of the files in ' + Dir;
end;

// TLY-3: the status folder. The service (SYSTEM) writes status.json there, and
// the icon of any user reads it. So Users may read and nobody but SYSTEM and
// the administrators may write. A fresh folder every time, because the file is
// not worth keeping, and a link that a user left at the path must never take
// a write of the service.
function ProtectStatusDir: String;
var
  Dir: String;
begin
  Result := '';
  Dir := ExpandConstant('{commonappdata}\TallyBridgeStatus');
  if IsReparsePoint(Dir) then
    Result := 'The status folder is a link. Delete ' + Dir + ' and run the setup again.'
  else
  begin
    if FileExists(Dir) then
      DeleteFile(Dir);
    if DirExists(Dir) then
      DelTree(Dir, True, True, True);
    if not CreateDir(Dir) then
      Result := 'Could not make the status folder ' + Dir
    else if not Icacls('"' + Dir + '"' + GrantOnly + ' *S-1-5-32-545:(OI)(CI)RX') then
      Result := 'Could not set the rights of ' + Dir
    else if HasChildren(Dir) then
      Result := 'Could not empty the new status folder ' + Dir;
  end;
end;

// The data folder is made safe first. Then an upgrade stops the service
// (net stop waits until it has stopped), so its files are free. A failed
// protection leaves a running service running.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
  WasInstalled: Boolean;
begin
  WasInstalled := RegKeyExists(HKLM, ServiceKey);
  // The icon holds files of the program, so an upgrade ends it first.
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM tally_bridge_tray.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Result := ProtectDataDir(not WasInstalled);
  if (Result = '') and WasInstalled then
    Exec(ExpandConstant('{sys}\net.exe'), 'stop TallyBridge', '', SW_HIDE, ewWaitUntilTerminated, Code);
  // After the stop: the old service no longer writes status.json into the
  // folder while it is deleted and made again.
  if Result = '' then
    Result := ProtectStatusDir;
end;

// CONN-9b: an upgrade over a build that installed to "Tally Bridge" leaves that
// folder behind. Inno ignores a failed [Run] step, so the setup removes the old
// folder only when the service runs a file of the new folder. Otherwise it
// keeps the folder, and a later setup removes it.
function ServiceUsesNewDir(Old: String): Boolean;
var
  Image: String;
begin
  Result := RegQueryStringValue(HKLM, ServiceKey, 'ImagePath', Image)
    and (Pos(Lowercase(ExpandConstant('{app}') + '\'), Lowercase(Image)) > 0)
    and (Pos(Lowercase(Old + '\'), Lowercase(Image)) = 0);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Old: String;
begin
  if CurStep = ssDone then
  begin
    Old := ExpandConstant('{autopf}\{#OldDirName}');
    if DirExists(Old) and (CompareText(Old, ExpandConstant('{app}')) <> 0)
      and ServiceUsesNewDir(Old) then
      DelTree(Old, True, True, True);
  end;
end;

// The address that the elevated setup-link step wrote. Inno deletes {tmp},
// and the address with it, when the setup ends.
// When the bridge did not start, setup-link wrote no address. The finish
// page then offers no empty "Open the setup page" step.
function HasSetupUrl: Boolean;
begin
  Result := FileExists(ExpandConstant('{tmp}\setup-url.txt'));
end;

function SetupUrl(Param: String): String;
var
  Url: AnsiString;
begin
  if LoadStringFromFile(ExpandConstant('{tmp}\setup-url.txt'), Url) then
    Result := Trim(String(Url))
  else
    Result := '';
end;
