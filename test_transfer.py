from transfer import *
from unittest.mock import Mock, patch
import tempfile, unittest

class Test(unittest.TestCase):
    @patch('transfer.time.sleep')
    def test_resume(self, sleep):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path.cwd()
            os.chdir(tmp)
            try:
                with zipfile.ZipFile('data.zip','w') as z:
                    z.writestr('Spotify Account Data/YourLibrary.json',json.dumps({'tracks':[{'track':'А','artist':'Б'}]*501}))
                    z.writestr('Playlist1.json',json.dumps({'playlists':[{'name':'Mix','items':[{'track':{'trackName':'А','artistName':'Б'}},{'episode':{}}]}]}))
                groups = list(playlists(Path('data.zip')))
                api = Mock()
                api.search.return_value = [dict(title='А live',videoId='bad',artists=[dict(name='Б')]),dict(title='а',videoId='ok',artists=[dict(name='б')])]
                api.create_playlist.side_effect = ['one','two']
                api.add_playlist_items.return_value = dict(status='STATUS_SUCCEEDED')
                api.get_playlist.return_value = dict(tracks=[dict(videoId='ok')])
                run(api,groups,False)
                api.create_playlist.assert_not_called()
                run(api,groups,True)
                run(api,groups,True)
                self.assertEqual(api.search.call_count,1)
                self.assertEqual(api.create_playlist.call_count,2)
                self.assertEqual(api.add_playlist_items.call_count,2)
                api.add_playlist_items.assert_called_with('two',['ok'])
            finally:
                os.chdir(old)
