import argparse
import csv
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import time
import unicodedata
import zipfile

def documents(path):
    pattern = r'(yourlibrary|collection|playlist[s]?\d*)\.json'
    def valid(name):
        return re.fullmatch(pattern, Path(name).name.replace(' ', ''), re.I)
    if path.is_dir():
        for f in sorted(path.rglob('*')):
            if f.is_file() and valid(f.name):
                yield json.loads(f.read_bytes())
    elif zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            for name in sorted(z.namelist()):
                if valid(name):
                    yield json.loads(z.read(name))
    else:
        yield json.loads(path.read_bytes())

def playlists(path):
    for data in documents(path):
        if 'tracks' in data:
            yield 'Любимые треки', [(t.get('track'), t.get('artist')) for t in data['tracks']]
        for p in data.get('playlists', []):
            tracks = [item.get('track') or {} for item in p['items']]
            yield p['name'], [(t.get('trackName'), t.get('artistName')) for t in tracks]

def norm(s):
    clean = unicodedata.normalize('NFKC', s or '').casefold().strip()
    return ' '.join(re.findall(r'\w+', clean)) or clean


def artist_keys(s):
    clean = norm(s).replace('ё','е')
    table = str.maketrans(dict(zip('абвгдежзийклмнопрстуфхцчшщъыьэюя',
        'a b v g d e zh z i y k l m n o p r s t u f kh ts ch sh shch _ y _ e yu ya'.split())))
    latin = clean.translate(table).replace('_','')
    return {clean, latin} - {''}


def base_title(s):
    clean = re.sub(r'(?i)\s*(?:[-–—]|[(\[])\s*(?:(?:19|20)\d\d\s+)?remaster(?:ed)?(?:\s+(?:19|20)\d\d)?[)\]]?\s*$', '', s or '')
    clean = re.sub(r'(?i)\s*[(\[]\s*(?:feat\.?|ft\.?|featuring)\s+[^)\]]+[)\]]\s*$', '', clean)
    return clean.strip() or s or ''


def choose(songs, title, artist, expanded=False):
    fallback = ''
    for song in songs:
        vid = song.get('videoId')
        other = song.get('title')
        names = [a.get('name') for a in (song.get('artists') or [])]
        if not vid or not other:
            continue
        if norm(title) == norm(other) and any(norm(artist)==norm(a) for a in names):
            return vid
        if expanded and not fallback:
            same_title = norm(base_title(title)).replace('ё','е') == norm(base_title(other)).replace('ё','е')
            if same_title and any(artist_keys(artist) & artist_keys(a) for a in names):
                fallback = vid
    return fallback


def match(api, title, artist, expanded=False):
    query = f'{base_title(title)} {artist}' if expanded else f'{artist} {title}'
    results = api.search(query, filter='songs', limit=30 if expanded else 10)
    return choose(results, title, artist, expanded)


def video_match(items, title, artist):
    import html
    target = norm(base_title(title))
    for item in items:
        ident = item.get('id', {}).get('videoId', '')
        meta = item.get('snippet', {})
        if not re.fullmatch(r'[\w-]{11}', ident, re.ASCII) or meta.get('liveBroadcastContent','none') != 'none':
            continue
        channel = html.unescape(meta.get('channelTitle', ''))
        channel = re.sub(r'(?i)(?:\s*-\s*topic|vevo)$', '', channel)
        if not (artist_keys(channel) & artist_keys(artist)):
            continue
        name = html.unescape(meta.get('title', ''))
        name = re.sub(r'(?i)\s*[\[(](?:official\s+)?(?:music video|video|audio|lyric video|visualizer)[\])]\s*$', '', name)
        parts = re.split(r'\s+[-–—]\s+', name, maxsplit=1)
        if len(parts)==2 and artist_keys(parts[0]) & artist_keys(artist):
            name = parts[1]
        if norm(base_title(name)) == target:
            return ident
    return ''


def youtube_search(api, title, artist):
    import requests
    response = requests.get('https://www.googleapis.com/youtube/v3/search',
        headers={'Authorization':api.headers['authorization']},
        params=dict(part='snippet',type='video',videoCategoryId='10',maxResults=10,
                    q=artist+' '+base_title(title)),timeout=20,allow_redirects=False)
    if response.status_code in (403,429):
        return None
    response.raise_for_status()
    return video_match(response.json()['items'],title,artist)


def connect(write):
    from ytmusicapi import YTMusic, OAuthCredentials, setup_oauth
    if not write:
        return YTMusic()
    client = Path('client.json')
    if not client.exists():
        creds = [input('Google Client ID: ').strip(), getpass.getpass('Client secret: ').strip()]
        client.write_text(json.dumps(creds))
    creds = json.loads(client.read_text())
    if not Path('oauth.json').exists():
        setup_oauth(*creds, filepath='oauth.json', open_browser=True)
    return YTMusic('oauth.json', oauth_credentials=OAuthCredentials(*creds))

