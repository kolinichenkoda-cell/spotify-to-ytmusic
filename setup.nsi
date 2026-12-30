Unicode true
Name "Playlist Move 2.7"
OutFile "PlaylistMove-Setup.exe"
RequestExecutionLevel user
InstallDir "$LOCALAPPDATA\PlaylistMoveApp"
SetCompressor zlib
!include "MUI2.nsh"
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Russian"
AutoCloseWindow true
Section
 ; Never overwrite the previous runtime, even during a same-version reinstall.
 StrCpy $0 0
 selectdir:
 IntOp $0 $0 + 1
 IfFileExists "$INSTDIR\2.7-$0\*.*" selectdir
 StrCpy $INSTDIR "$INSTDIR\2.7-$0"
 ClearErrors
 SetOutPath "$INSTDIR"
 IfErrors failed
 File /r "dist\*"
 IfErrors failed
 IfFileExists "$INSTDIR\_bz2.pyd" +2
 Goto failed
 IfFileExists "$INSTDIR\pythonw.exe" +2
 Goto failed
 CreateShortCut "$DESKTOP\Playlist Move.lnk" "$INSTDIR\pythonw.exe" '"$INSTDIR\desktop.py"'
 CreateShortCut "$SMPROGRAMS\Playlist Move.lnk" "$INSTDIR\pythonw.exe" '"$INSTDIR\desktop.py"'
 ClearErrors
 Exec '"$INSTDIR\pythonw.exe" "$INSTDIR\desktop.py"'
 IfErrors failed
 Goto done
 failed:
 MessageBox MB_ICONSTOP "Установку не удалось завершить. Распакуйте PlaylistMove-Portable.zip в новую папку и запустите PlaylistMove.exe."
 SetErrorLevel 1
 done:
SectionEnd
