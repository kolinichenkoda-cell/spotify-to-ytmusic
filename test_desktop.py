import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import transfer


class Progress(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(temp.name)
        delay = patch('transfer.time.sleep')
        delay.start()
        self.addCleanup(delay.stop)
        self.groups = [('List', [('Song '+str(i),'Artist') for i in range(105)])]
        self.api = Mock()
        self.api.create_playlist.side_effect = ['playlist1','playlist2']
        self.api.search.side_effect = lambda q, **kw: [
            dict(title=q[7:], artists=[dict(name='Artist')],videoId=q.split()[-1])]
        self.api.add_playlist_items.return_value = dict(status='STATUS_SUCCEEDED')
        self.api.get_playlist.return_value = dict(owned=True, tracks=[])
        transfer.run(self.api, self.groups, False, lambda *a,**k:None)
        self.report = Path('report.csv').read_bytes()

    def write(self, account):
        transfer.run(self.api,self.groups,True,lambda *a,**k:None,account,True)

    def test_resume_after_failure(self):
        self.api.add_playlist_items.side_effect = [dict(status='STATUS_SUCCEEDED'),ConnectionError()]
        with self.assertRaises(ConnectionError):
            self.write('alpha')
        self.assertEqual(self.report,Path('report.csv').read_bytes())
        self.api.add_playlist_items.side_effect = None
        self.api.get_playlist.return_value['tracks'] = [dict(videoId=str(i)) for i in range(50)]
        self.write('alpha')
        self.api.create_playlist.assert_called_once()
        self.assertEqual(self.api.add_playlist_items.call_args_list[-2].args[1],list(map(str,range(50,100))))
        self.assertEqual(self.api.add_playlist_items.call_args.args[1],list(map(str,range(100,105))))

    def test_account_change(self):
        self.write('alpha')
        self.write('beta')
        self.assertEqual(self.api.create_playlist.call_count,2)
        self.api.get_playlist.assert_not_called()

    def test_legacy(self):
        self.write(None)
        self.write('alpha')
        self.api.create_playlist.assert_called_once()

    def test_legacy_wrong_owner(self):
        self.write(None)
        self.api.get_playlist.return_value['owned']=False
        self.api.add_playlist_items.reset_mock()
        with self.assertRaises(RuntimeError):
            self.write('beta')
        self.api.add_playlist_items.assert_not_called()
