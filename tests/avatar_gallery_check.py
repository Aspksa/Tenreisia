import os,sys,tempfile,threading
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
from playwright.sync_api import sync_playwright,expect
with tempfile.TemporaryDirectory() as tmp:
    app=server.App(Path(tmp)/"db.sqlite3")
    with server.ThreadingHTTPServer(("127.0.0.1",0),server.make_handler(app)) as srv:
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or None,headless=True,args=["--no-sandbox"])
                p=browser.new_page(viewport={"width":1440,"height":920})
                url=f"http://127.0.0.1:{srv.server_port}"
                p.goto(url);expect(p.locator("#open-chat")).to_be_visible()
                p.locator("#open-chat").click(button="right")
                p.locator("#pose-gallery summary").click()
                expect(p.locator(".pose-card")).to_have_count(11)
                for n in range(1,11):
                    pose=f"pose-{n:02}"
                    p.locator(f'.pose-card[data-pose="{pose}"]').click()
                    expect(p.locator("#open-chat .portrait-main")).to_have_attribute("src",f"/poses/{pose}.png")
                    p.wait_for_function("() => document.querySelector('#open-chat .portrait-main').naturalWidth===1254")
                expect(p.locator(".pose-card[aria-pressed=true]")).to_have_count(1)
                p.locator("#avatar-quality").select_option("balanced")
                expect(p.locator("#open-chat .portrait-main")).to_have_attribute("src","/poses/pose-10-balanced.webp")
                p.wait_for_function("() => document.querySelector('#open-chat .portrait-main').naturalWidth===440")
                expect(p.locator("#avatar-save-state")).to_have_text("Сохранено локально")
                p.reload()
                expect(p.locator("#open-chat .portrait-main")).to_have_attribute("src","/poses/pose-10-balanced.webp")
                p.locator("#open-chat").click()
                expect(p.locator("#portrait-close img")).to_have_attribute("src","/poses/pose-10-balanced.webp")
                expect(p.locator(".welcome-portrait")).to_have_attribute("src","/poses/pose-10-balanced.webp")
                p.locator("#portrait-close").click()
                p.locator("#open-chat").click(button="right")
                p.locator("#pose-gallery summary").click()
                p.screenshot(path="/tmp/ten12-gallery.png")
                p.locator('.pose-card[data-pose=classic]').click()
                expect(p.locator("#open-chat .portrait-main")).to_have_attribute("src","/empress-balanced.webp")
                expect(p.locator("#avatar-save-state")).to_have_text("Сохранено локально")
                p.set_viewport_size({"width":390,"height":844})
                assert p.locator("#avatar-dialog").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                browser.close()
        finally:srv.shutdown()
print("Gallery: eleven poses, HD/balanced, persisted, chat portrait, mobile.")
