import unittest
from unittest.mock import Mock, patch
from spotify_link import collect, summary

class LinkTest(unittest.TestCase):
    @patch('spotify_link.time.sleep')
    def test_scroll(self, sleep):
        page = Mock()
        page.evaluate.side_effect = lambda script: None if 'scrollBy' in script else page.rows.pop(0)
        page.rows = [[[i,str(i),'artist'] for i in range(start,min(start+50,1585))]
                     for start in range(1,1585,40)]
        self.assertEqual(collect(page,1584),[(str(i),'artist') for i in range(1,1585)])

    @patch('spotify_link.time.sleep')
    def test_missing(self, sleep):
        page = Mock()
        page.evaluate.return_value = [[1,'title','artist']]
        with self.assertRaises(ValueError):
            collect(page,2)

    def test_count(self):
        self.assertEqual(summary('<meta property="og:title" content="Mix"><meta property="og:description" content="Playlist · 1,584 items">'),('Mix',1584))
