Unicode true
!include "MUI2.nsh"
!include "x64.nsh"
!include "FileFunc.nsh"

!define PRODUCT "Estúdio de Avatares — Memorlace"
!define LAUNCHER "Estudio de Avatares.exe"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\MemorlaceEstudioAvatares"

Name "${PRODUCT}"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\Memorlace\EstudioAvatares"
InstallDirRegKey HKCU "${UNINSTALL_KEY}" "InstallLocation"
RequestExecutionLevel user
SetCompressor /SOLID lzma
VIProductVersion "1.0.1.0"
VIAddVersionKey /LANG=2070 "ProductName" "${PRODUCT}"
VIAddVersionKey /LANG=2070 "CompanyName" "Memorlace"
VIAddVersionKey /LANG=2070 "FileDescription" "Instalador do Estúdio de Avatares"
VIAddVersionKey /LANG=2070 "FileVersion" "1.0.1"
VIAddVersionKey /LANG=2070 "ProductVersion" "1.0.1"
VIAddVersionKey /LANG=2070 "LegalCopyright" "Memorlace"

!define MUI_ICON "${STAGE}\estudio.ico"
!define MUI_UNICON "${STAGE}\estudio.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TEXT "Instala o estúdio para transformar uma fotografia frontal num retrato cartoon e num busto 3D.$\r$\n$\r$\nNa primeira abertura, o estúdio descarrega os componentes públicos necessários. Depois, a geração funciona neste computador."
!define MUI_FINISHPAGE_RUN "$INSTDIR\${LAUNCHER}"
!define MUI_FINISHPAGE_RUN_TEXT "Abrir o Estúdio de Avatares"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Portuguese"

Var Integrate

Function .onInit
    ${IfNot} ${IsNativeAMD64}
        MessageBox MB_ICONSTOP "Este instalador requer Windows x64."
        Abort
    ${EndIf}
    SetShellVarContext current
    StrCpy $Integrate 1
    ${GetParameters} $R0
    ClearErrors
    ${GetOptions} "$R0" "/NOINTEGRATION" $R1
    ${IfNot} ${Errors}
        StrCpy $Integrate 0
    ${EndIf}
FunctionEnd

Section "Estúdio de Avatares"
    SetOutPath "$INSTDIR"
    ClearErrors
    File /r "${STAGE}\*"
    ${If} ${Errors}
        MessageBox MB_ICONSTOP "Não foi possível atualizar todos os ficheiros. Fecha a janela do Estúdio de Avatares e volta a executar o instalador." /SD IDOK
        SetErrorLevel 1
        Abort
    ${EndIf}
    WriteUninstaller "$INSTDIR\Desinstalar.exe"
    ${If} $Integrate == 1
        CreateShortcut "$SMPROGRAMS\Estúdio de Avatares — Memorlace.lnk" "$INSTDIR\${LAUNCHER}"
        CreateShortcut "$DESKTOP\Estúdio de Avatares.lnk" "$INSTDIR\${LAUNCHER}"
        WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "${PRODUCT}"
        WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "1.0.1"
        WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "Memorlace"
        WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
        WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\${LAUNCHER}"
        WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Desinstalar.exe"'
        WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
        WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
    ${EndIf}
SectionEnd

Section "Uninstall"
    SetShellVarContext current
    ReadRegStr $0 HKCU "${UNINSTALL_KEY}" "InstallLocation"
    ${If} $0 == $INSTDIR
        Delete "$SMPROGRAMS\Estúdio de Avatares — Memorlace.lnk"
        Delete "$DESKTOP\Estúdio de Avatares.lnk"
        DeleteRegKey HKCU "${UNINSTALL_KEY}"
    ${EndIf}
    !include "${REMOVE_LIST}"
    Delete "$INSTDIR\Desinstalar.exe"
    RMDir "$INSTDIR"
SectionEnd
