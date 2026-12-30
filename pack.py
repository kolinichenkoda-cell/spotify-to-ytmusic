from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

with ZipFile('PlaylistMove-Portable.zip','w',compression=ZIP_DEFLATED) as archive:
    archive.write('PlaylistMove.exe')
    for f in sorted(Path('dist').rglob('*')):
        if f.is_file():
            archive.write(f,Path('app')/f.relative_to('dist'))
