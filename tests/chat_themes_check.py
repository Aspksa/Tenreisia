"""Visual settings and reading-mode checks, with synthetic local scene."""
import os
from pathlib import Path
import tempfile
import threading
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
from playwright.sync_api import sync_playwright,expect
themes=("graphite","gold","night","scarlet","jade","porcelain","sapphire","amethyst","obsidian")
def provider(key,path,body=None):
    assert path=="/models"
    return {"data":[{"id":"test-model"}]}
def contrast(page,sel,background):
    return page.locator(sel).evaluate(r"""(e,bg)=>{const a=getComputedStyle(e).color,z=getComputedStyle(document.querySelector(bg)).backgroundColor;const lum=s=>{let v=s.match(/[\d.]+/g).slice(0,3).map(Number).map(n=>n/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4);return v[0]*.2126+v[1]*.7152+v[2]*.0722;};const x=lum(a),y=lum(z);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05);}""",background)
with tempfile.TemporaryDirectory() as temp:
    app=server.App(Path(temp)/"db.sqlite3",provider)
    app.connect("synthetic-key");app.select_model({"model":"test-model"})
    with app.store.db() as c:
        for i in range(6):
            c.execute("INSERT INTO messages(role,content,model,created) VALUES(?,?,?,?)",("assistant","Предыдущая запись. "+"Текст для проверки чтения. "*12,"test-model",server.now()))
        for role,content in [
          ("user","Тэнрейсия, представим вечер во дворце."),
          ("assistant","### Сцена 1. Вечер у окна\n\n*Императрица отложила книгу. За стеклом зажглись первые фонари.*\n\nМысль: наконец-то тишина.\n\n— Хозяин, расскажи, что задумал.\n\n***\n\n*Она улыбнулась и вернулась к столу.*")]:
            c.execute("INSERT INTO messages(role,content,model,created) VALUES(?,?,?,?)",(role,content,"test-model",server.now()))
    with server.ThreadingHTTPServer(("127.0.0.1",0),server.make_handler(app)) as srv:
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        try:
            url=f"http://127.0.0.1:{srv.server_port}"
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or None,headless=True,args=["--no-sandbox"])
                p=browser.new_page(viewport={"width":1440,"height":920},reduced_motion="reduce");p.goto(url+"?chat=1")
                chat=p.locator("#chat-panel");expect(chat).to_be_visible();expect(p.locator(".scene-heading")).to_have_text("Сцена 1. Вечер у окна")
                expect(p.locator(".scene-thought")).to_have_text("Мысль: наконец-то тишина.")
                expect(p.locator(".scene-dialogue")).to_have_text("— Хозяин, расскажи, что задумал.")
                expect(p.locator(".scene-divider")).to_have_count(1)
                colors=set()
                for theme in themes:
                    p.locator("#chat-settings").click();p.locator("#settings-tab-look").click()
                    p.locator("#chat-theme").select_option(theme)
                    expect(chat).to_have_attribute("data-theme",theme)
                    expect(p.locator("#chat-preview")).to_have_attribute("data-theme",theme)
                    assert p.locator("#chat-preview").evaluate("e=>getComputedStyle(e).getPropertyValue('--chat-bg').trim()")==chat.evaluate("e=>getComputedStyle(e).getPropertyValue('--chat-bg').trim()")
                    expect(p.locator("#chat-style-status")).to_have_text("Сохранено локально")
                    colors.add(chat.evaluate("e=>getComputedStyle(e).getPropertyValue('--chat-bg').trim()"))
                    if theme=="scarlet" and os.getenv("THEME_PANEL"):p.screenshot(path=os.environ["THEME_PANEL"],full_page=True,animations="disabled")
                    p.locator("#cloud-dialog [data-close='cloud-dialog']").last.click()
                    ratio=contrast(p,".scene-dialogue",".chat-stage")
                    assert ratio>=4.5,(theme,ratio)
                    accent=contrast(p,".scene-heading",".chat-stage")
                    assert accent>=4.5,(theme,accent)
                    p.locator("#messages").evaluate("e=>e.scrollTop=e.scrollHeight")
                    if os.getenv("THEMES_OUT"):p.screenshot(path=str(Path(os.environ["THEMES_OUT"])/f"tenreisia11-{theme}.png"),full_page=True,animations="disabled")
                assert len(colors)==9,colors
                p.locator("#chat-settings").click();p.locator("#settings-tab-look").click()
                p.locator("#chat-theme").select_option("scarlet");p.locator("#chat-font-family").select_option("book");p.locator("#chat-scene-font").select_option("system")
                p.locator("#chat-glow").uncheck()
                p.locator(".chat-style-profiles summary").click();p.locator("#chat-profile-name").fill("Алый вечер");p.locator("#chat-profile-save").click()
                expect(p.locator("#chat-profile")).to_have_value("Алый вечер");expect(p.locator("#chat-style-status")).to_have_text("Сохранено локально")
                p.locator("#chat-theme").select_option("porcelain");p.locator("#chat-font-family").select_option("system")
                p.locator("#chat-profile").select_option("Алый вечер");p.locator("#chat-profile-load").click()
                expect(chat).to_have_attribute("data-theme","scarlet");expect(chat).to_have_attribute("data-font-family","book")
                expect(chat).to_have_attribute("data-scene-font","system");expect(chat).to_have_attribute("data-glow","false")
                assert "Palatino" in p.locator(".message-text").first.evaluate("e=>getComputedStyle(e).fontFamily")
                assert "Segoe UI" in p.locator(".scene-thought").evaluate("e=>getComputedStyle(e).fontFamily")
                p.locator("#chat-cinematic").uncheck();expect(p.locator(".scene-thought")).to_have_count(0)
                p.locator("#chat-cinematic").check();expect(p.locator(".scene-thought")).to_have_count(1)
                expect(p.locator("#chat-style-status")).to_have_text("Сохранено локально")
                p.locator("#settings-tab-window").click();p.locator("#enter-reading").click()
                expect(p.locator("#chat-panel")).to_have_attribute("data-reading","true")
                expect(p.locator(".chat-head")).to_be_hidden();expect(p.locator(".composer")).to_be_hidden();expect(p.locator("#exit-reading")).to_be_visible()
                p.keyboard.press("Escape");expect(chat).to_be_visible();expect(p.locator(".chat-head")).to_be_visible();expect(p.locator(".composer")).to_be_visible()
                p.reload();expect(chat).to_have_attribute("data-theme","scarlet");expect(chat).to_have_attribute("data-font-family","book")
                p.locator("#chat-settings").click();p.locator("#settings-tab-look").click();p.locator(".chat-style-profiles summary").click();expect(p.locator("#chat-profile option")).to_have_count(2)
                p.locator("#chat-profile").select_option("Алый вечер")
                p.once("dialog",lambda d:d.accept());p.locator("#chat-profile-delete").click();expect(p.locator("#chat-profile option")).to_have_count(1)
                p.locator("#cloud-dialog [data-close='cloud-dialog']").last.click()
                p.set_viewport_size({"width":320,"height":650});p.locator("#chat-settings").click();p.locator("#settings-tab-look").click()
                assert p.locator("#cloud-dialog").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                p.emulate_media(reduced_motion="no-preference");origin=p.evaluate("performance.timeOrigin");p.locator("#chat-theme").select_option("porcelain");assert p.evaluate("performance.timeOrigin")==origin;p.locator("#cloud-dialog [data-close='cloud-dialog']").last.click()
                assert chat.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                browser.close()
        finally:srv.shutdown();t.join()
print("Themes checks passed: nine palettes & contrast, live preview, profiles, fonts, scene markers, reading mode and mobile.")