def upload(api, db, key, name, ids, log=print):
    from writer import Writer
    expected=list(ids)
    row = db.execute('SELECT pid FROM lists WHERE k=?', (key,)).fetchone()
    if row:
        pid = row[0]
    else:
        if isinstance(api, Writer):
            pid = api.recover_or_create(db,key,name[:140])
        else:
            pid = api.create_playlist(name[:140], 'Spotify', privacy_status='PRIVATE')
        if not isinstance(pid, str) or not pid:
            raise RuntimeError('YouTube не создал плейлист')
        db.execute('INSERT INTO lists VALUES (?,?)', (key, pid))
        if isinstance(api,Writer):
            db.execute('DELETE FROM pending WHERE k=?',(key,))
    log('https://music.youtube.com/playlist?list=' + pid, flush=True)
    if row or (isinstance(api,Writer) and pid in api.recovered):
        existing = {x.get('videoId') for x in api.get_playlist(pid, limit=None)['tracks']}
        ids = [v for v in ids if v not in existing]
    for i in range(0, len(ids), 50):
        log('Добавляю', i, '/', len(ids), flush=True)
        batch = ids[i:i+50]
        response = api.add_playlist_items(pid, batch)
        if not isinstance(response, dict) or 'SUCCEEDED' not in response.get('status', ''):
            raise RuntimeError('YouTube не подтвердил добавление. Повторите позже.')
        log('Обработано', i + len(batch), '/', len(ids), flush=True)
        time.sleep(1)
    if isinstance(api,Writer):
        api.verify(pid,expected,name)

def safe(value):
    return "'" + value if value and value.lstrip().startswith(('=', '+', '-', '@')) else value

def run(api, groups, write, log=print, account=None, preserve_report=False, retry=False, videos=False):
    limited=False
    searched = set()
    db = sqlite3.connect('progress.db', isolation_level=None)
    try:
        db.executescript('CREATE TABLE IF NOT EXISTS videos(k TEXT PRIMARY KEY,v TEXT);'
                         'CREATE TABLE IF NOT EXISTS songs(k TEXT PRIMARY KEY,v TEXT);'
                     'CREATE TABLE IF NOT EXISTS lists(k TEXT PRIMARY KEY,pid TEXT);')
        with open(os.devnull if preserve_report else 'report.csv', 'w', encoding='utf-8-sig', newline='') as out:
            report = csv.writer(out, delimiter=';')
            report.writerow(['Плейлист','Трек','Исполнитель','Поиск','YouTube Music'])
            for index, (name, tracks) in enumerate(groups):
                log(name, len(tracks), flush=True)
                ids = {}
                for n, (title, artist) in enumerate(tracks, 1):
                    vid = ''
                    status = 'Нет данных или не песня'
                    if norm(title) and norm(artist):
                        k = json.dumps([title, artist])
                        row = db.execute('SELECT v FROM songs WHERE k=?', (k,)).fetchone()
                        if row and (row[0] or not retry or k in searched):
                            vid = row[0]
                        else:
                            if preserve_report:
                                raise RuntimeError('Список изменился. Выполните поиск заново.')
                            vid = match(api, title, artist, expanded=retry)
                            searched.add(k)
                            db.execute('INSERT OR REPLACE INTO songs VALUES (?,?)', (k, vid))
                            time.sleep(0.6)
                        source = 'Найдено'
                        if not vid:
                            cached = db.execute('SELECT v FROM videos WHERE k=?',(k,)).fetchone()
                            if cached:
                                vid = cached[0]
                            elif videos and not limited:
                                log('YouTube', n, '/', len(tracks))
                                video = youtube_search(api,title,artist)
                                if video is None:
                                    limited=True
                                else:
                                    vid=video
                                    db.execute('INSERT OR REPLACE INTO videos VALUES (?,?)',(k,vid))
                                    time.sleep(0.4)
                            source = 'Видео YouTube'
                        status = 'Проверить вручную'
                        if vid:
                            status = 'Повтор' if vid in ids else source
                            ids[vid] = None
                    report.writerow([safe(name), safe(title), safe(artist), status,
                                     'https://music.youtube.com/watch?v='+vid if vid else ''])
                    if n % 5 == 0:
                        out.flush()
                        log(n, '/', len(tracks), flush=True)
                log('Уникальных совпадений', len(ids))
                out.flush()
                if write:
                    values = list(ids)
                    for start in range(0, len(values), 4000):
                        suffix = f' ({start//4000+1})' if len(values)>4000 else ''
                        key = hashlib.sha256(json.dumps([index,name,tracks,start]).encode()).hexdigest()
                        if account:
                            scoped = hashlib.sha256((account + '/' + key).encode()).hexdigest()
                            # Old desktop releases did not include the channel in the key.
                            # Adopt a previous private playlist only after checking access.
                            old = db.execute('SELECT pid FROM lists WHERE k=?', (key,)).fetchone()
                            if old and not db.execute('SELECT 1 FROM lists WHERE k=?',(scoped,)).fetchone():
                                previous = api.get_playlist(old[0], limit=1)
                                if previous.get('owned') is not True:
                                    raise RuntimeError('Не удалось подтвердить владельца старого плейлиста.')
                                db.execute('UPDATE lists SET k=? WHERE k=?', (scoped,key))
                            key = scoped
                        upload(api, db, key, name[:125]+suffix, values[start:start+4000], log)
        return limited
    finally:
        db.close()

def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description='Spotify → YouTube Music')
    parser.add_argument('archive')
    parser.add_argument('--export-only', action='store_true', help='только сохранить список Spotify')
    parser.add_argument('--apply', action='store_true', help='создать приватные плейлисты')
    args = parser.parse_args()
    source = Path(args.archive)
    if args.archive.startswith('https://'):
        from spotify_link import import_link
        try:
            source = import_link(args.archive)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
    if args.export_only:
        return
    groups = list(playlists(source))
    if not any(t for _, t in groups):
        parser.error('Нужны YourLibrary.json или Playlist1.json из архива данных аккаунта Spotify')
    print('Списков:', len(groups), 'Позиций:', sum(len(t) for _,t in groups))
    run(connect(args.apply), groups, args.apply)
    print('Готово. Результаты поиска в report.csv')

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('Остановлено. Для продолжения повторите запуск.')
        raise SystemExit(1)
