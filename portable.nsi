Unicode true
Name "Playlist Move 2.7"
OutFile "PlaylistMove.exe"
RequestExecutionLevel user
SilentInstall silent
Section
 IfFileExists "$EXEDIR\app\desktop.py" +2
 Goto failed
 SetOutPath "$EXEDIR\app"
 Exec '"$EXEDIR\app\pythonw.exe" "$EXEDIR\app\desktop.py"'
 IfErrors failed
 Goto done
 failed:
 MessageBox MB_ICONSTOP "Сначала полностью распакуйте ZIP. Рядом с PlaylistMove.exe должна быть папка app."
 SetErrorLevel 1
 done:
SectionEnd
