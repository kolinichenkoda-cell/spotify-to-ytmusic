import os, sys, json, secrets, threading, time, webbrowser, re, shutil
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent
if sys.platform == 'win32':
    import truststore
    truststore.inject_into_ssl()
import transfer, spotify_link
from writer import Writer, WriteError

state = dict(stage='start', ticket='', hits=0, total=0, missing=0, repeats=0, sample=[], busy=False, message='Вставьте ссылку на плейлист Spotify', wait='', ready=False,
             report=False, links=[], percent=0, error=False, google='')
quitting = threading.Event()
gate = threading.Event()
stop = threading.Event()
lock = threading.Lock()
key = '/' + secrets.token_urlsafe(32) + '/'
groups = []
last_seen = time.monotonic()


class Cancelled(Exception):
    pass


def log(*args, **kwargs):
    if stop.is_set():
        raise Cancelled()
    text = ' '.join(map(str,args))
    if re.fullmatch(r'https://music[.]youtube[.]com/playlist[?]list=[a-zA-Z0-9_-]+',text):
        state['links'] = state['links'] + [text]
    match = re.search(r'(\d+)\s*/\s*(\d+)$', text)
    if match:
        state['percent'] = int(100*int(match[1])/max(1,int(match[2])))
    state['message'] = text if not text.startswith('https://') else 'Проверяю содержимое плейлиста…'


def pause(message):
    gate.clear()
    state.update(wait=message,ticket=secrets.token_hex(12))
    while not gate.wait(.25):
        if stop.is_set():
            raise Cancelled()
    state.update(wait='',google='',ticket='')
    log('Продолжаю…')


def youtube(client):
    from ytmusicapi import OAuthCredentials, YTMusic
    cfg = client.get('installed', client)
    if not cfg.get('client_id') or not cfg.get('client_secret'):
        raise ValueError('Выберите JSON клиента Google для телевизоров и устройств с ограниченным вводом.')
    import requests
    from functools import partial
    session=requests.Session()
    session.request=partial(session.request,timeout=30)
    credentials = OAuthCredentials(cfg['client_id'],cfg['client_secret'],session=session)
    code = credentials.get_code()
    url = 'https://www.google.com/device?user_code=' + quote(code['user_code'])
    state['google'] = url
    webbrowser.open(url)
    pause('Войдите в нужный аккаунт Google. Код ' + code['user_code'] + '. После подтверждения нажмите «Продолжить».')
    while True:
        token = credentials.token_from_code(code['device_code'])
        if token.get('error') not in ('authorization_pending','slow_down'):
            break
        state['google'] = url
        pause('Google ещё не подтвердил вход. Завершите вход и вернитесь сюда.')
    if not token.get('access_token'):
        raise ValueError('Google не подтвердил доступ. Повторите вход и дождитесь подтверждения на странице Google.')
    token['expires_at'] = int(time.time()) + token['expires_in']
    api = YTMusic(auth=token,oauth_credentials=credentials)
    return api, token['access_token']


class ChannelError(Exception):
    pass


