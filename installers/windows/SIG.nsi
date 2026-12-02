Unicode true
Name "SIG"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\SIG"
RequestExecutionLevel user
SetCompressor /SOLID lzma
Icon "${STAGING}\sig.ico"
UninstallIcon "${STAGING}\sig.ico"
VIProductVersion "1.0.0.0"
VIAddVersionKey /LANG=1057 "ProductName" "SIG"
VIAddVersionKey /LANG=1057 "CompanyName" "SIG Department of Treasury"
VIAddVersionKey /LANG=1057 "FileDescription" "Installer SIG untuk Windows"
VIAddVersionKey /LANG=1057 "FileVersion" "1.0.0"
VIAddVersionKey /LANG=1057 "LegalCopyright" "SIG Department of Treasury"

!include "MUI2.nsh"
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Indonesian"

!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\SIG"

Section "SIG"
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  File "${STAGING}\SIG.exe"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortCut "$SMPROGRAMS\SIG.lnk" "$INSTDIR\SIG.exe"
  CreateShortCut "$DESKTOP\SIG.lnk" "$INSTDIR\SIG.exe"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "SIG"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "1.0.0"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "SIG Department of Treasury"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\SIG.exe"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  Delete "$SMPROGRAMS\SIG.lnk"
  Delete "$DESKTOP\SIG.lnk"
  Delete "$INSTDIR\SIG.exe"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
SectionEnd
