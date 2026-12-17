; Stigot-Setup.exe: Stigot with its own Python, so nothing else has to be installed.
; Built by .github/workflows/release.yml (Inno Setup 7). To build it by hand on Windows:
;   1. extract the Windows embeddable Python (64-bit) to build\python in the repository and
;      add a line "..\app" to its python3XX._pth file
;   2. ISCC.exe /DAppVersion=1.0.0 packaging\windows\stigot.iss
; The result is dist\Stigot-Setup.exe.
;
; It installs for the current user only (no administrator rights), in
; %LOCALAPPDATA%\Programs\Stigot: python\ (the bundled Python) and app\ (Stigot itself).
; Settings and the log stay in %LOCALAPPDATA%\stigot, as with the zip install.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define Root "..\.."
#define PyW "{app}\python\pythonw.exe"

[Setup]
AppId={{8E3C2F5A-7B1D-4C9E-A6F2-5D3B9E1C7A40}
AppName=Stigot
AppVersion={#AppVersion}
AppVerName=Stigot {#AppVersion}
AppPublisher=Stigot contributors
AppPublisherURL=https://github.com/Si7li/stigot
AppSupportURL=https://github.com/Si7li/stigot/issues
AppUpdatesURL=https://github.com/Si7li/stigot/releases
DefaultDirName={localappdata}\Programs\Stigot
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#Root}\dist
OutputBaseFilename=Stigot-Setup
SetupIconFile=stigot.ico
UninstallDisplayIcon={app}\stigot.ico
UninstallDisplayName=Stigot
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Stigot's own processes are stopped in PrepareToInstall below
CloseApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "german"; MessagesFile: "compiler:Languages\German.isl"
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"

[CustomMessages]
english.Watcher=Fetch artwork automatically when I add a non-Steam game (starts with Windows)
french.Watcher=Télécharger les images automatiquement quand j'ajoute un jeu non-Steam (démarre avec Windows)
spanish.Watcher=Descargar las imágenes automáticamente al añadir un juego ajeno a Steam (se inicia con Windows)
german.Watcher=Bilder automatisch laden, wenn ich ein Nicht-Steam-Spiel hinzufüge (startet mit Windows)
arabic.Watcher=تنزيل الصور تلقائيًا عند إضافة لعبة من خارج Steam (يبدأ مع Windows)
english.OpenPanel=Open Stigot
french.OpenPanel=Ouvrir Stigot
spanish.OpenPanel=Abrir Stigot
german.OpenPanel=Stigot öffnen
arabic.OpenPanel=فتح Stigot

[Tasks]
Name: "watcher"; Description: "{cm:Watcher}"

[Files]
Source: "{#Root}\build\python\*"; DestDir: "{app}\python"; Flags: ignoreversion recursesubdirs
Source: "{#Root}\stigot.py"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "{#Root}\stigot_themes.py"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "{#Root}\stigot_games.py"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "{#Root}\stigot_deck.py"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "{#Root}\stigot_setup.py"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "{#Root}\stigot_ui.py"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "{#Root}\web\*"; DestDir: "{app}\app\web"; Flags: ignoreversion
Source: "install-kind.txt"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "stigot.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Root}\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion

[InstallDelete]
; files of an older version that are not in this one
Type: filesandordirs; Name: "{app}\app"

[Icons]
; the control panel, in the Start menu
Name: "{autoprograms}\Stigot"; Filename: "{#PyW}"; Parameters: "-I ""{app}\app\stigot_ui.py"""; \
  WorkingDir: "{app}\app"; IconFilename: "{app}\stigot.ico"; Comment: "Stigot control panel"
; the artwork watcher, at login (the panel's Settings switch adds or removes this same shortcut)
Name: "{userstartup}\Stigot"; Filename: "{#PyW}"; Parameters: "-I ""{app}\app\stigot.py"" --watch"; \
  WorkingDir: "{app}\app"; IconFilename: "{app}\stigot.ico"; Tasks: watcher

[Run]
Filename: "{#PyW}"; Parameters: "-I ""{app}\app\stigot.py"" --watch"; WorkingDir: "{app}\app"; \
  Flags: nowait runhidden; Tasks: watcher
Filename: "{#PyW}"; Parameters: "-I ""{app}\app\stigot_ui.py"""; WorkingDir: "{app}\app"; \
  Description: "{cm:OpenPanel}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
{ Stops running Stigot processes (the watcher and the panel) so their files can be replaced or
  removed, found through WMI and ended with taskkill: any Python running from this install's
  own python folder, and any other Python whose command line mentions stigot (a zip install). }
function VarText(V: Variant): String;
begin
  if VarIsNull(V) or VarIsEmpty(V) then
    Result := ''
  else
    Result := Lowercase(V);
end;

procedure StopStigot();
var
  Locator, Service, Procs, Proc: Variant;
  I, Code, Stopped: Integer;
  Name, Exe, Line, Own: String;
begin
  Own := Lowercase(ExpandConstant('{app}\python\'));
  Stopped := 0;
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('.', 'root\CIMV2');
    Procs := Service.ExecQuery('SELECT Name, ProcessId, ExecutablePath, CommandLine FROM Win32_Process');
    for I := 0 to Procs.Count - 1 do
    begin
      Proc := Procs.ItemIndex(I);
      Name := VarText(Proc.Name);
      Exe := VarText(Proc.ExecutablePath);
      Line := VarText(Proc.CommandLine);
      if (Pos('python', Name) = 1) and ((Pos(Own, Exe) = 1) or (Pos('stigot', Line) > 0)) then
      begin
        Log('Stopping ' + Name + ' (' + IntToStr(Proc.ProcessId) + ')');
        Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /PID ' + IntToStr(Proc.ProcessId), '', SW_HIDE,
             ewWaitUntilTerminated, Code);
        Stopped := Stopped + 1;
      end;
    end;
    if Stopped > 0 then
      Sleep(1000);   { let Windows release the files }
  except
    Log('Could not look for running Stigot processes: ' + GetExceptionMessage);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopStigot();
  Result := '';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    StopStigot();
end;