def channel_info(api, access_token):
    """Use the token from this sign-in, without loading the Music account menu first."""
    import requests
    try:
        r = requests.get('https://www.googleapis.com/youtube/v3/channels',
                         params={'part':'snippet','mine':'true','maxResults':2},
                         headers={'Authorization':'Bearer '+access_token},
                         allow_redirects=False,timeout=20)
        if r.status_code == 401:
            raise ChannelError('Google отклонил авторизацию (401). Войдите ещё раз и подтвердите доступ к YouTube.')
        if r.status_code == 200:
            items = r.json().get('items')
            if items == []:
                raise ChannelError('YouTube не вернул канал для этого входа. При повторном входе выберите профиль с нужным каналом, включая аккаунт бренда, если он есть.')
            if isinstance(items,list) and len(items)>1:
                raise ChannelError('Для этого входа найдено несколько каналов. Войдите заново и выберите один канал YouTube.')
            item=items[0]
            snippet=item['snippet']
            name=snippet['title'].strip()
            handle=snippet.get('customUrl') or ''
            if name and item['id']:
                return {'accountName':name, 'channelHandle':handle, 'channelId':item['id']}
            raise ValueError()
        if r.status_code==403:
            error=r.json().get('error',{})
            reasons={x.get('reason') for x in error.get('errors',[])+error.get('details',[])}
            if reasons & {'accessNotConfigured','SERVICE_DISABLED'}:
                message='Включите YouTube Data API v3 в проекте Google Cloud, из которого скачан JSON. Подождите несколько минут и повторите вход.'
            elif reasons & {'quotaExceeded','dailyLimitExceeded','rateLimitExceeded','RATE_LIMIT_EXCEEDED'}:
                message='Достигнут лимит YouTube Data API. Повторите после обновления квоты. Повторный поиск песен не требуется.'
            else:
                message='YouTube запретил чтение канала (403). Проверьте разрешение YouTube и тестового пользователя в Google Cloud.'
        elif r.status_code==429:
            message='Слишком много запросов к YouTube (429). Повторите вход позже.'
        else:
            message=f'YouTube не ответил на запрос канала (HTTP {r.status_code}). Повторите вход позже.'
    except ChannelError:
        raise
    except requests.RequestException:
        message='Не удалось подключиться к YouTube Data API. Проверьте сеть и повторите вход.'
    except (KeyError,TypeError,ValueError,IndexError,AttributeError):
        message='YouTube вернул неожиданный ответ при проверке канала. Повторите вход позже.'
    try:
        info=api.get_account_info()
        if info.get('accountName') or info.get('channelHandle'):
            return info
    except Exception:
        pass
    raise ChannelError(message)


def csv_rows():
    import csv
    with open('report.csv',encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f,delimiter=';'))


