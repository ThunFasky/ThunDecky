[Setup]
AppId={{4B0F40FF-6E6E-4967-8F83-5EA8B7265D03}
AppName=ThunDecky
AppVersion={#AppVersion}
AppPublisher=ThunFasky
AppPublisherURL=https://github.com/ThunFasky/ThunDecky
AppSupportURL=https://github.com/ThunFasky/ThunDecky/issues
AppUpdatesURL=https://github.com/ThunFasky/ThunDecky/releases
DefaultDirName={localappdata}\Programs\ThunDecky
UsePreviousAppDir=yes
DisableDirPage=auto
DefaultGroupName=ThunDecky
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
SetupIconFile=..\assets\ui\ThunDuckyAppIcon.ico
UninstallDisplayIcon={app}\ThunDecky.exe
OutputBaseFilename=ThunDecky-{#AppVersion}-Windows-x64-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
VersionInfoVersion={#AppVersion}

[Languages]
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "{#AppBuild}\ThunDecky.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppBuild}\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#FFmpegBuild}\ffmpeg.exe"; DestDir: "{app}\_internal\ffmpeg"; Flags: ignoreversion
Source: "{#FFmpegBuild}\ffprobe.exe"; DestDir: "{app}\_internal\ffmpeg"; Flags: ignoreversion
Source: "{#FFmpegBuild}\COPYING.LGPLv2.1"; DestDir: "{app}\_internal\ffmpeg"; Flags: ignoreversion

[Icons]
Name: "{group}\ThunDecky"; Filename: "{app}\ThunDecky.exe"; WorkingDir: "{app}"
Name: "{userdesktop}\ThunDecky"; Filename: "{app}\ThunDecky.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\ThunDecky.exe"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,ThunDecky}"; Flags: nowait postinstall skipifsilent

[CustomMessages]
japanese.Update=更新
english.Update=Update
japanese.UpdateTitle=ThunDecky をバージョン {#AppVersion} に更新します
english.UpdateTitle=Update ThunDecky to version {#AppVersion}
japanese.UpdateInfo=現在のインストール先を使用し、設定とジャケットを引き継ぎます。
english.UpdateInfo=Setup will use the current location and keep your settings and artwork.
japanese.UpToDate=同じバージョンまたは新しいバージョンの ThunDecky が既にインストールされています。
english.UpToDate=This version of ThunDecky or a newer one is already installed.

[Code]
const
  AppKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{4B0F40FF-6E6E-4967-8F83-5EA8B7265D03}_is1';

var
  UpdateDir: String;

function IsPlayerDir(const Dir: String): Boolean;
begin
  Result := FileExists(AddBackslash(Dir) + 'ThunDecky.exe') and
    FileExists(AddBackslash(Dir) + '_internal\assets\ui\ThunDuckyAppIcon.ico');
end;

function InitializeSetup(): Boolean;
var
  Dir, Previous: String;
  InstalledVersion, SetupVersion: Int64;
begin
  Result := True;
  if RegQueryStringValue(HKCU64, AppKey, 'InstallLocation', Dir) and (Dir <> '') then
  begin
    UpdateDir := RemoveBackslashUnlessRoot(Dir);
    if FileExists(AddBackslash(Dir) + 'ThunDecky.exe') and
       RegQueryStringValue(HKCU64, AppKey, 'DisplayVersion', Previous) and
       StrToVersion(Previous, InstalledVersion) and StrToVersion('{#AppVersion}', SetupVersion) and
       (ComparePackedVersion(InstalledVersion, SetupVersion) >= 0) then
    begin
      SuppressibleMsgBox(CustomMessage('UpToDate'), mbInformation, MB_OK, IDOK);
      Result := False;
    end;
  end
  else if IsPlayerDir(ExpandConstant('{src}')) then
    UpdateDir := ExpandConstant('{src}')
  else if IsPlayerDir(ExpandConstant('{src}\ThunDecky')) then
    UpdateDir := ExpandConstant('{src}\ThunDecky');
end;

procedure InitializeWizard();
begin
  if UpdateDir <> '' then
  begin
    WizardForm.DirEdit.Text := UpdateDir;
    Log('Updating ThunDecky in ' + UpdateDir);
  end;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := (UpdateDir <> '') and (PageID = wpSelectDir);
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if (UpdateDir <> '') and (CurPageID = wpReady) then
  begin
    WizardForm.PageNameLabel.Caption := CustomMessage('UpdateTitle');
    WizardForm.ReadyLabel.Caption := CustomMessage('UpdateInfo');
    WizardForm.NextButton.Caption := CustomMessage('Update');
  end;
end;
