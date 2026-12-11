[Setup]
AppName=Maxse
AppVersion=0.2.0
AppPublisher=Maxse contributors
DefaultDirName={localappdata}\Maxse
DefaultGroupName=Maxse
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=MaxseSetup
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName=Maxse

[Files]
Source: "..\..\dist\Maxse\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Maxse"; Filename: "{app}\Maxse.exe"
Name: "{group}\Uninstall Maxse"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\Maxse.exe"; Description: "Start Maxse"; Flags: nowait postinstall skipifsilent unchecked
