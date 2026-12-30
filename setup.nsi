Unicode true
Name "Playlist Move"
OutFile "PlaylistMove-Setup.exe"
RequestExecutionLevel user
InstallDir "$LOCALAPPDATA\Programs\PlaylistMove"
SetCompressor zlib
!include "MUI2.nsh"
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Russian"
AutoCloseWindow true
Section
 SetOutPath "$INSTDIR"
 File /r "dist\*"
 CreateShortCut "$DESKTOP\Playlist Move.lnk" "$INSTDIR\pythonw.exe" '"$INSTDIR\desktop.py"'
 CreateShortCut "$SMPROGRAMS\Playlist Move.lnk" "$INSTDIR\pythonw.exe" '"$INSTDIR\desktop.py"'
 Exec '"$INSTDIR\pythonw.exe" "$INSTDIR\desktop.py"'
SectionEnd
