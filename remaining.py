"""Generate a local checklist. No requests until a user opens a search link."""
import csv
import html
from pathlib import Path
from urllib.parse import quote_plus


def missing(path):
    pairs = {}
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        for position, (_, title, artist, status, _) in enumerate(list(csv.reader(f, delimiter=';'))[1:], 1):
            if status in ('Проверить вручную', 'Нет данных или не песня'):
                pairs.setdefault((artist, title), []).append(position)
    return pairs


def checklist(path):
    pairs = missing(path)
    parts = ['''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Осталось проверить · Playlist Move</title>
<style>
body{max-width:850px;margin:auto;padding:18px;color:#f5f5fb;background:#161619;font:16px/1.5 system-ui}
header{position:sticky;top:0;background:#161619;padding:12px 0}h1{font-size:22px;margin:0}small{color:#babac5}
input[type=search]{border:1px solid #55555e;background:#25252b;color:white;border-radius:10px;width:100%;padding:12px;font:inherit;margin:8px 0}
section{display:flex;align-items:center;gap:12px;border-top:1px solid #38383e;padding:14px 0}section[hidden]{display:none}
label{cursor:pointer}section label{flex:1;overflow-wrap:anywhere}input[type=checkbox]{width:20px;height:20px;accent-color:#bff354}
section:has(input:checked) label{opacity:.45;text-decoration:line-through}
a{color:#bff354;font-weight:bold}output{float:right;color:#bff354}
</style><h1>Осталось проверить</h1>''',
             f'<p>{sum(map(len,pairs.values()))} позиций · {len(pairs)} разных пар «исполнитель — название». Номера соответствуют исходному порядку в отчёте. Ссылка открывает поиск в YouTube Music.</p>',
             '''<header><input type="search" id="q" placeholder="Найти трек или исполнителя"><label><input type="checkbox" id="hide"> Скрыть готовые</label><output></output><br><small id="note">Отметки хранятся в этом браузере, если он поддерживает локальное сохранение.</small></header>''']
    for n, ((artist, title), indices) in enumerate(pairs.items()):
        query = quote_plus(artist+' '+title)
        parts.append(f'<section><input id="c{n}" type="checkbox"><label for="c{n}"><b>{html.escape(artist)}</b> — {html.escape(title)}<br><small>№ {", ".join(map(str,indices))}</small></label><a href="https://music.youtube.com/search?q={query}" target="_blank" rel="noreferrer">Поиск ↗</a></section>')
    parts.append('''<script>
const all=[...document.querySelectorAll('section')],q=document.querySelector('#q'),hide=document.querySelector('#hide')
function update(){
 let done=0
 for(const el of all){
 const checked=el.firstChild.checked
 if(checked)done++
 el.hidden=hide.checked&&checked||!el.textContent.toLowerCase().includes(q.value.toLowerCase())
 }
 document.querySelector('output').textContent=done+' из '+all.length
}
function warn(){document.querySelector('#note').textContent='Отметки действуют только до закрытия страницы.'}
for(const el of all){
 const key='pm:'+el.querySelector('a').href
 try{el.firstChild.checked=localStorage.getItem(key)==='1'}catch{warn()}
 el.firstChild.onchange=()=>{try{localStorage.setItem(key,el.firstChild.checked?'1':'0')}catch{warn()}update()}
}
q.oninput=hide.onchange=update;update()
</script></html>''')
    return '\n'.join(parts).encode()
