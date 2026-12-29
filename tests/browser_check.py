"""Optional browser test; requires playwright and Chromium executable."""
import os
from pathlib import Path
import tempfile
import threading
import time
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
from playwright.sync_api import sync_playwright,expect
def provider(key,path,body=None):
    if path=="/models":return {"data":[{"id":"test-model"}]}
    assert body["messages"][-1]["content"]=="Привет"
    assert "Локальная заметка" not in str(body)
    time.sleep(.8)
    return {"choices":[{"message":{"content":"Привет. **Готова помочь.**\n\n# Вечер во дворце\n\n*Тихий свет фонарей.*\n\n- Первый пункт\n- Второй пункт\n\n> Прямой разговор\n\n<iframe src=x></iframe>"}}]}
with tempfile.TemporaryDirectory() as temp:
    app=server.App(Path(temp)/"db.sqlite3",provider)
    with server.ThreadingHTTPServer(("127.0.0.1",0),server.make_handler(app)) as srv:
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        try:
            url=f"http://127.0.0.1:{srv.server_port}"
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or None,headless=True,args=["--no-sandbox"])
                p=browser.new_page(viewport={"width":1440,"height":920});p.goto(url)
                expect(p.locator("#noteCount")).to_have_text("0")
                expect(p.locator(".empty")).to_be_visible()
                expect(p.locator("#chat-panel")).to_be_hidden()
                expect(p.locator("#open-chat .portrait-main")).to_be_visible()
                box=p.locator("#open-chat").bounding_box()
                p.mouse.move(box["x"]+box["width"]/2,box["y"]+box["height"]/2)
                p.mouse.down();p.mouse.move(260,300,steps=12);p.mouse.up()
                expect(p.locator("#chat-panel")).to_be_hidden()
                pos=p.locator("#empress-panel").bounding_box()
                assert pos["x"]<600 and pos["y"]<600,pos
                p.wait_for_function("fetch('/api/state',{headers:{'X-Tenreisia':document.querySelector('meta[name=tenreisia-token]').content}}).then(r=>r.json()).then(d=>d.avatar_position.x<0.7)")
                p.reload();expect(p.locator("#open-chat")).to_be_visible()
                p.wait_for_function("document.getElementById('empress-panel').getBoundingClientRect().left<600")
                assert p.locator("#open-chat .portrait-main").evaluate("img=>img.complete && img.naturalWidth===1254 && img.naturalHeight===1254")
                assert not p.locator("#open-chat").inner_text().strip()
                assert p.locator("#empress-panel button").count()==1
                p.locator("#open-chat").click(button="right")
                expect(p.locator("#avatar-dialog")).to_be_visible()
                expect(p.locator("#chat-panel")).to_be_hidden()
                rect=p.locator("#avatar-dialog").bounding_box()
                assert abs(rect["x"]+rect["width"]/2-720)<3
                p.locator("#avatar-size-range").fill("8")
                expect(p.locator("#avatar-size-value")).to_have_text("400 px")
                p.locator("#avatar-opacity").fill("65")
                expect(p.locator("#avatar-opacity-value")).to_have_text("65%")
                p.locator("#avatar-tab-effects").click()
                p.locator("#avatar-particles").fill("80")
                expect(p.locator("#avatar-particles-value")).to_have_text("80%")
                p.locator("#avatar-motion").uncheck()
                expect(p.locator("#avatar-save-state")).to_have_text("Сохранено локально")
                p.locator("#avatar-dialog [data-close='avatar-dialog']").last.click()
                expect(p.locator("#open-chat .avatar-art")).to_have_attribute("data-motion","false")
                assert p.locator("#open-chat .avatar-particles i").count()==10
                assert abs(p.locator("#open-chat .avatar-figure").evaluate("e=>Number(getComputedStyle(e).opacity)")-.65)<.01
                p.reload();expect(p.locator("#open-chat .avatar-art")).to_have_attribute("data-motion","false")
                p.locator("#open-chat").click(button="right")
                p.locator("#avatar-tab-look").click()
                expect(p.locator("#avatar-size-value")).to_have_text("400 px")
                expect(p.locator("#avatar-opacity-value")).to_have_text("65%")
                p.locator("#avatar-size-range").fill("4")
                p.locator("#avatar-opacity").fill("100")
                p.locator("#avatar-tab-effects").click()
                p.locator("#avatar-particles").fill("0")
                p.locator("#avatar-motion").check()
                expect(p.locator("#avatar-save-state")).to_have_text("Сохранено локально")
                p.locator("#avatar-dialog [data-close='avatar-dialog']").last.click()
                expect(p.locator("#open-chat .avatar-art")).to_have_attribute("data-motion","true")
                assert p.locator("#open-chat .avatar-particles i").count()==0
                assert p.locator("#open-chat .hair-left").evaluate("e=>getComputedStyle(e).animationName")=="hair-left-sway"
                p.emulate_media(reduced_motion="reduce")
                assert p.locator("#open-chat .hair-left").evaluate("e=>getComputedStyle(e).animationName")=="none"
                p.emulate_media(reduced_motion="no-preference")
                p.locator("#open-chat").click(button="right")
                p.locator("#avatar-tab-look").click()
                p.locator("#avatar-quality").select_option("balanced")
                expect(p.locator("#avatar-resolution")).to_contain_text("440")
                expect(p.locator("#open-chat .portrait-main")).to_have_js_property("naturalWidth",440)
                p.locator("#avatar-quality").select_option("hd")
                expect(p.locator("#open-chat .portrait-main")).to_have_js_property("naturalWidth",1254)
                p.locator("#avatar-tab-effects").click()
                p.locator("#avatar-preset").select_option("magic")
                expect(p.locator("#avatar-glow")).to_be_checked()
                expect(p.locator("#avatar-shimmer")).to_be_checked()
                expect(p.locator("#avatar-petals")).to_be_checked()
                expect(p.locator("#avatar-float")).to_be_checked()
                expect(p.locator("#avatar-pulse")).to_be_checked()
                assert p.locator("#open-chat .avatar-petals i").count()==7
                p.locator("#avatar-tab-behavior").click()
                p.locator("#avatar-locked").check()
                p.locator("#avatar-profile-name").fill("Золотой вечер")
                p.locator("#avatar-profile-save").click()
                expect(p.locator("#avatar-profile-select")).to_have_value("Золотой вечер")
                expect(p.locator("#avatar-save-state")).to_have_text("Сохранено локально")
                p.locator("#avatar-dialog [data-close='avatar-dialog']").last.click()
                p.reload();expect(p.locator("#empress-panel")).to_have_attribute("data-locked","true")
                before=p.locator("#empress-panel").bounding_box()
                p.mouse.move(before["x"]+before["width"]/2,before["y"]+before["height"]/2);p.mouse.down();p.mouse.move(900,600,steps=8);p.mouse.up()
                assert p.locator("#empress-panel").bounding_box()==before
                expect(p.locator("#chat-panel")).to_be_hidden()
                p.locator("#open-chat").click(button="right");p.locator("#avatar-tab-effects").click()
                p.locator("#avatar-preset").select_option("classic")
                expect(p.locator("#avatar-glow")).not_to_be_checked()
                p.locator("#avatar-tab-behavior").click()
                p.locator("#avatar-profile-select").select_option("Золотой вечер");p.locator("#avatar-profile-load").click()
                p.locator("#avatar-tab-effects").click();expect(p.locator("#avatar-glow")).to_be_checked()
                if os.getenv("EFFECTS_SCREENSHOT"):p.screenshot(path=os.environ["EFFECTS_SCREENSHOT"],full_page=True)
                p.locator("#avatar-tab-behavior").click();p.locator("#avatar-locked").uncheck()
                p.once("dialog",lambda d:d.accept());p.locator("#avatar-profile-delete").click()
                expect(p.locator("#avatar-profile-select option")).to_have_count(1)
                expect(p.locator("#avatar-save-state")).to_have_text("Сохранено локально")
                p.locator("#avatar-dialog [data-close='avatar-dialog']").last.click()
                if os.getenv("SCREENSHOT"):p.screenshot(path=os.environ["SCREENSHOT"],full_page=True)
                p.locator("#new-note").click();p.locator("#note-title").fill("Локальная заметка");p.locator("#note-body").fill("Проверка памяти");p.get_by_role("button",name="Сохранить",exact=True).click()
                expect(p.locator("#noteCount")).to_have_text("1")
                p.locator("#search").fill("Проверка");expect(p.locator(".note-card")).to_have_count(1)
                p.locator("#search").fill("ничего");expect(p.locator(".note-card")).to_have_count(0)
                p.locator("#search").fill("");p.locator("#open-chat").click();expect(p.locator("#chat-panel")).to_be_visible();p.locator("#draft").fill("Черновик");p.wait_for_function("()=>fetch('/api/state',{headers:{'X-Tenreisia':document.querySelector('meta[name=tenreisia-token]').content}}).then(r=>r.json()).then(d=>d.draft==='Черновик')")
                p.locator("#portrait-close").click();expect(p.locator("#chat-panel")).to_be_hidden();p.locator("#open-chat").click();expect(p.locator("#draft")).to_have_value("Черновик")
                p.reload();expect(p.locator("#chat-panel")).to_be_hidden();p.locator("#open-chat").click();expect(p.locator("#draft")).to_have_value("Черновик")
                p.locator("#chat-settings").click();p.locator("#api-key").fill("synthetic-key");p.locator("#connect").click();expect(p.locator("#model-status")).to_have_text("Cloud.ru подключён")
                p.locator("#model").select_option("test-model");expect(p.locator("#cloud-status")).to_have_attribute("aria-label","Модель выбрана");p.locator("#cloud-dialog [data-close='cloud-dialog']").last.click();p.locator("#draft").fill("Привет");p.locator("#send").click()
                expect(p.locator("#preview-dialog")).to_have_count(0)
                expect(p.locator("#portrait-close")).to_have_class("avatar ai-working");expect(p.locator(".message.assistant")).to_contain_text("Готова помочь")
                if os.getenv("OPEN_SCREENSHOT"):p.screenshot(path=os.environ["OPEN_SCREENSHOT"],full_page=True)
                p.reload();p.locator("#open-chat").click();expect(p.locator(".message.assistant")).to_contain_text("Готова помочь")
                expect(p.locator(".message.assistant strong")).to_have_text("Готова помочь.")
                expect(p.locator(".message-heading")).to_have_text("Вечер во дворце")
                expect(p.locator(".message-list li")).to_have_count(2)
                expect(p.locator(".message-quote")).to_have_text("Прямой разговор")
                expect(p.locator(".message.assistant iframe")).to_have_count(0)
                expect(p.locator(".message.assistant")).to_contain_text("<iframe src=x></iframe>")
                p.locator("#close-chat").click()
                for width in (390,320,1440):
                    p.set_viewport_size({"width":width,"height":900})
                    assert p.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),width
                    p.locator("#open-chat").click(button="right")
                    for tab in ("look","effects","behavior"):
                        p.locator("#avatar-tab-"+tab).click()
                        assert p.locator("#avatar-dialog").evaluate("e=>e.scrollWidth<=e.clientWidth+1"),(width,tab)
                    p.keyboard.press("Escape");expect(p.locator("#avatar-dialog")).to_be_hidden()
                    if width==390 and os.getenv("MOBILE_SCREENSHOT"):p.screenshot(path=os.environ["MOBILE_SCREENSHOT"],full_page=True)
                    p.locator("#open-chat").click();expect(p.locator("#chat-panel")).to_be_visible()
                    assert p.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),width
                    assert p.locator("#chat-panel").evaluate("e=>e.matches(':modal')")
                    rect=p.locator("#chat-panel").bounding_box()
                    assert abs(rect["x"]+rect["width"]/2-width/2)<3
                    p.keyboard.press("Escape");expect(p.locator("#chat-panel")).to_be_hidden()
                    p.wait_for_function("()=>!document.body.classList.contains('chat-open')")
                # Real touch pointer events: motion must not open the chat.
                mobile=browser.new_context(viewport={"width":390,"height":844},has_touch=True,is_mobile=True)
                m=mobile.new_page();m.goto(url);expect(m.locator("#open-chat")).to_be_visible()
                r=m.locator("#open-chat").bounding_box()
                cdp=mobile.new_cdp_session(m)
                x,y=r["x"]+r["width"]/2,r["y"]+r["height"]/2
                cdp.send("Input.dispatchTouchEvent",{"type":"touchStart","touchPoints":[{"x":x,"y":y}]})
                cdp.send("Input.dispatchTouchEvent",{"type":"touchMove","touchPoints":[{"x":310,"y":690}]})
                cdp.send("Input.dispatchTouchEvent",{"type":"touchEnd","touchPoints":[]})
                expect(m.locator("#chat-panel")).to_be_hidden()
                m.wait_for_function("()=>document.getElementById('empress-panel').getBoundingClientRect().top>300")
                m.locator("#open-chat").tap();expect(m.locator("#chat-panel")).to_be_visible()
                m.locator("#close-chat").tap();expect(m.locator("#chat-panel")).to_be_hidden();expect(m.locator("#open-chat")).to_be_visible()
                r=m.locator("#open-chat").bounding_box()
                cdp.send("Input.dispatchTouchEvent",{"type":"touchStart","touchPoints":[{"x":r["x"]+r["width"]/2,"y":r["y"]+r["height"]/2}]})
                m.wait_for_timeout(650)
                expect(m.locator("#avatar-dialog")).to_be_visible()
                cdp.send("Input.dispatchTouchEvent",{"type":"touchEnd","touchPoints":[]})
                expect(m.locator("#chat-panel")).to_be_hidden()
                m.locator("#avatar-dialog [data-close='avatar-dialog']").last.tap()
                expect(m.locator("#avatar-dialog")).to_be_hidden()
                mobile.close()
                p.locator(".note-card").click();p.once("dialog",lambda d:d.accept());p.locator("#delete-note").click();expect(p.locator("#noteCount")).to_have_text("0")
                # Simulate the Windows companion control without launching a native app.
                class FakeDesktop:
                    active=False
                    def status(self):return {"supported":True,"active":self.active}
                    def show(self,port):self.active=True;return self.status()
                    def hide(self):self.active=False;return self.status()
                app.desktop=FakeDesktop()
                p.reload();p.locator("#open-chat").click(button="right");p.locator("#avatar-tab-behavior").click();expect(p.locator("#desktop-launch")).to_be_visible()
                p.locator("#desktop-launch").click();expect(p.locator("#empress-panel")).to_be_hidden()
                expect(p.locator("#return-avatar")).to_be_visible()
                native_tab=browser.new_page(viewport={"width":1440,"height":920})
                native_tab.goto(url+"?chat=1");expect(native_tab.locator("#chat-panel")).to_be_visible()
                native_tab.close();p.locator("#return-avatar").click();expect(p.locator("#avatar-dialog")).to_be_visible();p.locator("#avatar-tab-behavior").click();p.locator("#desktop-return").click();expect(p.locator("#open-chat")).to_be_visible()
                p.locator("#open-chat").focus();p.keyboard.press("Shift+F10");expect(p.locator("#avatar-dialog")).to_be_visible();p.keyboard.press("Escape");expect(p.locator("#avatar-dialog")).to_be_hidden();p.locator("#open-chat").focus();p.keyboard.press("Enter");expect(p.locator("#chat-panel")).to_be_visible()
                p.keyboard.press("Escape");expect(p.locator("#chat-panel")).to_be_hidden()
                for width,height,dpr in ((2560,1440,1.5),(3840,2160,2)):
                    hd=browser.new_context(viewport={"width":width,"height":height},device_scale_factor=dpr)
                    q=hd.new_page();q.goto(url);expect(q.locator("#open-chat")).to_be_visible()
                    q.locator("#open-chat").click(button="right");q.locator("#avatar-tab-look").click()
                    q.locator("#avatar-size-range").fill("9")
                    q.locator("#avatar-quality").select_option("hd")
                    expect(q.locator("#avatar-save-state")).to_have_text("Сохранено локально")
                    expect(q.locator("#open-chat .portrait-main")).to_have_js_property("naturalWidth",1254)
                    assert q.locator("#empress-panel").bounding_box()["width"]==440
                    rect=q.locator("#avatar-dialog").bounding_box()
                    assert abs(rect["x"]+rect["width"]/2-width/2)<3
                    hd.close()
                browser.close()
        finally:srv.shutdown();t.join()
print("Browser checks passed: CRUD, search, draft, mock Cloud.ru, responsive layout.")
