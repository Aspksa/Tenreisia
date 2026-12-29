"""Browser integration: real deltas, lost POST response, reload, reading position and styles."""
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
release=threading.Event()
def provider(key,path,body=None):
    assert path=="/models"
    return {"data":[{"id":"test-model"}]}
def stream(key,body):
    calls.append(body)
    prompt=body["messages"][-1]["content"]
    if prompt=="Проверка обрыва":
        yield "Неполная фраза";raise OSError()
    assert prompt=="Потоковый ответ"
    yield "### Сцена 2. Золотой свет\n\n"
    yield "*Тэнрейсия подошла к окну.*\n\n"
    release.wait(10)
    yield "— Хозяин, вечер только начинается."
def snapshot(page):
    return page.evaluate("()=>fetch('/api/state',{headers:{'X-Tenreisia':document.querySelector('meta[name=tenreisia-token]').content}}).then(r=>r.json())")
def anchor(page):
    return page.locator("#messages").evaluate(r"""e=>{const t=e.getBoundingClientRect().top;const n=[...e.querySelectorAll('.message[data-message-id]')].find(n=>/^\d+$/.test(n.dataset.messageId)&&n.getBoundingClientRect().bottom>t);return n?{id:n.dataset.messageId,offset:Math.round(n.getBoundingClientRect().top-t)}:null}""")
with tempfile.TemporaryDirectory() as temp:
    app=server.App(Path(temp)/"db.sqlite3",provider,stream)
    app.connect("synthetic-key");app.select_model({"model":"test-model"})
    with app.store.db() as c:
        for i in range(18):
            role="user" if i%2==0 else "assistant"
            content=f"Сообщение {i}. "+"Текст для проверки места чтения. "*12
            c.execute("INSERT INTO messages(role,content,model,created) VALUES(?,?,?,?)",(role,content,"test-model",server.now()))
    with server.ThreadingHTTPServer(("127.0.0.1",0),server.make_handler(app)) as srv:
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        try:
            url=f"http://127.0.0.1:{srv.server_port}"
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or None,headless=True,args=["--no-sandbox"])
                p=browser.new_page(viewport={"width":1440,"height":920},reduced_motion="reduce");p.goto(url+"?chat=1")
                expect(p.locator("#chat-panel")).to_be_visible();expect(p.locator(".message")).to_have_count(18)
                chat=p.locator("#chat-panel")
                p.locator("#chat-settings").click();p.locator("#settings-tab-look").click();p.locator("#chat-theme").select_option("night")
                p.locator("#chat-font").select_option("large");p.locator("#chat-line-width").select_option("wide")
                expect(chat).to_have_attribute("data-theme","night");expect(chat).to_have_attribute("data-font","large");expect(chat).to_have_attribute("data-width","wide")
                assert p.locator(".message-text").first.evaluate("e=>getComputedStyle(e).fontSize")=="19px"
                if os.getenv("THEME_SETTINGS"):p.screenshot(path=os.environ["THEME_SETTINGS"],full_page=True,animations="disabled")
                p.locator("#cloud-dialog [data-close='cloud-dialog']").last.click()
                p.locator("#chat-fullscreen").click();expect(chat).to_have_attribute("data-fullscreen","true")
                r=chat.bounding_box();assert r["width"]==1440 and r["height"]==920,r
                p.locator("#chat-fullscreen").click();expect(chat).to_have_attribute("data-fullscreen","false")
                r=chat.bounding_box();assert r["width"]==866,r
                p.locator("#messages").evaluate("e=>e.scrollTop=650")
                expect(p.locator("#chat-latest")).to_be_visible()
                p.wait_for_function("()=>fetch('/api/state',{headers:{'X-Tenreisia':document.querySelector('meta[name=tenreisia-token]').content}}).then(r=>r.json()).then(d=>!d.chat_reading.bottom&&d.chat_reading.message_id>0)")
                before=anchor(p);assert before
                p.reload();expect(chat).to_be_visible();expect(chat).to_have_attribute("data-theme","night")
                expect(chat).to_have_attribute("data-font","large")
                after=anchor(p);assert before["id"]==after["id"] and abs(before["offset"]-after["offset"])<5,(before,after)
                # Deliver the start request, but intentionally lose its HTTP response.
                def lose_response(route):
                    response=route.fetch();assert response.ok;route.abort("failed")
                p.route("**/api/start-stream",lose_response,times=1)
                p.locator("#draft").fill("Потоковый ответ");p.locator("#send").click()
                expect(p.locator(".live-answer")).to_contain_text("Сцена 2")
                expect(p.locator("#send")).to_be_disabled()
                assert len(calls)==1
                assert calls[0]["stream"] is True
                p.locator("#chat-latest").click();expect(p.locator(".live-answer")).to_contain_text("Тэнрейсия подошла")
                # Reload before model finishes: partial output is restored from SQLite.
                p.reload();expect(chat).to_be_visible();expect(p.locator(".live-answer")).to_contain_text("Тэнрейсия подошла")
                assert len(calls)==1
                release.set();expect(p.locator(".live-answer")).to_have_count(0)
                expect(p.locator(".message.assistant").last).to_contain_text("вечер только начинается")
                expect(p.locator(".scene-heading").last).to_have_text("Сцена 2. Золотой свет")
                expect(p.locator(".scene-action").last).to_contain_text("Тэнрейсия подошла")
                expect(p.locator(".scene-dialogue").last).to_contain_text("Хозяин")
                p.locator("#chat-latest").click() if p.locator("#chat-latest").is_visible() else None
                if os.getenv("THEME_CHAT"):p.screenshot(path=os.environ["THEME_CHAT"],full_page=True,animations="disabled")
                p.locator("#cloud-dialog").evaluate("e=>e.open") # no model confirmation dialog
                p.locator("#draft").fill("Проверка обрыва");p.locator("#send").click()
                expect(p.locator(".partial-note")).to_contain_text("результат не подтверждён")
                assert len(calls)==2 and len(snapshot(p)["messages"])==20
                p.reload();expect(p.locator(".partial-note")).to_be_visible();expect(p.locator(".live-answer")).to_contain_text("Неполная фраза")
                assert len(calls)==2
                browser.close()
        finally:release.set();srv.shutdown();t.join()
print("Stream UI checks passed: lost response, partial reload, no duplicate, reading anchor, visual settings, fullscreen and interruption.")
