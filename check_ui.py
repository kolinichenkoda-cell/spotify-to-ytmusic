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
 d.youtube=lambda client:api
 file=io.BytesIO()
 with zipfile.ZipFile(file,'w') as z:z.writestr('YourLibrary.json',json.dumps({'tracks':[{'track':'Test','artist':'Singer'}]}))
 browser=p.chromium.launch(executable_path='/usr/bin/chromium')
 page=browser.new_page()
 page.set_default_timeout(6000)
 page.on('pageerror',lambda err: print(err))
 page.goto('http://'+d.host+d.key)
 page.locator('#sound').click()
 assert page.locator('#sound').get_attribute('aria-pressed')=='false'
 page.locator('#sound').click()
 page.wait_for_function("sound.readyState>1 && document.querySelector('img').naturalWidth>0")
 page.screenshot(path='/tmp/panel.png')
 page.fill('#url','bad')
 page.click('#scan')
 assert page.is_visible('#warn')
 page.locator('#archive').set_input_files(dict(name='music.zip',mimeType='application/zip',buffer=file.getvalue()))
 page.locator('#report').wait_for()
 assert page.inner_text('#hits')=='1'
 page.click('#approve')
 page.locator('#client').set_input_files(dict(name='bad.json',mimeType='application/json',buffer=b'{}'))
 assert page.is_disabled('#apply')
 page.locator('#client').set_input_files(dict(name='client.json',mimeType='application/json',buffer=b'{"installed":{"client_id":"xyz.apps.googleusercontent.com","client_secret":"fake"}}'))
 page.click('#apply')
 page.locator('#next').wait_for()
 assert 'Test Channel' in page.inner_text('#prompt')
 api.create_playlist.assert_not_called()
 page.click('#stop')
 page.locator('#approve').wait_for()
 api.create_playlist.assert_not_called()
 page.click('#approve')
 page.click('#apply')
 page.locator('#next').wait_for()
 page.locator('#next').dblclick()
 page.locator('#links a').wait_for()
 api.add_playlist_items.assert_called_once_with('test',['valid'])
 api.create_playlist.assert_called_once()
 page.click('#again')
 assert page.is_visible('#scan')
 print('GUI smoke passed')
 browser.close()
 server.shutdown()
