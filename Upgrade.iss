#define Identity "NS2iOSManager.Local"
#define Product "NS2iOS Manager"
#define OutputName "NS2iOS-Manager-Update-0.8-x64"
[Setup]
AppId={#Identity}
AppName={#Product}
AppVersion=0.8
VersionInfoVersion=0.80.0.0
DefaultDirName={code:Locate}
DefaultGroupName={#Product}
UsePreviousAppDir=not IsPortable
UsePreviousTasks=yes
DisableDirPage=no
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
UninstallFilesDir={app}\Runtime\Uninstall
CreateUninstallRegKey=not IsPortable
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.18362
WizardStyle=modern
CloseApplications=no
RestartApplications=no
OutputDir=dist
OutputBaseFilename={#OutputName}
Compression=lzma2/fast
SolidCompression=yes
UninstallDisplayIcon={app}\Manager.exe
SetupIconFile=Brand\NS.ico
[Languages]
Name: "chs"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"
[Dirs]
Name: "{app}\Runtime\GameLibrary"; Flags: uninsneveruninstall
Name: "{app}\Games"; Flags: uninsneveruninstall
Name: "{app}\Converted"; Flags: uninsneveruninstall
[Files]
Source: "build\App\Manager.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "pack.py"; DestDir: "{app}\Runtime"; Flags: ignoreversion
Source: "deploy.py"; DestDir: "{app}\Runtime"; Flags: ignoreversion
Source: "library.py"; DestDir: "{app}\Runtime"; Flags: ignoreversion
Source: "vault.py"; DestDir: "{app}\Runtime"; Flags: ignoreversion
[Icons]
Name: "{group}\{#Product}"; Filename: "{app}\Manager.exe"; Check: not IsPortable
Name: "{autodesktop}\{#Product}"; Filename: "{app}\Manager.exe"; Tasks: desktopicon; Check: not IsPortable
[Run]
Filename: "{app}\Manager.exe"; Description: "启动 {#Product}"; Flags: nowait postinstall skipifsilent
[Code]
function IsPortable: Boolean;
begin
  Result := ExpandConstant('{param:portable|0}') = '1';
end;

function Installed: String;
var
  Key, Dir: String;
begin
  Result := '';
  if IsPortable then exit;
  Key := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#Identity}_is1';
  if RegQueryStringValue(HKCU, Key, 'InstallLocation', Dir) or
     RegQueryStringValue(HKCU, Key, 'Inno Setup: App Path', Dir) then
    if FileExists(AddBackslash(Dir)+'Manager.exe') then Result := RemoveBackslashUnlessRoot(Dir);
end;

function Locate(Param: String): String;
begin
  Result := Installed;
  if Result='' then Result := ExpandConstant('{localappdata}\Programs\{#Product}');
  if (not FileExists(AddBackslash(Result)+'Manager.exe')) and
     FileExists(ExpandConstant('{src}\Manager.exe')) then Result := ExpandConstant('{src}');
end;

function ValidateDir(Dir: String): String;
var
  Exe, Runtime, Old, Registered: String;
  Major, Minor: Cardinal;
  Local: Boolean;
begin
  Result := '';
  Registered := Installed;
  if (Registered<>'') and (CompareText(RemoveBackslashUnlessRoot(ExpandFileName(Dir)),ExpandFileName(Registered))<>0) then begin
    Result := '检测到同版系安装，请返回原目录更新：'+Registered;
    exit;
  end;
  Exe := AddBackslash(Dir)+'Manager.exe';
  Runtime := AddBackslash(Dir)+'Runtime\';
  Local := FileExists(Runtime+'convert.py') or FileExists(Runtime+'keycheck.py');
  if not FileExists(Exe) then begin
    Result := '此更新包需要已有的 0.72、0.74 或 0.8 标准版。请选择包含 Manager.exe 的原安装目录。';
    exit;
  end;
  if not GetVersionNumbers(Exe,Major,Minor) or not GetVersionNumbersString(Exe,Old) or
     not FileExists(Runtime+'library.py') or not FileExists(Runtime+'python.exe') then begin
    Result := '无法识别已有安装，已停止覆盖。请确认选择的是完整的管理器目录。';
    exit;
  end;
  if (Major>80) or ((Major=80) and (Minor>0)) then begin
    Result := '已有更新版本 '+Old+'，不能降级至 0.8。';
    exit;
  end;
  if not Local or (Major=73) then Result := '不能在 Library 目录安装标准版更新。请使用 Library 安装包。'
  else if ((Major<>72) and (Major<>74) and (Major<>80)) or not FileExists(Runtime+'vault.py') or
          not FileExists(Runtime+'deploy.py') or not FileExists(Runtime+'usb_transfer.py') or
          not FileExists(Runtime+'convert.py') or not FileExists(Runtime+'keycheck.py') then
    Result := '需要完整的 0.72、0.74 或 0.8 标准版环境。当前版本为 '+Old+'。';
  if Result='' then Log('Validated upgrade from '+Old+' to 0.8');
end;

procedure InitializeWizard;
begin
  WizardForm.SelectDirLabel.Caption := '自动查找同版系安装。更新前请退出管理器，无需卸载。';
end;

procedure CurPageChanged(CurPageID: Integer);
var
  Version: String;
begin
  if CurPageID=wpSelectDir then begin
    if GetVersionNumbersString(AddBackslash(WizardDirValue)+'Manager.exe',Version) then
      WizardForm.SelectDirLabel.Caption := '已发现 '+Version+'，将更新至 0.8。保留游戏、存档和永久程序库。';
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Error: String;
begin
  Result := True;
  if (CurPageID=wpSelectDir) and not WizardSilent then begin
    Error := ValidateDir(WizardDirValue);
    if Error<>'' then begin MsgBox(Error,mbError,MB_OK); Result := False; end;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Exe: String;
  H: TFileStream;
begin
  Result := ValidateDir(WizardDirValue);
  if Result<>'' then exit;
  Exe := AddBackslash(WizardDirValue)+'Manager.exe';
  if FileExists(Exe) then begin
    try
      H := TFileStream.Create(Exe, fmOpenReadWrite or fmShareExclusive);
      H.Free;
    except
      Result := '无法更新程序。请关闭所有管理器窗口，并确认目录可写。';
    end;
  end;
  if Result<>'' then Log(Result);
end;
