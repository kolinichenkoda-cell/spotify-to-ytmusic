import unittest
from unittest.mock import patch,Mock
import requests
from desktop import channel_info,ChannelError

@patch('requests.get')
class ChannelTest(unittest.TestCase):
    def setUp(self):
        self.api=Mock()
        self.api.get_account_info.side_effect=KeyError('accountPhoto')

    def test_direct(self,get):
        get.return_value=Mock(status_code=200,json=lambda:{'items':[{'id':'UC1','snippet':{'title':'Name','customUrl':'@channel'}}]})
        info=channel_info(self.api,'demo')
        self.assertEqual(info['channelHandle'],'@channel')
        self.assertEqual(get.call_args.kwargs['params']['mine'],'true')
        self.api.get_account_info.assert_not_called()

    def test_no_profile(self,get):
        get.return_value=Mock(status_code=200,json=lambda:{'items':[]})
        with self.assertRaisesRegex(ChannelError,'профиль'):
            channel_info(self.api,'demo')
        self.api.get_account_info.assert_not_called()

    def test_expired(self,get):
        get.return_value.status_code=401
        with self.assertRaisesRegex(ChannelError,'401'):
            channel_info(self.api,'demo')
        self.api.get_account_info.assert_not_called()

    def test_quota(self,get):
        get.return_value=Mock(status_code=403,json=lambda:{'error':{'errors':[{'reason':'quotaExceeded'}]}})
        with self.assertRaisesRegex(ChannelError,'квоты'):
            channel_info(self.api,'demo')

    def test_disabled(self,get):
        get.return_value=Mock(status_code=403,json=lambda:{'error':{'details':[{'reason':'SERVICE_DISABLED'}]}})
        with self.assertRaisesRegex(ChannelError,'Включите'):
            channel_info(self.api,'demo')

    def test_fallback(self,get):
        get.side_effect=requests.Timeout()
        self.api.get_account_info.side_effect=None
        self.api.get_account_info.return_value={'accountName':'Music'}
        self.assertEqual(channel_info(self.api,'demo')['accountName'],'Music')


class SignInTest(unittest.TestCase):
    def test_device_pending_then_approved(self):
        import desktop
        approved={'access_token':'example','expires_in':3600,'refresh_token':'fake','scope':'https://www.googleapis.com/auth/youtube','token_type':'Bearer'}
        with patch('ytmusicapi.OAuthCredentials.get_code',return_value={'device_code':'demo','user_code':'DEMO'}), patch('ytmusicapi.OAuthCredentials.token_from_code',side_effect=[{'error':'authorization_pending'},approved]), patch('desktop.pause') as pause,patch('desktop.webbrowser.open'):
            api,token=desktop.youtube({'installed':{'client_id':'demo','client_secret':'demo'}})
            self.assertEqual(token,'example')
            self.assertEqual(pause.call_count,2)
            self.assertTrue(api)
