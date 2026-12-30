from unittest import TestCase
from unittest.mock import Mock,patch
from writer import Writer,WriteError


def response(obj,code=200):
    return Mock(status_code=code,json=lambda:obj)


@patch('writer.requests.request')
class TestWriter(TestCase):
    def setUp(self):
        sleep=patch('writer.time.sleep')
        sleep.start()
        self.addCleanup(sleep.stop)
        self.api=Mock()
        self.writer=Writer(self.api,'fake',Mock(),'channel')
        self.playlist={'id':'PL1','snippet':{'channelId':'channel'},'status':{'privacyStatus':'private'}}

    def test_create(self,request):
        request.return_value=response(self.playlist)
        self.assertEqual(self.writer.create_playlist('test','Spotify'),'PL1')
        self.assertEqual(request.call_args.args[0],'POST')
        self.assertTrue(request.call_args.args[1].endswith('/playlists'))
        self.assertEqual(request.call_args.kwargs['json']['status'],{'privacyStatus':'private'})
        self.api.create_playlist.assert_not_called()

    def test_quota(self,request):
        request.return_value=response({'error':{'errors':[{'reason':'quotaExceeded'}]}},403)
        with self.assertRaisesRegex(WriteError,'Создание плейлиста.*квота'):
            self.writer.create_playlist('test','Spotify')
        request.assert_called_once()

    def test_partial_batch_then_resume(self,request):
        self.api.add_playlist_items.side_effect=RuntimeError('YTMusicServerError')
        def track(vid):
            return {'snippet':{'resourceId':{'videoId':vid}}}
        request.side_effect=[response({'items':[self.playlist]}),
                             response({'items':[track('first')],'nextPageToken':'more'}),
                             response({'items':[track('second')]}),
                             response({'id':'inserted'})]
        self.writer.add_playlist_items('PL1',['first','second','third'])
        self.assertEqual(request.call_count,4)
        self.assertEqual(request.call_args.kwargs['json']['snippet']['resourceId']['videoId'],'third')
        self.assertEqual(self.writer.added,1)

    def test_wrong_channel(self,request):
        self.playlist['snippet']['channelId']='other'
        request.return_value=response({'items':[self.playlist]})
        with self.assertRaisesRegex(WriteError,'другому каналу'):
            self.writer.get_playlist('PL1')
        request.assert_called_once()

    def test_successful_batch(self,request):
        self.api.add_playlist_items.return_value={'status':'STATUS_SUCCEEDED'}
        self.writer.add_playlist_items('PL1',['first'])
        request.assert_not_called()
