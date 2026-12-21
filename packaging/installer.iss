; Inno Setup: installs for the current user, starts with Windows, removes cleanly.
#define Version GetEnv("GA_VERSION")
[Setup]
AppId={{7B0C2B0E-5E7B-4C8E-9A51-2F6D1C0A9E11}
AppName=PoE2 Gear Advisor
AppVersion={#Version}
DefaultDirName={localappdata}\Programs\poe2-gear-advisor
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=poe2-gear-advisor-{#Version}-setup
Compression=lzma2
SolidCompression=yes
UninstallDisplayName=PoE2 Gear Advisor
CloseApplications=force

[Files]
Source: "..\dist\poe2-gear-advisor\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{userprograms}\PoE2 Gear Advisor"; Filename: "{app}\poe2-gear-advisor.exe"
Name: "{userstartup}\PoE2 Gear Advisor"; Filename: "{app}\poe2-gear-advisor.exe"

[Run]
Filename: "{app}\poe2-gear-advisor.exe"; Description: "Start now (it waits for the game)"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM poe2-gear-advisor.exe"; Flags: runhidden; RunOnceId: "stop"
