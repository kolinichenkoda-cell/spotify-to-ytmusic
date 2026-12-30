import desktop as d, tempfile,os,threading,io,zipfile,json
from unittest.mock import Mock
from playwright.sync_api import sync_playwright
with tempfile.TemporaryDirectory() as home, sync_playwright() as p:
 os.chdir(home)
 server=d.ThreadingHTTPServer(('127.0.0.1',0),d.Handler)
 d.host='127.0.0.1:'+str(server.server_port)
 threading.Thread(target=server.serve_forever,daemon=True).start()
 api=Mock()
 api.search.return_value=[{'title':'Test','artists':[{'name':'Singer'}],'videoId':'valid'}]
 api.get_account_info.return_value={'accountName':'Test Channel'}
 api.create_playlist.return_value='test'
 api.add_playlist_items.return_value={'status':'STATUS_SUCCEEDED'}
 d.transfer.connect=lambda write:api
 d.youtube=lambda client:(api,'test-token')
 import requests
 original=requests.get
 def fake_get(url,**kwargs):
  if url.endswith('/youtube/v3/channels'):
   return Mock(status_code=200,json=lambda:{'items':[{'id':'UCtest','snippet':{'title':'Test Channel','customUrl':'@test'}}]})
  return original(url,**kwargs)
 requests.get=fake_get
 requests.request=Mock(return_value=Mock(status_code=200,json=lambda:{'id':'test','status':{'privacyStatus':'private'}}))
 file=io.BytesIO()
 with zipfile.ZipFile(file,'w') as z:z.writestr('YourLibrary.json',json.dumps({'tracks':[{'track':'Test','artist':'Singer'},{'track':'More - Remastered 2011','artist':'Singer'},{'track':'Video','artist':'Singer'}]}))
 browser=p.chromium.launch(executable_path='/usr/bin/chromium')
 page=browser.new_page()
 page.set_default_timeout(6000)
 errors=[]
 page.on('pageerror',lambda err: errors.append(err))
 page.goto('http://'+d.host+d.key)
 page.wait_for_function('loaded && music.readyState>1 && sound.readyState>1')
 assert page.evaluate('enabled && musicOn && music.loop')
 page.click('#url')
 page.wait_for_function('!music.paused && music.currentTime>0')
 page.click('#sound')
 assert page.evaluate('!enabled && !music.paused')
 page.click('#music')
 page.wait_for_function('state.musicMuted && state.muted')
 page.reload()
 page.wait_for_function('loaded && !enabled && !musicOn && music.paused')
 page.click('#music')
 page.click('#sound')
 page.wait_for_function('!music.paused && !sound.paused')
 page.wait_for_function("document.querySelector('img').naturalWidth>0")
 page.evaluate('music.currentTime = music.duration - 0.15')
 page.wait_for_function('music.currentTime<2 && !music.paused')
 page.set_viewport_size(dict(width=390,height=740))
 assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
 page.set_viewport_size(dict(width=1060,height=810))
 page.click('#nose')
 page.wait_for_function("horn && horn.state==='running'")
 page.screenshot(path='/tmp/panel23.png')
 page.locator('#archive').set_input_files(dict(name='broken.zip',mimeType='application/zip',buffer=b'not a zip'))
 page.wait_for_function('state.error && !state.busy')
 assert not api.search.called
 page.fill('#url','bad')
 page.click('#scan')
 assert page.is_visible('#warn')
 page.locator('#archive').set_input_files(dict(name='music.zip',mimeType='application/zip',buffer=file.getvalue()))
 page.locator('#report').wait_for()
 assert page.inner_text('#hits')=='1'
 assert page.inner_text('#missing')=='2'
 with page.expect_download() as download:
  page.click('#rest a')
 assert 'More - Remastered' in download.value.path().read_text()
 api.search.return_value=[{'title':'More','artists':[{'name':'Singer'}],'videoId':'new'}]
 page.click('#retry')
 page.wait_for_function('state.hits===2 && !state.busy')
 assert page.inner_text('#missing')=='1'
 assert api.search.call_count==5
 page.click('#findVideos')
 page.locator('#client').set_input_files(dict(name='bad.json',mimeType='application/json',buffer=b'{}'))
 assert page.is_disabled('#apply')
 page.locator('#client').set_input_files(dict(name='client.json',mimeType='application/json',buffer=b'{"installed":{"client_id":"xyz.apps.googleusercontent.com","client_secret":"fake"}}'))
 d.transfer.youtube_search=Mock(return_value='abcdefghijk')
 page.click('#apply')
 page.wait_for_function('state.hits===3 && !state.busy')
 d.transfer.youtube_search.assert_called_once_with(api,'Video','Singer')
 assert page.locator('#clips a').count()==1
 api.create_playlist.assert_not_called()
 page.click('#approve')
 page.click('#apply')
 page.locator('#next').wait_for()
 assert 'Test Channel @test (UCtest)' in page.inner_text('#prompt')
 api.get_account_info.assert_not_called()
 api.create_playlist.assert_not_called()
 page.click('#stop')
 page.locator('#approve').wait_for()
 api.create_playlist.assert_not_called()
 page.click('#approve')
 page.click('#apply')
 page.locator('#next').wait_for()
 page.locator('#next').dblclick()
 page.locator('#links a').wait_for()
 api.add_playlist_items.assert_called_once_with('test',['valid','new','abcdefghijk'])
 requests.request.assert_called_once()
 api.create_playlist.assert_not_called()
 page.click('#again')
 assert page.is_visible('#scan')
 assert not errors,errors
 print('GUI smoke passed')
 browser.close()
 server.shutdown()
