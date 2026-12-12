"""Real browser with isolated email sink, SQLite, test account and HTTP on loopback."""
import os,sys,tempfile,threading
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect
from werkzeug.serving import make_server

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as root:
    os.environ.update(STORY_DB=root+"/db",MEDIA_ROOT=root,APP_SECRET="w"*64,WEB_SIGNUP_ENABLED="true",
        EMAIL_LOGIN_ENABLED="true",EMAIL_OTP_KEY="fixture"*8,WEB_CHECKOUT_ENABLED="false")
    import app
    with closing(app.db()) as db,db:
        db.execute("INSERT INTO stories(id,title,kind,plan,price,licensed,author,genre) VALUES ('sea','அலைகளின் மொழி','ai','monthly',30,1,'மயில்','மர்மம்')")
        db.execute("INSERT INTO episodes VALUES('sea',1,'fixture','sample.mp3')")
    server=make_server('127.0.0.1',0,app.app,threaded=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    host=f"localhost:{server.server_port}"
    os.environ["WEBSITE_HOST"]=host
    url="http://"+host
    codes=[]
    with patch("email_auth.send_code",side_effect=lambda env,email,code:codes.append(code)),sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("TSU_TEST_CHROMIUM"))
        page=browser.new_page(viewport={"width":390,"height":844})
        errors=[]
        page.on("pageerror",lambda err:errors.append(str(err)))
        page.goto(url)
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        if os.getenv("TEST_SCREEN"):page.screenshot(path=os.environ["TEST_SCREEN"],full_page=True)
        page.locator(".story").first.click()
        expect(page).to_have_title("அலைகளின் மொழி · Tamil Story Universe")
        page.locator("[data-auth=register]").click()
        page.locator("#email").fill("reader@example.org")
        page.locator("#verify button[type=submit]").click()
        expect(page.locator("#code")).to_be_visible()
        page.locator("#code").fill(codes[0])
        page.locator("#verify button[type=submit]").click()
        page.wait_for_url("**/web/library**",timeout=5000)
        expect(page.get_by_role("heading",name="அலைகளின் மொழி")).to_be_visible()
        assert page.request.get(url+"/listen/sea/1").status==403
        assert page.request.get(url+"/api/owner/business").status==404
        assert page.request.post(url+"/api/checkout").status==404
        assert page.request.post(url+"/web/orders",data={"story":"sea","plan":"monthly","rupees":30},headers={"X-Story-Action":"library"}).status==400
        page.locator("[data-tab=account]").click()
        page.get_by_text("சந்தாக்கள் மற்றும் கட்டணங்கள்").click()
        expect(page.get_by_text("செயலில் உள்ள சந்தாக்கள் இல்லை.")).to_be_visible()
        page.get_by_text("வெளியேறு").click()
        expect(page.locator("[data-auth=login]")).to_be_visible()
        assert page.request.get(url+"/api/library").status==401
        assert not errors,errors
        browser.close()
        print("PASS web registration, guest catalogue and SEO, subscription view, host isolation, denied purchase/media and logout")
    server.shutdown()