def work(action, data):
    global groups
    try:
        if action == 'scan':
            state.update(ready=False,report=False,links=[])
            url = data.get('url','').strip()
            if data.get('archive'):
                import base64
                path = Path('import.zip')
                import zipfile
                path.write_bytes(base64.b64decode(data['archive'],validate=True))
                if not zipfile.is_zipfile(path):
                    raise ValueError('Не удалось открыть ZIP. Выберите исходный архив Spotify.')
                with zipfile.ZipFile(path) as z:
                    if sum(i.file_size for i in z.infolist()) > 400_000_000:
                        raise ValueError('Слишком большой архив. Выберите данные аккаунта без истории прослушиваний.')
            else:
                path = spotify_link.import_link(url,log,lambda _: pause(
                    'В Edge откройте начало плейлиста. Если нужно, войдите в Spotify. Закройте баннеры и нажмите «Продолжить» здесь.'),True)
            groups = list(transfer.playlists(path))
            if not any(tracks for _,tracks in groups):
                raise ValueError('Нет треков. Выберите архив данных аккаунта Spotify или другую ссылку.')
            shutil.copyfile(path,'last'+path.suffix)
            Path('last.type').write_text(path.suffix)
        if action in ('scan','resume','retry','videos'):
            if action in ('resume','retry'):
                state.update(ready=False,report=False,links=[])
                suffix = Path('last.type').read_text()
                if suffix not in ('.zip','.json'):
                    raise ValueError('Не удалось прочитать сохранённый список.')
                groups = list(transfer.playlists(Path('last'+suffix)))
            api = youtube(data['client'])[0] if action=='videos' else transfer.connect(False)
            state.update(percent=0,stage='search',total=sum(len(t) for _,t in groups),
                         title=groups[0][0] if len(groups)==1 else f'Плейлистов: {len(groups)}')
            log('Ищу музыкальные видео на YouTube…' if action=='videos' else 'Ищу песни в YouTube Music…')
            limited = transfer.run(api,groups,False,log,retry=action=='retry',videos=action=='videos')
            rows=csv_rows()
            clips=[row for row in rows if row['Поиск']=='Видео YouTube']
            hits=sum(row['Поиск']=='Найдено' for row in rows)+len(clips)
            repeats=sum(row['Поиск']=='Повтор' for row in rows)
            state.update(ready=hits>0,report=True,percent=100,stage='review',hits=hits,repeats=repeats,
                         videos=[[r['Исполнитель'],r['Трек'],r['YouTube Music']] for r in clips],
                         limited=limited,
                         missing=len(rows)-hits-repeats,sample=[list(row.values())[1:4] for row in rows[:8]],
                         message='Поиск завершён.' if hits else 'Совпадений нет. Проверьте отчёт и выберите другой список.')
        elif action=='apply':
            api, access_token = youtube(data['client'])
            state.update(stage='confirm',message='Проверяю канал YouTube Music…')
            info=channel_info(api,access_token)
            identity=' '.join(filter(None,[info.get('accountName'),info.get('channelHandle')]))
            account=info.get('channelHandle') or identity
            if info.get('channelId'):
                identity += ' (' + info['channelId'] + ')'
            pause(f'Канал YouTube Music — {identity}. Перенести треки в приватные плейлисты? Всего позиций: {state["hits"]}.')
            state.update(links=[],absent=[],percent=0,stage='write')
            writer=Writer(api,access_token,log,info.get('channelId'))
            transfer.run(writer,groups,True,log,account=account,
                         preserve_report=True)
            if writer.verified+len(writer.absent)!=state['hits']:
                raise WriteError('Количество треков изменилось. Повторно откройте сохранённый список для сверки.')
            if writer.absent:
                lookup={r['YouTube Music'].split('=')[-1]:r['Исполнитель']+' — '+r['Трек']
                        for r in csv_rows() if r.get('YouTube Music')}
                state['absent']=[[lookup.get(v,v),v] for _,v in writer.absent]
                raise WriteError(f'По данным YouTube подтверждено {writer.verified} из {state["hits"]}. Не подтверждено: {len(writer.absent)}. Проверьте список ниже. При повторном переносе уже добавленные позиции будут пропущены.')
            state.update(stage='done',ready=False,percent=100,message=f'YouTube подтвердил наличие всех треков: {writer.verified} из {state["hits"]}.')
    except Cancelled:
        state.update(stage='review' if state['ready'] else 'start',message='Остановлено. Уже добавленные песни сохранены.')
    except Exception as exc:
        text=str(exc)
        if isinstance(exc,(ChannelError,WriteError)):
            text=str(exc)
        elif 'CERTIFICATE' in text or 'SSL' in text:
            text='Не удалось проверить сертификат. Проверьте дату и обновления Windows или попробуйте другую сеть.'
        elif isinstance(exc,PermissionError):
            text='Закройте report.csv и повторите попытку.'
        elif isinstance(exc, json.JSONDecodeError):
            text='Не удалось прочитать данные. Проверьте архив Spotify и подключение.'
        elif state['stage']=='write' and isinstance(exc, RuntimeError) and str(exc).startswith('Не удалось подтвердить владельца'):
            text='Плейлист из прошлой версии принадлежит другому каналу или недоступен. Войдите в первоначальный канал.'
        elif state['stage']=='write':
            reason=next((str(code) for code in (401,403,429,500,503) if str(code) in text),type(exc).__name__)
            text=f'Запись прервалась ({reason}). Проверьте подключение к YouTube Music. Повторите вход в тот же канал. Уже добавленные песни будут сверены.'
        elif state['stage']=='confirm':
            text='Не удалось прочитать ответ YouTube. Повторите вход. Код ошибки: '+type(exc).__name__
        elif action in ('videos','apply') and not isinstance(exc,ValueError):
            text='Ошибка Google или YouTube Music. Проверьте тип клиента, тестового пользователя и подтверждение входа. Повторите позже. ('+type(exc).__name__+')'
        elif not isinstance(exc, ValueError):
            text='Проверьте подключение, наличие Microsoft Edge и доступ к плейлисту. Можно выбрать ZIP Spotify. ('+type(exc).__name__+')'
        state.update(stage='review' if state['ready'] else 'start',message=text[:400],error=True)
    finally:
        state.update(wait='',google='',busy=False,ticket='')


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def send(self,body,kind):
        self.send_response(200)
        self.send_header('Content-Type',kind)
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        global last_seen
        if self.headers.get('Host') != host:
            return self.send_error(403)
        if self.path == key:
            self.send((ROOT/'window.html').read_bytes(),'text/html; charset=utf-8')
        elif self.path == key+'circus.ogg':
            self.send((ROOT/'circus.ogg').read_bytes(),'audio/ogg')
        elif self.path == key+'effect.wav':
            self.send((ROOT/'effect.wav').read_bytes(),'audio/wav')
        elif self.path == key+'dj.png':
            self.send((ROOT/'dj.png').read_bytes(),'image/png')
        elif self.path == key+'state':
            last_seen=time.monotonic()
            self.send(json.dumps(dict(state,musicMuted=Path('music-muted').exists(),muted=Path('mute').exists(),saved=Path('last.type').exists())).encode(),'application/json')
        elif self.path == key+'remaining.html' and state['report'] and not state['busy']:
            from remaining import checklist
            self.send(checklist('report.csv'),'application/octet-stream')
        elif self.path == key+'report.csv' and state['report'] and not state['busy']:
            self.send(Path('report.csv').read_bytes(),'text/csv; charset=utf-8')
        else:
            self.send_error(404)

    def do_POST(self):
        if self.headers.get('Origin')!='http://'+host or self.headers.get('Host')!=host or self.path!=key:
            return self.send_error(403)
        size=int(self.headers.get('Content-Length',0))
        if not 0<size<100_000_000:
            return self.send_error(413)
        try:
            data=json.loads(self.rfile.read(size))
            action=data['action']
        except (ValueError, TypeError, KeyError):
            return self.send_error(400)
        with lock:
            if quitting.is_set():
                return self.send_error(409)
            if action=='quit' and not state['busy']:
                self.send(b'{}','application/json')
                quitting.set()
                return
            if action in ('sound','music'):
                pref=Path('mute' if action=='sound' else 'music-muted')
                pref.touch() if data.get('mute') else pref.unlink(missing_ok=True)
            elif action=='continue' and state['wait'] and state['ticket'] and data.get('ticket')==state['ticket']:
                state['ticket']=''
                gate.set()
            elif action=='stop':
                stop.set()
                state['message']='Завершаю текущий запрос…'
            elif not state['busy'] and (action in ('scan','resume') or action in ('retry','videos') and state['report'] and state['missing'] or action=='apply' and state['ready']):
                if action in ('videos','apply'):
                    cfg=data.get('client',{}).get('installed',{})
                    if not cfg.get('client_id') or not cfg.get('client_secret'):
                        return self.send_error(400)
                if action!='apply':
                    state.update(ready=False,report=False,links=[],absent=[],hits=0)
                state['stage']='auth' if action in ('apply','videos') else 'source'
                stop.clear()
                state.update(busy=True,error=False,percent=0,message='Подключаюсь…')
                threading.Thread(target=work,args=(action,data),daemon=True).start()
            else:
                return self.send_error(409)
        self.send(b'{}','application/json')


