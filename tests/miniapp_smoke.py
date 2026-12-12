"""Synthetic Mini App end-to-end check using a signed fixture and local FFmpeg."""
import hashlib, hmac, json, os, sys, tempfile, threading, time
from contextlib import closing
from pathlib import Path
from urllib.parse import urlencode

from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as folder:
    os.environ.update(APP_SECRET='p'*64, STORY_DB=folder+'/test.db', MEDIA_ROOT=folder,
                      TELEGRAM_BOT_TOKEN='synthetic-fixture-token', OWNER_TELEGRAM_ID='10',
                      LIVE_PAYMENTS_ENABLED='false', STUDIO_ENABLED='true', STUDIO_ROOT=folder+'/studio')
    import app
    import subprocess
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=440:duration=3',folder+'/voice.mp3'],check=True)
    with closing(app.db()) as db, db:
        sid='own-00000000000000000001'
        db.execute("INSERT INTO stories(id,title,kind,plan,price,licensed,author,genre) VALUES (?,?,'ai','lifetime',40,1,'மீரா','Fantasy')",(sid,'கடலின் கதவு'))
        db.executemany('INSERT INTO episodes VALUES(?,?,?,?)',[(sid,1,'a','voice.mp3'),(sid,2,'b','voice.mp3')])
        db.execute("INSERT INTO grants(user_id,story_id,charge) VALUES(10,?,'fixture')",(sid,))
        db.executemany("INSERT INTO telegram_inbox(chat,message,caption) VALUES('10',?,?)",
                       [(n, f'Fixture import {n}') for n in range(1,102)])
    server=make_server('127.0.0.1',0,app.app,threaded=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    token=os.environ['TELEGRAM_BOT_TOKEN'].encode()
    def fake_init(uid):
        fields={'auth_date':str(int(time.time())),'user':json.dumps({'id':uid},separators=(',',':'))}
        secret=hmac.new(b'WebAppData',token,hashlib.sha256).digest()
        fields['hash']=hmac.new(secret,'\n'.join(key+'='+fields[key] for key in sorted(fields)).encode(),hashlib.sha256).hexdigest()
        return urlencode(fields)
    url=f'http://localhost:{server.server_port}/'
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv('TSU_TEST_CHROMIUM'),args=['--autoplay-policy=no-user-gesture-required'])
        owner=browser.new_page(viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
        errors=[]
        owner.on('pageerror',lambda error: errors.append(str(error)))
        def launch(page,uid):
            page.route('https://telegram.org/js/telegram-web-app.js',lambda r:r.fulfill(content_type='application/javascript',body='window.Telegram={WebApp:{initData:'+json.dumps(fake_init(uid))+',ready(){},colorScheme:"dark"}};'))
            page.goto(url)
        launch(owner,10)
        expect(owner.get_by_role('heading',name='கடலின் கதவு')).to_be_visible()
        owner.get_by_role('button',name='சொந்தக் கதைகள்').click()
        expect(owner.get_by_role('heading',name='கடலின் கதவு')).to_be_visible()
        owner.get_by_role('button',name='Switch colour theme').click()
        expect(owner.locator('html')).to_have_attribute('data-theme','light')
        owner.get_by_role('button',name='Change language').click()
        expect(owner.get_by_role('button',name='Search',exact=True)).to_be_visible()
        owner.get_by_role('button',name='Search',exact=True).click()
        owner.get_by_role('searchbox').fill('மீரா')
        expect(owner.get_by_role('heading',name='கடலின் கதவு')).to_be_visible()
        owner.once('dialog',lambda d:d.accept('1-2'))
        owner.get_by_role('button',name='Listen',exact=True).click()
        owner.get_by_role('button',name='Ep 2',exact=True).click()
        expect(owner.get_by_role('heading',name='கடலின் கதவு · Ep 2')).to_be_visible()
        owner.get_by_role('button',name='Previous episode').click()
        expect(owner.get_by_role('heading',name='கடலின் கதவு · Ep 1')).to_be_visible()
        owner.get_by_role('combobox',name='Playback speed').select_option('1.5')
        assert owner.locator('#playerDock audio').evaluate('n=>n.playbackRate')==1.5
        assert owner.evaluate('document.documentElement.scrollWidth <= innerWidth')
        owner.get_by_role('button',name='Account',exact=True).click()
        owner.get_by_role('button',name='Owner Control Centre').click()
        owner.get_by_role('button',name='Dealer centre').click()
        expect(owner.get_by_text('Monthly sources and jobs')).to_be_visible()
        owner.get_by_text('Software updates',exact=True).click()
        expect(owner.get_by_text('Scheduled checks disabled')).to_be_visible()
        owner.get_by_role('button',name='Back',exact=True).click()
        owner.get_by_role('button',name='Audience and campaigns').click()
        expect(owner.get_by_text('1 active customers · 0 expired')).to_be_visible()
        owner.get_by_role('button',name='Back',exact=True).click()
        owner.get_by_role('button',name='Action inbox').click()
        expect(owner.get_by_text('30d · 0 orders · 0 Stars')).to_be_visible()
        owner.get_by_role('button',name='Back',exact=True).click()
        owner.get_by_role('button',name='Import queue').click()
        owner.get_by_role('button',name='Older imports').click()
        expect(owner.get_by_text('Fixture import 1',exact=True)).to_be_visible()
        owner.get_by_role('button',name='Newest imports').click()
        expect(owner.get_by_text('Fixture import 101',exact=True)).to_be_visible()
        owner.get_by_role('button',name='Pause all Telegram intake').click()
        expect(owner.get_by_role('button',name='Resume all Telegram intake')).to_be_visible()
        owner.get_by_role('button',name='Back',exact=True).click()
        owner.get_by_role('button',name='Original Story Studio').click()
        owner.get_by_label('Series title').fill('சோதனைக் கதை')
        owner.get_by_label('Original rights reference').fill('Test ownership')
        owner.get_by_label('Story bible').fill('A long fictional story bible for a synthetic browser fixture.')
        owner.get_by_label('Original script',exact=False).first.fill('This fixture text is written for the browser test and does not represent any published material or a real customer episode.')
        owner.get_by_role('button',name='Create episode').click()
        expect(owner.get_by_role('button',name='Queue narration')).to_be_visible()
        owner.get_by_text('Story continuity, voices and pronunciation').click()
        owner.get_by_label('Chapter plan (JSON)').fill('{"day":7,"narrator":"female","speed":1.3}')
        with owner.expect_response(lambda r:r.request.method=="POST" and "/api/owner/studio/" in r.url) as saved:
            owner.get_by_role('button',name='Save chapter plan').click()
        assert saved.value.status==200 and owner.request.get(saved.value.url).json()["plan"]["day"]==7
        expect(owner.locator('details[open]')).to_have_count(0)
        owner.get_by_role('button',name='Queue narration').click()
        expect(owner.get_by_text('queued',exact=True)).to_be_visible()
        guest=browser.new_page(viewport={'width':1280,'height':900})
        launch(guest,20)
        expect(guest.get_by_text('🔒 அணுகல் தேவை')).to_be_visible()
        assert guest.request.get(url+'listen/'+sid+'/1').status==403
        assert guest.request.get(url+'api/owner/studio').status==403
        assert guest.request.get(url+'api/owner/integrations').status==403
        assert not errors,errors
        print('PASS Chromium 390x844 and 1280x900. Signed fixture sessions, Tamil alias/author search, language/theme, playback and previous, speed, native range prompt, sales, intake pagination and pause, Studio manual draft, guest media and owner denial.')
        browser.close()
    server.shutdown()
