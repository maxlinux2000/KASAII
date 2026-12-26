; Instalador de KASAII para Windows (Inno Setup 6). Lo compila tools/windows/build.ps1:
;   ISCC.exe /DAppVersion=2.7.3 /DSrc=<carpeta preparada> /DOut=<carpeta de salida> kasaii.iss
; Se instala solo para el usuario, sin permisos de administrador, en %LOCALAPPDATA%\Programs\KASAII.
; Sin firma (de momento): Windows muestra «Windows protegió su PC» → «Más información» → «Ejecutar de todas formas».

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef Src
  #define Src "dist"
#endif
#ifndef Out
  #define Out "."
#endif

[Setup]
AppId={{325F72C9-8315-4911-A449-D0345EBB37BC}
AppName=KASAII
AppVersion={#AppVersion}
AppVerName=KASAII {#AppVersion}
AppPublisher=KASAII
AppPublisherURL=https://github.com/maxlinux2000/kasaii
DefaultDirName={localappdata}\Programs\KASAII
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
PrivilegesRequired=lowest
OutputDir={#Out}
OutputBaseFilename=KASAII-Setup-x64
SetupIconFile={#Src}\kasaii.ico
UninstallDisplayIcon={app}\kasaii.ico
UninstallDisplayName=KASAII
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
ShowLanguageDialog=auto
CloseApplications=no

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; versiones anteriores del instalador (Python «embeddable» y el programa en otra carpeta)
Type: filesandordirs; Name: "{app}\kasaii"
Type: filesandordirs; Name: "{app}\app"

[Files]
Source: "{#Src}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
; Los mismos nombres y sitios que usa KASAII al crear sus iconos: así no salen duplicados.
Name: "{userprograms}\KASAII"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\KASAII.pyw"" open"; WorkingDir: "{%USERPROFILE}"; IconFilename: "{app}\kasaii.ico"; Comment: "KASAII"
Name: "{userdesktop}\KASAII"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\KASAII.pyw"" open"; WorkingDir: "{%USERPROFILE}"; IconFilename: "{app}\kasaii.ico"; Comment: "KASAII"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\KASAII.pyw"" open"; WorkingDir: "{%USERPROFILE}"; Description: "{cm:LaunchProgram,KASAII}"; Flags: postinstall nowait skipifsilent

[UninstallRun]
; apaga KASAII (motor, servidores MCP y WebUI) antes de borrar sus ficheros; los datos de %USERPROFILE%\IA se quedan
Filename: "{app}\python\python.exe"; Parameters: """{app}\KASAII.pyw"" shutdown"; Flags: runhidden waituntilterminated; RunOnceId: "KasaiiShutdown"

[Code]
// Antes de copiar ficheros: apaga KASAII y cierra lo que siga en marcha (WebUI y servidores MCP con el Python de
// {app}, y los llama-server de %USERPROFILE%\IA). Si no, Windows no deja sustituir ficheros en uso.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var R: Integer; Ps: String;
begin
  if FileExists(ExpandConstant('{app}\KASAII.pyw')) then
    Exec(ExpandConstant('{app}\python\python.exe'), '"' + ExpandConstant('{app}\KASAII.pyw') + '" shutdown', '', SW_HIDE, ewWaitUntilTerminated, R);
  Ps := 'Get-CimInstance Win32_Process | Where-Object { ($_.ExecutablePath -like ''' + ExpandConstant('{app}') + '\*'') -or ($_.CommandLine -like ''*\IA\webui\app.py*'') -or (($_.Name -like ''llama-server*'') -and ($_.CommandLine -like ''*\IA\*'')) } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }';
  Exec('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -Command "' + Ps + '"', '', SW_HIDE, ewWaitUntilTerminated, R);
  Result := '';
end;
