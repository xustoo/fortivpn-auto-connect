; =============================================================================
; FortiVPN Auto-Connect - Windows kurulum sihirbazi (Inno Setup 6)
;
; Derleme: Windows\installer\build.ps1 (once PyInstaller ciktisini ve
; openconnect installer'ini build\ klasorune hazirlar, sonra bu betigi derler).
; Cikti:   build\FortiVPN-Setup.exe
;
; Sihirbaz tek UAC istemiyle:
;   - FortiVPN.exe'yi (Python gerektirmez) Program Files'a kopyalar,
;   - openconnect yoksa paketlenmis resmi installer'i sessiz kurar,
;   - FortiVPN-AutoConnect gorevini kaydeder (kisayollar UAC sormaz),
;   - Baslat menusu / masaustu kisayolu ve kaldirici olusturur.
; Ayarlar (.env) %APPDATA%\FortiVPN altinda tutulur; uygulama icinden duzenlenir.
; =============================================================================

#ifndef AppVersion
  #define AppVersion "0.0.0-dev"
#endif
#define AppName "FortiVPN Auto-Connect"
#define AppExe "FortiVPN.exe"
#define TaskName "FortiVPN-AutoConnect"
#define RepoUrl "https://github.com/xustoo/fortivpn-auto-connect"
#define BuildDir "..\..\build"

[Setup]
AppId={{BF55D65E-520A-4CBA-ADD2-617ECBDD07E3}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=xustoo
AppPublisherURL={#RepoUrl}
AppSupportURL={#RepoUrl}/issues
AppUpdatesURL={#RepoUrl}/releases
DefaultDirName={autopf}\FortiVPN
DefaultGroupName=FortiVPN
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\..\LICENSE
OutputDir={#BuildDir}
OutputBaseFilename=FortiVPN-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\FortiVPN.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
turkish.InstallOpenConnect=openconnect VPN istemcisini kur (v9.21, Wintun sürücüsü dahil)
english.InstallOpenConnect=Install the openconnect VPN client (v9.21, includes the Wintun driver)
turkish.VpnClientGroup=VPN istemcisi:
english.VpnClientGroup=VPN client:
turkish.InstallingOpenConnect=openconnect kuruluyor...
english.InstallingOpenConnect=Installing openconnect...
turkish.RegisteringTask=Yönetici görevi kaydediliyor...
english.RegisteringTask=Registering the elevated task...
turkish.WebView2Missing=Microsoft Edge WebView2 Runtime bulunamadı. FortiVPN arayüzü için gereklidir.%n%nKurulumdan sonra şu adresten yükleyin:%nhttps://go.microsoft.com/fwlink/p/?LinkId=2124703%n%nKuruluma devam edilsin mi?
english.WebView2Missing=Microsoft Edge WebView2 Runtime was not found. FortiVPN needs it for its interface.%n%nInstall it after setup from:%nhttps://go.microsoft.com/fwlink/p/?LinkId=2124703%n%nContinue with setup?

[Tasks]
Name: "openconnect"; Description: "{cm:InstallOpenConnect}"; GroupDescription: "{cm:VpnClientGroup}"; Check: not OpenConnectInstalled
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#BuildDir}\dist\FortiVPN\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\register_task.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#BuildDir}\openconnect-installer.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Tasks: openconnect

[InstallDelete]
; Eski betik kurulumunun (Windows\Kurulum.bat) biraktigi .bat baslaticisi
Type: files; Name: "{userdesktop}\FortiVPN_Baslat.bat"

[Icons]
Name: "{autoprograms}\FortiVPN"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\FortiVPN"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{tmp}\openconnect-installer.exe"; Parameters: "/S"; StatusMsg: "{cm:InstallingOpenConnect}"; Tasks: openconnect
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\register_task.ps1"" -AppExe ""{app}\{#AppExe}"""; StatusMsg: "{cm:RegisteringTask}"; Flags: runhidden
; Kurulumdan yukseltilmemis olarak acilir; uygulama gorevi tetikleyip yonetici olarak yeniden baslar.
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,FortiVPN}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/f /t /im {#AppExe}"; Flags: runhidden; RunOnceId: "StopApp"
Filename: "{sys}\schtasks.exe"; Parameters: "/delete /tn ""{#TaskName}"" /f"; Flags: runhidden; RunOnceId: "DeleteTask"

[Code]
function OpenConnectInstalled: Boolean;
begin
  Result := FileExists(ExpandConstant('{commonpf64}\OpenConnect\openconnect.exe')) or
            FileExists(ExpandConstant('{commonpf32}\OpenConnect\openconnect.exe'));
end;

function WebView2Installed: Boolean;
var
  Version: String;
begin
  Result :=
    (RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0')) or
    (RegQueryStringValue(HKCU, 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0'));
end;

function InitializeSetup: Boolean;
begin
  Result := True;
  if not WebView2Installed then
    Result := WizardSilent or
              (MsgBox(CustomMessage('WebView2Missing'), mbConfirmation, MB_YESNO) = IDYES);
end;

// Guncellemede calisan uygulamayi (ve acik openconnect tunelini) kapat ki
// dosyalar degistirilebilsin.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/f /t /im {#AppExe}', '', SW_HIDE,
       ewWaitUntilTerminated, ResultCode);
  Result := '';
end;
