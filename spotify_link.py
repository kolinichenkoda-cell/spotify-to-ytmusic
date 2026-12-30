"""Read only playlist metadata. Never request playback."""
import json
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen


class Metadata(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = {}

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == 'meta':
            self.tags[values.get('property')] = values.get('content', '')


def read_page(url):
    req = Request(url, headers={'Accept-Language': 'en-US'})
    with urlopen(req, timeout=30) as response:
        return response.read().decode()


def summary(html):
    meta = Metadata()
    meta.feed(html)
    count = re.search(r'([\d,]+) (?:songs?|items?|tracks?)\b', meta.tags.get('og:description', ''))
    if not count or not meta.tags.get('og:title'):
        raise ValueError('Spotify не показал размер плейлиста. Проверьте доступ или используйте архив.')
    return meta.tags['og:title'], int(count[1].replace(',', ''))


def preview(html):
    data = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not data:
        return []
    entity = json.loads(data[1])['props']['pageProps']['state']['data']['entity']
    return [(t['title'], t['subtitle']) for t in entity['trackList'] if t.get('entityType') == 'track']


ROWS = """() => {
 const rows = [...document.querySelectorAll('[data-testid="tracklist-row"]')];
 return rows.map(r => {
   const index = Number(r.closest('[aria-rowindex]')?.getAttribute('aria-rowindex')) - 1;
   const name = r.querySelector('a[href*="/track/"]')?.innerText.trim();
   const artist = r.querySelector('a[href*="/artist/"]')?.innerText.trim();
   return [index, name, artist];
 });
}"""
SCROLL = """() => {
 let el = document.querySelector('[data-testid="tracklist-row"]');
 while (el && !(el.scrollHeight > el.clientHeight && /auto|scroll/.test(getComputedStyle(el).overflowY)))
    el = el.parentElement;
 if (el) el.scrollBy(0, Math.max(100, el.clientHeight * 0.55));
}"""


def collect(page, total, log=print):
    found = {}
    stalled = 0
    while len(found) < total:
        before = len(found)
        for index, title, artist in page.evaluate(ROWS):
            if index and 1 <= index <= total and title and artist:
                if index in found and found[index] != (title, artist):
                    raise ValueError('Порядок изменился. Перезапустите без сортировки.')
                found[index] = (title, artist)
        if len(found) > before:
            log(f'Spotify: {len(found)}/{total}', flush=True)
            stalled = 0
        else:
            stalled += 1
            if stalled >= 25:
                missing = [i for i in range(1, total+1) if i not in found]
                raise ValueError(f'Получено {len(found)} из {total}. Первые пропуски: {missing[:10]}. Запись отменена. Попробуйте вход или архив.')
        if len(found) < total:
            page.evaluate(SCROLL)
            time.sleep(0.65)
    return [found[i] for i in range(1, total+1)]


def import_link(url, log=print, prompt=input, edge=False):
    match = re.fullmatch(r'https://open\.spotify\.com/(?:intl-[\w-]+/)?playlist/([A-Za-z0-9]{22})/?(?:[?#].*)?', url)
    if not match:
        raise ValueError('Нужна ссылка https://open.spotify.com/playlist/…')
    url = 'https://open.spotify.com/playlist/' + match[1]
    name, total = summary(read_page(url))
    log(name, total)
    try:
        tracks = preview(read_page(url.replace('/playlist/', '/embed/playlist/')))
    except (OSError, KeyError, TypeError, ValueError):
        tracks = []
    if len(tracks) != total or not all(t and a for t,a in tracks):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as driver:
            browser = driver.chromium.launch(headless=False, channel="msedge" if edge else None)
            page = browser.new_page(locale='en-US', viewport={'width':1440,'height':960})
            page.goto(url, wait_until='domcontentloaded', timeout=90000)
            prompt('Откройте начало списка в исходном порядке. Если нужно, войдите в Spotify. Закройте баннеры. В терминале нажмите Enter. ')
            if '/playlist/' + match[1] not in page.url:
                raise ValueError('Открыт другой плейлист')
            tracks = collect(page, total, log)
            browser.close()
    data = {'playlists':[{'name':name, 'items':[
        {'track':{'trackName':t, 'artistName':a}} for t,a in tracks]}]}
    target = Path('playlist-' + match[1] + '.json')
    tmp = target.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    tmp.replace(target)
    log('Сохранено:', target)
    return target
