"""Isolated website, signed Telegram staff, QR decode and two-person manual review."""
from contextlib import closing
import hashlib
import hmac
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest.mock import patch
from urllib.parse import urlencode, parse_qs, urlsplit

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server
import zxingcpp

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def identity(uid):
    fields = {"auth_date": str(int(time.time())), "user": json.dumps({"id": uid})}
    secret = hmac.new(b"WebAppData", os.environ["TELEGRAM_BOT_TOKEN"].encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, "\n".join(k+"="+v for k,v in sorted(fields.items())).encode(),
                               hashlib.sha256).hexdigest()
    return urlencode(fields)


with tempfile.TemporaryDirectory() as folder:
    os.environ.update(STORY_DB=folder+"/db", MEDIA_ROOT=folder, APP_SECRET="r"*64,
        OWNER_TELEGRAM_ID="10", PAYMENT_ADMIN_IDS="11", TELEGRAM_BOT_TOKEN="fictional",
        EMAIL_LOGIN_ENABLED="true", EMAIL_OTP_KEY="x"*64, WEB_SIGNUP_ENABLED="true",
        TRIALS_ENABLED="true", PROMOS_ENABLED="true",
        MANUAL_UPI_ENABLED="true", MANUAL_UPI_TESTED="true", UPI_PAYEE_NAME="Test & Co",
        UPI_PAYEE_VPA="fixture@invalid", WEB_CHECKOUT_ENABLED="false", LIVE_PAYMENTS_ENABLED="false")
    import app
    with closing(app.db()) as db, db:
        db.execute("INSERT INTO stories(id,title,kind,plan,price,licensed) VALUES('sea','அலை','ai','monthly',30,1)")
        db.execute("INSERT INTO episodes VALUES('sea',1,'test','sample.mp3')")
        db.execute("INSERT INTO series_packages VALUES('sea','monthly',30,50,1)")
    Path(folder,"sample.mp3").write_bytes(b"fixture")
    server = make_server("127.0.0.1", 0, app.app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    os.environ["WEBSITE_HOST"] = f"localhost:{server.server_port}"
    web = "http://"+os.environ["WEBSITE_HOST"]
    mini = f"http://127.0.0.1:{server.server_port}"
    os.environ["MINIAPP_URL"] = mini
    errors, codes = [], []
    with patch("email_auth.send_code",side_effect=lambda env,email,code:codes.append(code)),sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("TSU_TEST_CHROMIUM"))

        def new_page(width=390):
            page = browser.new_page(viewport={"width":width,"height":844})
            page.on("pageerror", lambda e:errors.append(str(e)))
            page.on("dialog",lambda d:d.accept())
            return page

        def staff(uid,width):
            page = new_page(width)
            page.route("https://telegram.org/js/telegram-web-app.js",lambda r:r.fulfill(
                content_type="application/javascript",body="window.Telegram={WebApp:{initData:"+
                json.dumps(identity(uid))+",ready(){}}}"))
            page.goto(mini)
            expect(page.get_by_role("heading",name="அலை",exact=True)).to_be_visible()
            expect(page.get_by_text("UPI QR",exact=False)).to_have_count(0)
            page.locator("[data-tab=account]").click()
            page.get_by_text("Website payments",exact=True).click()
            page.get_by_text("UPI review queue").click()
            return page

        reader = new_page()
        reader.goto(web)
        reader.locator("[data-auth=register]").click()
        reader.locator("#email").fill("test@example.org")
        reader.locator("#verify button[type=submit]").click()
        expect(reader.locator("#code")).to_be_visible()
        reader.locator("#code").fill(codes[0])
        reader.locator("#verify button[type=submit]").click()
        reader.get_by_role("button",name="UPI QR").click()
        expect(reader.locator(".qr")).to_be_visible()
        key = reader.request.get(web+"/web/session").json()["orders"][0]["id"]
        raw = reader.request.get(web+"/web/upi/"+key+"/qr").body()
        uri = urlsplit(zxingcpp.read_barcode(Image.open(BytesIO(raw)).convert("RGB")).text)
        assert uri.scheme=="upi" and uri.netloc=="pay"
        assert parse_qs(uri.query)==dict(pa=["fixture@invalid"],pn=["Test & Co"],tr=[key],
                                        am=["30.00"],tn=["TSU "+key],cu=["INR"])
        assert reader.evaluate("document.documentElement.scrollWidth <= innerWidth")
        utr = "012345678901"
        shot = Image.new("RGB",(480,640),"white")
        ImageDraw.Draw(shot).text((20,50),"TEST ONLY  "+key+"\nINR 30\n"+utr,fill="black")
        shot.save(folder+"/fixture.png")
        reader.locator("#extra input[inputmode=numeric]").fill(utr)
        reader.locator("#extra input[type=file]").set_input_files(folder+"/fixture.png")
        reader.locator("#extra button[type=submit]").click()
        expect(reader.get_by_text("வங்கி வரவு சரிபார்ப்பில் உள்ளது")).to_be_visible()
        assert reader.request.get(web+"/listen/sea/1").status==403
        for uid,width in [(11,390),(10,1280)]:
            page=staff(uid,width)
            page.get_by_text("View screenshot").click()
            expect(page.locator(".proof")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.get_by_label("Bank credit UTR").fill(utr)
            page.get_by_label("Bank amount in INR").fill("30")
            page.get_by_label("Bank order reference").fill(key)
            page.get_by_label("I checked").check()
            page.locator("#extra button[type=submit]").click()
            expected="Awaiting owner approval" if uid==11 else "No orders in this queue."
            expect(page.get_by_text(expected,exact=True)).to_be_visible()
            if uid==11:
                assert reader.request.get(web+"/listen/sea/1").status==403
                page.get_by_role("button",name="Series pricing",exact=True).click()
                page.get_by_label("Series",exact=True).select_option("sea")
                page.get_by_label("Plan",exact=True).select_option("yearly")
                page.get_by_label("Website price in INR").fill("180")
                page.get_by_label("Telegram Stars",exact=True).fill("270")
                page.get_by_role("button",name="Propose price").click()
                expect(page.get_by_text("Sent for owner approval")).to_be_visible()
        reader.get_by_text("புதுப்பிக்க",exact=True).click()
        expect(reader.get_by_text("கட்டணம் அங்கீகரிக்கப்பட்டது")).to_be_visible()
        assert reader.request.get(web+"/listen/sea/1").status==200
        page.locator("#ownerPanel").click()
        with patch("media_monitor.report",return_value={"media_alert":"cache_quota","cache_mib":2700,
                   "cache_limit_mib":3072,"cache_entries":3,"cache_entry_limit":128}):
            page.get_by_text("Audience and campaigns").click()
            expect(page.get_by_role("alert").filter(has_text="Storage alert")).to_be_visible()
            expect(page.get_by_text("Playback cache · 2700 / 3072 MiB",exact=False)).to_be_visible()
        expect(page.get_by_text("1 approved this month",exact=False)).to_be_visible()
        page.get_by_role("button",name="Back",exact=True).click()
        page.get_by_role("button",name="Price proposals",exact=True).click()
        page.get_by_role("button",name="Publish price").click()
        expect(page.get_by_text("No pending prices.")).to_be_visible()
        assert any(r["plan"]=="yearly" for r in reader.request.get(web+"/api/packages/sea").json())
        page.get_by_role("button",name="Back",exact=True).click()
        page.get_by_role("button",name="Trials and gifts").click()
        page.get_by_role("button",name="Offer trial").click()
        expect(page.get_by_role("button",name="Stop offering")).to_be_visible()
        page.get_by_role("button",name="Create gift").click()
        page.get_by_role("button",name="Hide and refresh").click()
        page.get_by_role("button",name="Cancel gift").click()
        expect(page.get_by_role("button",name="Cancel gift")).to_have_count(0)
        assert not errors,errors
        browser.close()
        print("PASS QR payload, Tamil proof submission, staff evidence, independent approvals, access, INR dashboard, price proposals, trials and gifts")
    server.shutdown()
