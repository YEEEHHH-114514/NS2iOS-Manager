[Setup]
AppId=NS2iOSManager.Local
AppName=NS2iOS Manager
AppVersion=0.8
VersionInfoVersion=0.80.0.0
DefaultDirName={code:Locate}
DefaultGroupName=NS2iOS Manager
UsePreviousAppDir=not IsPortable
UsePreviousTasks=yes
DisableDirPage=no
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
UninstallFilesDir={app}\Runtime\Uninstall
Uninstallable=yes
CreateUninstallRegKey=not IsPortable
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.18362
WizardStyle=modern
CloseApplications=no
RestartApplications=no
OutputDir=dist
OutputBaseFilename=NS2iOS-Manager-Setup-0.8-x64
Compression=lzma2/fast
SolidCompression=yes
SetupIconFile=Brand\NS.ico
UninstallDisplayIcon={app}\Manager.exe
[Languages]
Name: "chs"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"
[Dirs]
Name: "{app}\Runtime\GameLibrary"; Flags: uninsneveruninstall
Name: "{app}\Games"; Flags: uninsneveruninstall
Name: "{app}\Keys-Firmware"; Flags: uninsneveruninstall
Name: "{app}\Converted"; Flags: uninsneveruninstall
[Files]
Source: "build\App\Manager.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "build\App\Uninstall.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "build\App\Runtime\*"; DestDir: "{app}\Runtime"; Excludes: "*.keys,*.ipa,*.img,*.xci,*.nsp,*.nca,*.nsz,settings.ini,GameLibrary\*,GameLibrary,*.module,*.shell,__pycache__,*.pyc,bin\*.exe,Previous,Uninstall,Diagnostics,docs\images,docs\images\*"; Flags: ignoreversion recursesubdirs
[Icons]
Name: "{group}\NS2iOS Manager"; Filename: "{app}\Manager.exe"; Check: not IsPortable
Name: "{autodesktop}\NS2iOS Manager"; Filename: "{app}\Manager.exe"; Tasks: desktopicon; Check: not IsPortable
[Run]
Filename: "{app}\Manager.exe"; Description: "启动 NS2iOS Manager"; Flags: nowait postinstall skipifsilent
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
  Key := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\NS2iOSManager.Local_is1';
  if RegQueryStringValue(HKCU, Key, 'InstallLocation', Dir) or
     RegQueryStringValue(HKCU, Key, 'Inno Setup: App Path', Dir) then
    if FileExists(AddBackslash(Dir)+'Manager.exe') then Result := RemoveBackslashUnlessRoot(Dir);
end;

function Locate(Param: String): String;
begin
  Result := Installed;
  if Result='' then Result := ExpandConstant('{localappdata}\Programs\NS2iOS Manager');
  if (not FileExists(AddBackslash(Result)+'Manager.exe')) and
     FileExists(ExpandConstant('{src}\Manager.exe')) then Result := ExpandConstant('{src}');
end;

function ValidateDir(Dir: String): String;
var
  Exe, Runtime, Old, Registered: String;
  Major, Minor: Cardinal;
  HasLocal: Boolean;
begin
  Result := '';
  Registered := Installed;
  if (Registered<>'') and (CompareText(RemoveBackslashUnlessRoot(ExpandFileName(Dir)),ExpandFileName(Registered))<>0) then begin
    Result := '检测到已安装的 NS2iOS Manager，请返回原目录更新，或在原位置卸载后再全新安装：'+Registered;
    exit;
  end;
  Exe := AddBackslash(Dir)+'Manager.exe';
  Runtime := AddBackslash(Dir)+'Runtime\';
  HasLocal := FileExists(Runtime+'convert.py') or FileExists(Runtime+'keycheck.py');
  if not FileExists(Exe) then begin
    if HasLocal or FileExists(Runtime+'library.py') or FileExists(Runtime+'python.exe') or
       FileExists(Runtime+'vault.py') or FileExists(AddBackslash(Dir)+'Uninstall.exe') then
      Result := '发现不完整的旧版目录，请先恢复原程序或选择新的空目录。';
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
  if (not HasLocal) or (Major=73) then begin
    Result := '这是 Library 游戏库版目录。请使用 Library 安装包，或选择新的空目录安装标准版。';
    exit;
  end;
  if (Major<>72) and (Major<>74) and (Major<>80) then begin
    Result := '不支持从这个版本覆盖安装：'+Old+'。请使用对应版本的更新方式，或选择新的空目录安装 0.8。';
    exit;
  end;
  if not FileExists(Runtime+'vault.py') or not FileExists(Runtime+'deploy.py') or
     not FileExists(Runtime+'usb_transfer.py') or not FileExists(Runtime+'convert.py') or
     not FileExists(Runtime+'keycheck.py') or not FileExists(Runtime+'pack.py') then begin
    Result := '需要完整的 0.72、0.74 或 0.8 标准版环境。当前版本为 '+Old+'。';
    exit;
  end;
  if Result='' then Log('Validated 0.8 full install/update from '+Old);
end;

procedure InitializeWizard;
begin
  WizardForm.SelectDirLabel.Caption := '将安装或更新 NS2iOS Manager 0.8。已存在旧版时会自动识别，原有游戏、配置和永久程序库会保留。';
end;

procedure CurPageChanged(CurPageID: Integer);
var
  Version: String;
begin
  if CurPageID=wpSelectDir then begin
    if GetVersionNumbersString(AddBackslash(WizardDirValue)+'Manager.exe',Version) then
      WizardForm.SelectDirLabel.Caption := '已发现 '+Version+'，将更新至 0.8。保留游戏、配置、永久程序库和运行环境。';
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
