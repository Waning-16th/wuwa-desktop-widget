; 鸣潮桌面挂件 安装脚本（Inno Setup 6）。由 build.ps1 调用：ISCC /DAppVersion=x.y.z
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6B0C6F3E-8E1B-4C0A-9C6E-5A2E7D1F0B11}
AppName=鸣潮桌面挂件
AppVersion={#AppVersion}
AppVerName=鸣潮桌面挂件 {#AppVersion}
AppPublisher=WuWa Desktop Widget contributors
DefaultDirName={localappdata}\Programs\WuWaWidget
DefaultGroupName=鸣潮桌面挂件
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputBaseFilename=WuWaWidget-Setup-{#AppVersion}
SetupIconFile=..\src\assets\icon.ico
UninstallDisplayIcon={app}\WuWaWidget.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ChangesEnvironment=yes
CloseApplications=yes

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "autostart"; Description: "开机自动启动挂件"; GroupDescription: "其他："
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "其他："; Flags: unchecked
Name: "addpath"; Description: "把 wuwactl 命令加入 PATH（方便 AI 助手调用）"; GroupDescription: "其他："

[Files]
Source: "..\dist\WuWaWidget.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\wuwactl.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\AGENTS.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\鸣潮桌面挂件"; Filename: "{app}\WuWaWidget.exe"
Name: "{group}\AI 交接文档 (AGENTS.md)"; Filename: "{app}\AGENTS.md"
Name: "{group}\卸载鸣潮桌面挂件"; Filename: "{uninstallexe}"
Name: "{autodesktop}\鸣潮桌面挂件"; Filename: "{app}\WuWaWidget.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "WuWaWidget"; \
  ValueData: """{app}\WuWaWidget.exe"""; Flags: uninsdeletevalue; Tasks: autostart
Root: HKCU; Subkey: "Environment"; ValueType: expandsz; ValueName: "Path"; ValueData: "{olddata};{app}"; \
  Check: NeedsAddPath(ExpandConstant('{app}')); Tasks: addpath

[Run]
Filename: "{app}\WuWaWidget.exe"; Description: "现在启动挂件"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{cmd}"; Parameters: "/c taskkill /f /im WuWaWidget.exe"; Flags: runhidden; RunOnceId: "KillWidget"

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
function NeedsAddPath(Dir: string): Boolean;
var
  Old: string;
begin
  if not RegQueryStringValue(HKEY_CURRENT_USER, 'Environment', 'Path', Old) then
  begin
    Result := True;
    exit;
  end;
  Result := Pos(';' + Uppercase(Dir) + ';', ';' + Uppercase(Old) + ';') = 0;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Old, Dir: string;
  P: Integer;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    Dir := ExpandConstant('{app}');
    if RegQueryStringValue(HKEY_CURRENT_USER, 'Environment', 'Path', Old) then
    begin
      P := Pos(';' + Uppercase(Dir), Uppercase(Old));
      if P > 0 then
      begin
        Delete(Old, P, Length(Dir) + 1);
        RegWriteStringValue(HKEY_CURRENT_USER, 'Environment', 'Path', Old);
      end;
    end;
    // 用户数据（%APPDATA%\WuWaWidget）保留，重装后活动数据和设置都还在
  end;
end;
