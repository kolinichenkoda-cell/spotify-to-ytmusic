#!/bin/sh
set -eu
folder=$(mktemp -d)
cp desktop.py writer.py remaining.py window.html dj.png effect.wav circus.ogg spotify_link.py transfer.py setup.nsi portable.nsi pack.py "$folder/"
(
cd "$folder"
curl -fsSL https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip -o python.zip
unzip -q python.zip -d dist
python3 -m pip install --no-compile --target dist --platform win_amd64 --python-version 3.12 --only-binary=:all: ytmusicapi==1.12.5 playwright==1.55.0 truststore
cp desktop.py writer.py remaining.py spotify_link.py transfer.py window.html dj.png effect.wav circus.ogg dist/
makensis setup.nsi
makensis portable.nsi
python3 pack.py
)
cp "$folder/PlaylistMove-Setup.exe" .
cp "$folder/PlaylistMove-Portable.zip" .