def launch(url):
    import subprocess
    for var in ('ProgramFiles(x86)','ProgramFiles','LOCALAPPDATA'):
        if os.environ.get(var):
            edge=Path(os.environ[var])/'Microsoft/Edge/Application/msedge.exe'
            if edge.is_file():
                try:
                    subprocess.Popen([str(edge),'--app='+url,'--window-size=1060,810'])
                    return
                except OSError:
                    pass
    webbrowser.open(url)


if __name__=='__main__':
    folder=Path(os.environ.get('LOCALAPPDATA',Path.home()))/'PlaylistMoveData'
    folder.mkdir(exist_ok=True)
    os.chdir(folder)
    if sys.platform=='win32':
        import msvcrt
        mutex=open('active.lock','a+b')
        import ctypes
        marker=Path('runtime.version')
        while True:
            try:
                mutex.seek(0)
                msvcrt.locking(mutex.fileno(),msvcrt.LK_NBLCK,1)
                break
            except OSError:
                if marker.exists() and marker.read_text()=='2.7':
                    Path('reopen').touch()
                    sys.exit()
                result=ctypes.windll.user32.MessageBoxW(0,
                    'Предыдущая версия ещё работает. Закройте её окна и подождите три минуты либо перезагрузите ПК. Затем нажмите «Повторить». Перенос и кэш не удаляются.',
                    'Playlist Move 2.7', 5 | 48)
                if result!=4:
                    sys.exit()
        marker.write_text('2.7')
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        host='127.0.0.1:'+str(server.server_port)
        server.timeout=1
        launch('http://'+host+key)
        while not quitting.is_set() and (time.monotonic()-last_seen<180 or (state['busy'] and not state['wait'])):
            server.handle_request()
            if Path('reopen').exists():
                Path('reopen').unlink(missing_ok=True)
                last_seen=time.monotonic()
                launch('http://'+host+key)

    if sys.platform=='win32':
        marker.unlink(missing_ok=True)
        mutex.close()
