"""Private playlist writes for the desktop OAuth flow."""
import re
import time
import requests


class WriteError(Exception):
    pass


class Writer:
    def __init__(self, music, token, log, channel=None):
        self.music = music
        self.token = token
        self.log = log
        self.channel = channel
        self.single = False
        self.added = 0

    def request(self, stage, resource, params, body=None):
        try:
            r = requests.request('GET' if body is None else 'POST',
                                 'https://www.googleapis.com/youtube/v3/'+resource,
                                 headers={'Authorization':'Bearer '+self.token},
                                 params=params, json=body, timeout=30, allow_redirects=False)
        except requests.RequestException as exc:
            raise WriteError(f'{stage}. Нет ответа YouTube. Проверьте сеть и содержимое плейлиста перед повтором.') from exc
        try:
            obj = r.json()
        except ValueError:
            obj = {}
        if not 200 <= r.status_code < 300:
            error = obj.get('error', {}) if isinstance(obj,dict) else {}
            reasons = [x.get('reason','') for k in ('errors','details') for x in error.get(k,[]) if isinstance(x,dict)]
            code = next((s for s in reasons if isinstance(s,str) and re.fullmatch('[A-Za-z_]{1,64}',s)), '')
            if code in ('quotaExceeded','dailyLimitExceeded','rateLimitExceeded','RATE_LIMIT_EXCEEDED') or r.status_code==429:
                hint='Исчерпана квота Google. После её обновления продолжите с сохранённым списком в том же канале.'
            elif code in ('accessNotConfigured','SERVICE_DISABLED'):
                hint='Включите YouTube Data API v3 в проекте Google Cloud, из которого скачан JSON.'
            elif r.status_code==401:
                hint='Срок входа истёк. Войдите заново в тот же канал.'
            elif r.status_code==403:
                hint='YouTube запретил запись. Проверьте канал и разрешение на управление YouTube.'
            elif code=='videoNotFound':
                hint='Видео недоступно. Проверьте его в отчёте.'
            else:
                hint='Проверьте плейлист в YouTube и повторите вход в тот же канал.'
            raise WriteError(f'{stage} (HTTP {r.status_code} {code}). {hint} Добавлено по одному за запуск: {self.added}.')
        if not isinstance(obj,dict) or not obj:
            raise WriteError(f'{stage}. Ответ YouTube не удалось проверить. Сверьте плейлист перед повторным запуском.')
        return obj

    def create_playlist(self, title, description, privacy_status='PRIVATE'):
        self.log('Создаю приватный плейлист в YouTube…')
        obj = self.request('Создание плейлиста','playlists',{'part':'snippet,status'},
                           {'snippet':{'title':title[:150],'description':description},
                            'status':{'privacyStatus':'private'}})
        pid = obj.get('id')
        if not pid or obj.get('status',{}).get('privacyStatus')!='private':
            raise WriteError('YouTube не подтвердил создание приватного плейлиста. Проверьте библиотеку перед повтором.')
        return pid

    def get_playlist(self, pid, limit=None):
        self.log('Сверяю треки в YouTube…')
        if self.channel or limit==1:
            info = self.request('Проверка плейлиста','playlists',{'part':'snippet,status','id':pid})
            items = info.get('items',[])
            if not items or items[0].get('status',{}).get('privacyStatus')!='private':
                raise WriteError('Сохранённый плейлист не найден или перестал быть приватным. Проверьте канал и настройки доступа.')
            if self.channel and items[0]['snippet']['channelId'] != self.channel:
                raise WriteError('Плейлист принадлежит другому каналу. Выберите первоначальный канал.')
            if limit==1:
                return {'owned':bool(self.channel)}
        params={'part':'snippet','playlistId':pid,'maxResults':50}
        tracks=[]
        while True:
            page=self.request('Чтение плейлиста','playlistItems',params)
            if not isinstance(page.get('items'),list):
                raise WriteError('Не удалось сверить плейлист. Повторите вход позже.')
            tracks.extend({'videoId':it['snippet']['resourceId'].get('videoId')} for it in page['items'])
            if not page.get('nextPageToken'):
                return {'tracks':tracks}
            params['pageToken']=page['nextPageToken']

    def add_playlist_items(self,pid,ids):
        if not self.single:
            try:
                response=self.music.add_playlist_items(pid,ids)
                if isinstance(response,dict) and response.get('status')=='STATUS_SUCCEEDED':
                    return response
            except Exception:
                # A failed batch may still have committed on the server.
                pass
            self.single=True
            time.sleep(1)
            existing={t['videoId'] for t in self.get_playlist(pid)['tracks']}
            ids=[vid for vid in ids if vid not in existing]
        for vid in ids:
            self.log('Запись по одному через YouTube. Добавлено за запуск:',self.added)
            item={'playlistId':pid,'resourceId':{'kind':'youtube#video','videoId':vid}}
            result=self.request('Добавление трека '+vid,'playlistItems',{'part':'snippet'},{'snippet':item})
            if not result.get('id'):
                raise WriteError('YouTube не подтвердил добавление. При повторе треки будут сверены.')
            self.added+=1
            time.sleep(.3)
        return {'status':'STATUS_SUCCEEDED'}
