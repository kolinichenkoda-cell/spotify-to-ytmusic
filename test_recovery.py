import sqlite3
from unittest import TestCase
from unittest.mock import Mock, patch
import requests
from transfer import upload
from writer import Writer, WriteError


def answer(data, status=200):
    return Mock(status_code=status,json=lambda:data)


class SimulatedYouTube:
    def __init__(self):
        self.items=[]
        self.created=0
        self.lost_response=False
        self.bad=None
        self.quota=None
        self.omit=None

    def request(self,method,url,params,json,**kwargs):
        if url.endswith('/playlists'):
            if method=='POST':
                self.created+=1
                self.playlist=dict(id='PL_test',status=json['status'],snippet=dict(json['snippet'],channelId='UC1'))
                if self.lost_response:
                    raise requests.Timeout()
                return answer(self.playlist)
            return answer({'items':[self.playlist]})
        if method=='GET':
            pos=int(params.get('pageToken','0'))
            chunk=self.items[pos:pos+50]
            data={'items':[{'snippet':{'resourceId':{'videoId':v}}} for v in chunk]}
            if pos+50<len(self.items):
                data['nextPageToken']=str(pos+50)
            return answer(data)
        v=json['snippet']['resourceId']['videoId']
        if v==self.bad:
            return answer({'error':{'errors':[{'reason':'videoNotFound'}]}},404)
        if self.quota is not None and len(self.items)>=self.quota:
            return answer({'error':{'errors':[{'reason':'quotaExceeded'}]}},403)
        self.items.append(v)
        return answer({'id':'inserted'})

    def add_playlist_items(self,pid,ids):
        self.items.extend(v for v in ids if v!=self.omit)
        return {'status':'STATUS_SUCCEEDED'}


class TestRecovery(TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:',isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.execute('CREATE TABLE lists(k TEXT PRIMARY KEY,pid TEXT)')
        self.remote=SimulatedYouTube()
        self.ids=[f'v{n:010d}' for n in range(1209)]
        self.log=lambda *a,**k:None
        for mocked in (patch('writer.requests.request',self.remote.request),patch('writer.time.sleep')):
            mocked.start()
            self.addCleanup(mocked.stop)

    def run_once(self, single=False):
        writer=Writer(self.remote,'test',self.log,'UC1')
        writer.single=single
        upload(writer,self.db,'key','List',self.ids,self.log)
        return writer

    def test_quota_resume_1209(self):
        self.remote.quota=197
        with self.assertRaisesRegex(WriteError,'квота'):
            self.run_once(True)
        self.assertEqual(self.remote.items,self.ids[:197])
        self.remote.quota=None
        result=self.run_once()
        self.assertEqual(result.verified,1209)
        self.assertEqual(self.remote.items,self.ids)
        self.assertEqual(self.remote.created,1)

    def test_timeout_after_create(self):
        self.remote.lost_response=True
        with self.assertRaises(WriteError):
            self.run_once()
        self.remote.items=self.ids[:5]
        self.run_once()
        self.assertEqual(self.remote.created,1)
        self.assertEqual(self.remote.items,self.ids)

    def test_batch_false_success(self):
        self.remote.omit=self.ids[18]
        result=self.run_once()
        self.assertEqual(result.verified,1208)
        self.assertEqual(result.absent,[('List',self.ids[18])])

    def test_bad_video_continues(self):
        self.remote.bad=self.ids[3]
        result=self.run_once(True)
        self.assertEqual(result.verified,1208)
        self.assertEqual(result.absent,[('List',self.ids[3])])
        self.assertEqual(self.remote.items[-1],self.ids[-1])

    def test_repeat_full(self):
        self.run_once()
        self.run_once()
        self.assertEqual(self.remote.items,self.ids)
        self.assertEqual(self.remote.created,1)
