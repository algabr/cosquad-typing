; The installer for Windows: for one user, without questions and without the administrator's password.
Unicode true
!include MUI2.nsh
!include LogicLib.nsh
!include WinVer.nsh
!include x64.nsh

!define NAME "Cosquad Typing"
!define EXE "$INSTDIR\${NAME}.exe"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\CosquadTyping"
!define DATA "$LOCALAPPDATA\${NAME}"

Name "${NAME}"
OutFile "${OUT}"
InstallDir "$LOCALAPPDATA\Programs\${NAME}"
RequestExecutionLevel user
SetCompressor /SOLID lzma
ManifestDPIAware true
BrandingText "${NAME} ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=0 "ProductName" "${NAME}"
VIAddVersionKey /LANG=0 "CompanyName" "Cosquad"
VIAddVersionKey /LANG=0 "FileDescription" "${NAME} installer"
VIAddVersionKey /LANG=0 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=0 "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=0 "LegalCopyright" "GPL-3.0-or-later"

!define MUI_ICON "cosquad-typing.ico"
!define MUI_UNICON "cosquad-typing.ico"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "${EXE}"
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "Arabic"
!insertmacro MUI_LANGUAGE "SimpChinese"
!insertmacro MUI_LANGUAGE "SpanishInternational"

LangString OLD ${LANG_ENGLISH} "${NAME} needs Windows 10 or 11, 64-bit."
LangString OLD ${LANG_ARABIC} "يحتاج ${NAME} إلى Windows 10 أو 11 بإصدار 64 بت."
LangString OLD ${LANG_SIMPCHINESE} "${NAME} 需要 64 位的 Windows 10 或 11。"
LangString OLD ${LANG_SPANISHINTERNATIONAL} "${NAME} necesita Windows 10 u 11 de 64 bits."
LangString RUNS ${LANG_ENGLISH} "${NAME} is still running. Please quit it, then try again."
LangString RUNS ${LANG_ARABIC} "ما زال ${NAME} يعمل. أنهِه من فضلك ثم حاول مجددًا."
LangString RUNS ${LANG_SIMPCHINESE} "${NAME} 仍在运行。请先退出，然后重试。"
LangString RUNS ${LANG_SPANISHINTERNATIONAL} "${NAME} sigue abierto. Ciérralo y vuelve a intentarlo."
LangString ALL ${LANG_ENGLISH} "Also delete your languages, words and settings?"
LangString ALL ${LANG_ARABIC} "هل تريد أيضًا حذف لغاتك وكلماتك وإعداداتك؟"
LangString ALL ${LANG_SIMPCHINESE} "是否同时删除你的语言、词语和设置？"
LangString ALL ${LANG_SPANISHINTERNATIONAL} "¿Borrar también tus idiomas, palabras y ajustes?"

Var Running

; Ends the app if it runs, and waits until its files are free.
!macro QUIT
    StrCpy $Running ""
    ${If} ${FileExists} "${EXE}"
        again:
        ClearErrors
        FileOpen $0 "${EXE}" a
        ${If} ${Errors}
            StrCpy $Running "yes"
            ExecWait '"${EXE}" --quit'
            StrCpy $1 0
            ${Do}
                Sleep 200
                IntOp $1 $1 + 1
                ClearErrors
                FileOpen $0 "${EXE}" a
                ${IfNot} ${Errors}
                    ${Break}
                ${EndIf}
            ${LoopUntil} $1 > 50
            ${If} ${Errors}
                MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(RUNS)" /SD IDCANCEL IDRETRY again
                SetErrorLevel 2
                Abort
            ${EndIf}
        ${EndIf}
        FileClose $0
    ${EndIf}
!macroend

Function .onInit
    ${IfNot} ${RunningX64}
    ${OrIfNot} ${AtLeastWin10}
        MessageBox MB_ICONSTOP "$(OLD)" /SD IDOK
        SetErrorLevel 3
        Abort
    ${EndIf}
FunctionEnd

Section
    !insertmacro QUIT
    RMDir /r "$INSTDIR\app" ; of the version before
    RMDir /r "$INSTDIR\runtime"
    SetOutPath "$INSTDIR"
    File /r "${FILES}\*.*"
    WriteUninstaller "$INSTDIR\uninstall.exe"
    CreateShortCut "$SMPROGRAMS\${NAME}.lnk" "${EXE}"
    WriteRegStr HKCU "${KEY}" "DisplayName" "${NAME}"
    WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
    WriteRegStr HKCU "${KEY}" "Publisher" "Cosquad"
    WriteRegStr HKCU "${KEY}" "DisplayIcon" "${EXE}"
    WriteRegStr HKCU "${KEY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${KEY}" "URLInfoAbout" "https://github.com/algabr/cosquad-typing"
    WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\uninstall.exe"'
    WriteRegStr HKCU "${KEY}" "QuietUninstallString" '"$INSTDIR\uninstall.exe" /S'
    WriteRegDWORD HKCU "${KEY}" "EstimatedSize" ${SIZE}
    WriteRegDWORD HKCU "${KEY}" "NoModify" 1
    WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
    ${If} ${Silent}
    ${AndIf} $Running == "yes"
        Exec '"${EXE}"'
    ${EndIf}
SectionEnd

Section Uninstall
    !insertmacro QUIT
    RMDir /r "$INSTDIR\app"
    RMDir /r "$INSTDIR\runtime"
    RMDir /r "$INSTDIR\licenses"
    Delete "${EXE}"
    Delete "$INSTDIR\LICENSE.txt"
    Delete "$INSTDIR\THIRD-PARTY.txt"
    Delete "$INSTDIR\uninstall.exe"
    RMDir "$INSTDIR" ; only if nothing else is there
    Delete "$SMPROGRAMS\${NAME}.lnk"
    DeleteRegKey HKCU "${KEY}"
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "${NAME}"
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run" "${NAME}"
    MessageBox MB_YESNO|MB_DEFBUTTON2|MB_ICONQUESTION "$(ALL)" /SD IDNO IDNO kept
    Delete "${DATA}\languages\*.tzf"
    Delete "${DATA}\languages\*.part"
    RMDir "${DATA}\languages"
    Delete "${DATA}\settings.ini"
    Delete "${DATA}\log.txt"
    RMDir "${DATA}"
    kept:
SectionEnd
