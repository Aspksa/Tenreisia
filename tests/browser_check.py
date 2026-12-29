"""Optional browser test; requires playwright and Chromium executable."""
import os
from pathlib import Path
import tempfile
import threading
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
from playwright.sync_api import sync_playwright,expect
def provider(key,path,body=None):
    if path=="/models":return {"data":[{"id":"test-model"}]}
    assert body["messages"][-1]["content"]=="Привет"
    return {"choices":[{"message":{"content":"Привет. Готова помочь."}}]}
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
                expect(p.locator("#open-chat img")).to_be_visible()
                assert p.locator("#open-chat img").evaluate("img=>img.complete && img.naturalWidth>0")
                if os.getenv("SCREENSHOT"):p.screenshot(path=os.environ["SCREENSHOT"],full_page=True)
                p.locator("#new-note").click();p.locator("#note-title").fill("Локальная заметка");p.locator("#note-body").fill("Проверка памяти");p.get_by_role("button",name="Сохранить",exact=True).click()
                expect(p.locator("#noteCount")).to_have_text("1")
                p.locator("#search").fill("Проверка");expect(p.locator(".note-card")).to_have_count(1)
                p.locator("#search").fill("ничего");expect(p.locator(".note-card")).to_have_count(0)
                p.locator("#search").fill("");p.locator("#open-chat").click();expect(p.locator("#chat-panel")).to_be_visible();p.locator("#draft").fill("Черновик");expect(p.locator("#draft-state")).to_have_text("Сохранено локально")
                p.locator("#portrait-close").click();expect(p.locator("#chat-panel")).to_be_hidden();p.locator("#open-chat").click();expect(p.locator("#draft")).to_have_value("Черновик")
                p.reload();expect(p.locator("#chat-panel")).to_be_hidden();p.locator("#open-chat").click();expect(p.locator("#draft")).to_have_value("Черновик")
                p.locator("#settings").click();p.locator("#api-key").fill("synthetic-key");p.locator("#connect").click();expect(p.locator("#cloud-status")).to_have_text("Cloud.ru подключён")
                p.locator("#model").select_option("test-model");p.locator("#draft").fill("Привет");p.locator("#send").click()
                expect(p.locator("#preview-text")).to_contain_text("Привет")
                assert "Локальная заметка" not in p.locator("#preview-text").inner_text()
                p.locator("#approve").click();expect(p.locator(".message.assistant")).to_contain_text("Готова помочь")
                if os.getenv("OPEN_SCREENSHOT"):p.screenshot(path=os.environ["OPEN_SCREENSHOT"],full_page=True)
                p.reload();p.locator("#open-chat").click();expect(p.locator(".message.assistant")).to_contain_text("Готова помочь");p.locator("#close-chat").click()
                for width in (390,320,1440):
                    p.set_viewport_size({"width":width,"height":900})
                    assert p.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),width
                    if width==390 and os.getenv("MOBILE_SCREENSHOT"):p.screenshot(path=os.environ["MOBILE_SCREENSHOT"],full_page=True)
                    p.locator("#open-chat").click();expect(p.locator("#chat-panel")).to_be_visible()
                    assert p.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),width
                    if width<=670: assert p.locator(".workspace").evaluate("e=>e.inert")
                    p.keyboard.press("Escape");expect(p.locator("#chat-panel")).to_be_hidden()
                    assert not p.locator(".workspace").evaluate("e=>e.inert")
                p.locator(".note-card").click();p.once("dialog",lambda d:d.accept());p.locator("#delete-note").click();expect(p.locator("#noteCount")).to_have_text("0")
                browser.close()
        finally:srv.shutdown();t.join()
print("Browser checks passed: CRUD, search, draft, mock Cloud.ru, responsive layout.")
