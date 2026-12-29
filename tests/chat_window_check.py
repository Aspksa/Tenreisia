"""Real mouse drags and resize, settings model selection, direct user-initiated send."""
import os
from pathlib import Path
import tempfile
import threading
import time
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
from playwright.sync_api import sync_playwright,expect
calls=[]
def provider(key,path,body=None):
    if path=="/models":return {"data":[{"id":"test-model"},{"id":"other-model"}]}
    calls.append(body);time.sleep(.6)
    return {"choices":[{"message":{"content":"Готово."}}]}
def state(page):
    return page.evaluate("()=>fetch('/api/state',{headers:{'X-Tenreisia':document.querySelector('meta[name=tenreisia-token]').content}}).then(r=>r.json())")
def drag(page,locator,dx,dy):
    box=locator.bounding_box();x=box["x"]+box["width"]*.56;y=box["y"]+box["height"]*.5
    page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+dx,y+dy,steps=10);page.mouse.up()
def same(a,b):
    return all(abs(a[k]-b[k])<3 for k in ("x","y","width","height"))
with tempfile.TemporaryDirectory() as temp:
    app=server.App(Path(temp)/"db.sqlite3",provider)
    with server.ThreadingHTTPServer(("127.0.0.1",0),server.make_handler(app)) as srv:
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        try:
            url=f"http://127.0.0.1:{srv.server_port}"
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or None,headless=True,args=["--no-sandbox"])
                p=browser.new_page(viewport={"width":1440,"height":920},reduced_motion="reduce");p.goto(url+"?chat=1")
                expect(p.locator("#chat-panel")).to_be_visible()
                chat=p.locator("#chat-panel");initial=chat.bounding_box()
                expect(p.locator("#send")).to_be_disabled()
                expect(p.locator("#model")).to_be_hidden()
                drag(p,p.locator("#chat-resize-handle"),-200,-170)
                smaller=chat.bounding_box();assert abs(smaller["width"]-(initial["width"]-200))<3,smaller
                assert abs(smaller["height"]-(initial["height"]-170))<3,smaller
                drag(p,p.locator("#chat-identity"),100,65)
                moved=chat.bounding_box();assert abs(moved["x"]-smaller["x"]-100)<3,moved
                assert abs(moved["y"]-smaller["y"]-65)<3,moved
                drag(p,p.locator("#chat-resize-handle"),100,50)
                enlarged=chat.bounding_box();assert abs(enlarged["width"]-moved["width"]-100)<3,enlarged
                assert abs(enlarged["height"]-moved["height"]-50)<3,enlarged
                p.wait_for_function("()=>fetch('/api/state',{headers:{'X-Tenreisia':document.querySelector('meta[name=tenreisia-token]').content}}).then(r=>r.json()).then(d=>d.chat_geometry.width===766)")
                p.reload();expect(chat).to_be_visible();p.wait_for_timeout(120)
                assert same(enlarged,chat.bounding_box()),(enlarged,chat.bounding_box())
                p.set_viewport_size({"width":390,"height":844});expect(p.locator("#chat-resize-handle")).to_be_hidden()
                mobile=chat.bounding_box();assert mobile["width"]<390 and abs(mobile["x"]+mobile["width"]/2-195)<3
                p.set_viewport_size({"width":1440,"height":920});p.wait_for_timeout(100)
                assert same(enlarged,chat.bounding_box()),(enlarged,chat.bounding_box())
                p.locator("#chat-settings").click();expect(p.locator("#cloud-dialog")).to_be_visible()
                p.locator("#api-key").fill("synthetic-key");p.locator("#connect").click()
                expect(p.locator("#model-status")).to_have_text("Cloud.ru подключён")
                assert not calls
                expect(p.locator("#model")).to_be_visible();p.locator("#model").select_option("other-model")
                p.wait_for_function("()=>fetch('/api/state',{headers:{'X-Tenreisia':document.querySelector('meta[name=tenreisia-token]').content}}).then(r=>r.json()).then(d=>d.cloud.selected_model==='other-model')")
                assert not calls
                if os.getenv("SETTINGS_SCREENSHOT"):p.screenshot(path=os.environ["SETTINGS_SCREENSHOT"],full_page=True,animations="disabled")
                p.locator("#cloud-dialog [data-close='cloud-dialog']").last.click()
                expect(p.locator("#model")).to_be_hidden()
                p.locator("#draft").fill("Прямое сообщение")
                p.locator("#send").click()
                expect(p.locator("#preview-dialog")).to_have_count(0)
                expect(p.locator("#send")).to_be_disabled()
                expect(p.locator(".message.assistant")).to_contain_text("Готово")
                assert len(calls)==1 and calls[0]["model"]=="other-model" and calls[0]["messages"][-1]["content"]=="Прямое сообщение"
                if os.getenv("WINDOW_SCREENSHOT"):p.screenshot(path=os.environ["WINDOW_SCREENSHOT"],full_page=True,animations="disabled")
                p.reload();expect(chat).to_be_visible()
                expect(p.locator("#cloud-status")).to_have_attribute("aria-label","Модель выбрана")
                p.locator("#chat-settings").click();expect(p.locator("#model")).to_have_value("other-model")
                p.locator("#settings-tab-window").click();p.locator("#reset-chat-window").click()
                p.locator("#cloud-dialog [data-close='cloud-dialog']").last.click()
                p.wait_for_function("()=>fetch('/api/state',{headers:{'X-Tenreisia':document.querySelector('meta[name=tenreisia-token]').content}}).then(r=>r.json()).then(d=>d.chat_geometry.width===866)")
                assert same(initial,chat.bounding_box()),(initial,chat.bounding_box())
                assert len(calls)==1
                browser.close()
        finally:srv.shutdown();t.join()
print("Window checks passed: drag, resize, reload, mobile fallback, settings, direct send and reset.")
