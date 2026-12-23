#ifndef Version
  #error Missing version
#endif
[Setup]
AppId=org.ai-intel-reader.desktop
AppName=AI Intel Reader
AppVersion={#Version}
AppPublisher=AI Intel Reader
AppPublisherURL=https://github.com/HUA1255/ai-intel-reader
DefaultDirName={localappdata}\Programs\AI Intel Reader
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\AI Intel Reader.exe
SetupIconFile=..\..\client\apps\desktop\resources\icon.ico
OutputDir=..\..\dist\release
OutputBaseFilename=AI-Intel-Reader-windows-x64-setup
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
CloseApplications=yes
RestartApplications=no

[Files]
Source: "..\..\dist\Windows\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\AI Intel Reader"; Filename: "{app}\AI Intel Reader.exe"

[Run]
Filename: "{app}\AI Intel Reader.exe"; Description: "Launch AI Intel Reader"; Flags: postinstall skipifsilent nowait
