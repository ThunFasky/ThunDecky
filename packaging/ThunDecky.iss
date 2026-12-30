[Setup]
AppId={{4B0F40FF-6E6E-4967-8F83-5EA8B7265D03}
AppName=ThunDecky
AppVersion={#AppVersion}
AppPublisher=ThunFasky
AppPublisherURL=https://github.com/ThunFasky/ThunDecky
AppSupportURL=https://github.com/ThunFasky/ThunDecky/issues
AppUpdatesURL=https://github.com/ThunFasky/ThunDecky/releases
DefaultDirName={localappdata}\Programs\ThunDecky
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

[Run]
Filename: "{app}\ThunDecky.exe"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,ThunDecky}"; Flags: nowait postinstall skipifsilent
