import unittest
from unittest.mock import Mock, patch
import tempfile
import os
from remaining import missing, checklist
from transfer import run, choose


class Retry(unittest.TestCase):
    def test_variants(self):
        song = dict(videoId='valid',title='Example',artists=[dict(name='Artist')])
        for extra in (' - Remastered 2011',' (feat. Guest)',' - 2011 Remaster'):
            self.assertEqual(choose([song],'Example'+extra,'Artist',True),'valid')
        for extra in (' - Live',' (Cover)',' - Remix'):
            self.assertFalse(choose([song],'Example'+extra,'Artist',True))
        self.assertFalse(choose([song],'Example','Other',True))
        song['artists']=[dict(name='Иван Дорн')]
        self.assertEqual(choose([song],'Example','Ivan Dorn',True),'valid')

    @patch('transfer.time.sleep')
    def test_retry(self,delay):
        with tempfile.TemporaryDirectory() as folder:
            before=os.getcwd()
            try:
                os.chdir(folder)
                data=[('List',[('∞','Singer'),('Example - Remastered 2011','Artist'),
                               ('Example - Remastered 2011','Artist'),('<script>','Other')])]
                api=Mock()
                api.search.return_value=[dict(videoId='one',title='∞',artists=[dict(name='Singer')]),
                                         dict(videoId='two',title='Example',artists=[dict(name='Artist')])]
                run(api,data,False)
                self.assertEqual(len(missing('report.csv')),2)
                api.search.reset_mock()
                run(api,data,False,retry=True)
                self.assertEqual(api.search.call_count,2)
                self.assertEqual(missing('report.csv'),{('Other','<script>'):[4]})
                self.assertIn(b'&lt;script&gt;',checklist('report.csv'))
                api.create_playlist.assert_not_called()
            finally:
                os.chdir(before)
