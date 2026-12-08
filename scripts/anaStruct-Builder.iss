#define AppName "anaStruct Builder"
#define AppVersion "0.1.1"
#define AppExe "anaStruct Builder.exe"

[Setup]
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={autopf}\anaStruct Builder
DefaultGroupName=anaStruct Builder
OutputDir=dist
OutputBaseFilename=anaStruct Builder Setup
PrivilegesRequired=lowest

[Files]
Source: "..\dist\{#AppExe}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
