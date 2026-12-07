; Instalador do CortesPro — gerado com NSIS (makensis)
; Instala por usuário (sem pedir administrador) em %LOCALAPPDATA%\Programs\CortesPro

Unicode true
!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "FileFunc.nsh"

!ifndef VERSION
  !define VERSION "1.0.0"
!endif
!define APPNAME "CortesPro"
!define PUBLISHER "CortesPro"
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\CortesPro"
!define RUNKEY "Software\Microsoft\Windows\CurrentVersion\Run"
!define PYW "$INSTDIR\runtime\python\pythonw.exe"
!define APPARGS '"$INSTDIR\app\app.py"'
!define ICON "$INSTDIR\app\static\brand\icone-app.ico"

Name "${APPNAME}"
OutFile "..\saida\CortesPro-Setup-${VERSION}.exe"
InstallDir "$LOCALAPPDATA\Programs\CortesPro"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 64
BrandingText "CortesPro ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${APPNAME}"
VIAddVersionKey "FileDescription" "Instalador do CortesPro"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "CompanyName" "${PUBLISHER}"
VIAddVersionKey "LegalCopyright" "CortesPro"

!define MUI_ICON "icone-app.ico"
!define MUI_UNICON "icone-app.ico"
!define MUI_WELCOMEFINISHPAGE_BITMAP "lateral.bmp"
!define MUI_UNWELCOMEFINISHPAGE_BITMAP "lateral.bmp"
!define MUI_HEADERIMAGE
!define MUI_HEADERIMAGE_RIGHT
!define MUI_HEADERIMAGE_BITMAP "cabecalho.bmp"
!define MUI_ABORTWARNING

!define MUI_WELCOMEPAGE_TITLE "Bem-vindo ao CortesPro"
!define MUI_WELCOMEPAGE_TEXT "O CortesPro baixa suas lives, encontra os melhores momentos pelo áudio e pelo chat e gera cortes verticais com legenda, direto no seu PC.$\r$\n$\r$\nTudo o que ele precisa já vem junto neste instalador. Não é preciso instalar mais nada.$\r$\n$\r$\nClique em Próximo para continuar."
!insertmacro MUI_PAGE_WELCOME

!define MUI_COMPONENTSPAGE_NODESC
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES

!define MUI_FINISHPAGE_TITLE "CortesPro instalado"
!define MUI_FINISHPAGE_TEXT "Pronto! O CortesPro abre no seu navegador. Enquanto estiver aberto, ele fica no ícone ao lado do relógio do Windows.$\r$\n$\r$\nSeus cortes ficam na pasta CortesPro, dentro da sua pasta de usuário."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_FUNCTION AbrirApp
!define MUI_FINISHPAGE_RUN_TEXT "Abrir o CortesPro agora"
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "PortugueseBR"

Function AbrirApp
  Exec '"${PYW}" ${APPARGS}'
FunctionEnd

; Fecha o CortesPro se estiver aberto (senão os arquivos ficam travados)
!macro FecharApp
  ClearErrors
  FileOpen $0 "$APPDATA\CortesPro\app.pid" r
  ${IfNot} ${Errors}
    FileRead $0 $1
    FileClose $0
    ${If} $1 != ""
      DetailPrint "Fechando o CortesPro aberto..."
      nsExec::Exec 'taskkill /PID $1 /T /F'
      Sleep 1500
    ${EndIf}
    Delete "$APPDATA\CortesPro\app.pid"
  ${EndIf}
!macroend

Section "CortesPro (obrigatório)" SecApp
  SectionIn RO
  !insertmacro FecharApp
  SetOutPath "$INSTDIR"
  ; atualização: troca o código e o runtime inteiros, preserva os dados do usuário (que ficam fora daqui)
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\runtime"
  File /r "..\CortesPro\*.*"

  CreateDirectory "$SMPROGRAMS\CortesPro"
  CreateShortcut "$SMPROGRAMS\CortesPro\CortesPro.lnk" "${PYW}" `${APPARGS}` "${ICON}" 0 SW_SHOWNORMAL "" "Cortes automáticos das suas lives"
  CreateShortcut "$SMPROGRAMS\CortesPro\Desinstalar CortesPro.lnk" "$INSTDIR\Desinstalar.exe"

  WriteUninstaller "$INSTDIR\Desinstalar.exe"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayName" "CortesPro"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTKEY}" "Publisher" "${PUBLISHER}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayIcon" "${ICON}"
  WriteRegStr HKCU "${UNINSTKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTKEY}" "UninstallString" '"$INSTDIR\Desinstalar.exe"'
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  WriteRegDWORD HKCU "${UNINSTKEY}" "EstimatedSize" $0
SectionEnd

Section "Atalho na área de trabalho" SecDesk
  CreateShortcut "$DESKTOP\CortesPro.lnk" "${PYW}" `${APPARGS}` "${ICON}" 0 SW_SHOWNORMAL "" "Cortes automáticos das suas lives"
SectionEnd

Section /o "Abrir junto com o Windows (recomendado para o Monitor 24/7)" SecStartup
  WriteRegStr HKCU "${RUNKEY}" "CortesPro" '"${PYW}" ${APPARGS} --segundo-plano'
SectionEnd

Section "Uninstall"
  !insertmacro FecharApp
  Delete "$DESKTOP\CortesPro.lnk"
  RMDir /r "$SMPROGRAMS\CortesPro"
  DeleteRegValue HKCU "${RUNKEY}" "CortesPro"
  DeleteRegKey HKCU "${UNINSTKEY}"
  RMDir /r "$INSTDIR"
  ; Os cortes, downloads e configurações do usuário NÃO são apagados.
SectionEnd
