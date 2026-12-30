from unittest import TestCase
from unittest.mock import patch,Mock
from transfer import video_match,youtube_search

class VideoTest(TestCase):
    def test_video(self):
        row={'id':{'videoId':'abcdefghijk'},'snippet':{'channelTitle':'GroupVEVO','title':'Group - Song (Official Music Video)'}}
        self.assertEqual(video_match([row],'Song','Group'),'abcdefghijk')
        self.assertFalse(video_match([row],'Song','Other'))
        row['snippet']['title']='Song (Cover)'
        self.assertFalse(video_match([row],'Song','Group'))

    def test_quota(self):
        api=Mock(headers={'authorization':'Bearer mock'})
        with patch('requests.get') as get:
            get.return_value.status_code=403
            self.assertIsNone(youtube_search(api,'Song','Group'))
            self.assertEqual(get.call_args.kwargs['params']['videoCategoryId'],'10')
