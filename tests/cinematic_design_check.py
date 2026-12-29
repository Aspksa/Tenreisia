"""Visual and behavior test: backgrounds, rich scene semantics, actual resized dialog."""
import os,sys,tempfile,threading
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
from playwright.sync_api import sync_playwright,expect
scene="""### Сцена 1. Вечер в императорском дворце

За высокими окнами сгущались сумерки. Последний луч солнца коснулся золотых переплётов на полке.

*Тэнрейсия отложила книгу, обернулась и мягко улыбнулась.*

**Мысль:** наконец-то тишина.

— Хозяин, расскажи, как прошёл твой день.

***

### Переход: ночной сад

### Сцена — Под звёздами

**Действие:** Она расправила хвосты и вышла на балкон.

— Смотри, сегодня небо особенно ясное.

```
Сцена 99. Не оформлять как сцену.
Мысль: строка кода
```"""
def provider(key,path,body=None):return {"data":[{"id":"test-model"}]}
with tempfile.TemporaryDirectory() as temp:
    app=server.App(Path(temp)/"db.sqlite3",provider)
    app.connect("test-key");app.select_model({"model":"test-model"})
    with app.store.db() as c:
        c.execute("INSERT INTO messages(role,content,model,created) VALUES(?,?,?,?)",("user","Тэнрейсия, представим вечер во дворце.","test-model",server.now()))
        c.execute("INSERT INTO messages(role,content,model,created) VALUES(?,?,?,?)",("assistant",scene,"test-model",server.now()))
    app.store.save_chat_setting("chat_view",{"theme":"gold","background":"palace"},__import__("chat_preferences").view)
    with server.ThreadingHTTPServer(("127.0.0.1",0),server.make_handler(app)) as srv:
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or None,headless=True,args=["--no-sandbox"])
                p=browser.new_page(viewport={"width":1440,"height":920},reduced_motion="reduce")
                p.goto(f"http://127.0.0.1:{srv.server_port}/?chat=1")
                chat=p.locator("#chat-panel")
                expect(chat).to_be_visible()
                expect(p.locator(".scene-heading")).to_have_count(2)
                expect(p.locator(".scene-action")).to_have_count(2)
                expect(p.locator(".scene-thought")).to_have_text("Мысль: наконец-то тишина.")
                expect(p.locator(".scene-divider")).to_have_count(1)
                expect(p.locator(".scene-transition")).to_have_text("Переход: ночной сад")
                expect(p.locator(".message-code")).to_contain_text("Сцена 99.")
                assert p.locator(".chat-stage").evaluate("e=>getComputedStyle(e).backgroundImage").find("chat-palace.svg")>=0
                p.locator("#messages").evaluate("e=>e.scrollTop=0")
                p.screenshot(path="/tmp/ten15-palace.png",animations="disabled")
                p.locator("#chat-settings").click();p.locator("#settings-tab-look").click()
                for background in ("plain","palace","stars","velvet"):
                    p.locator("#chat-background").select_option(background)
                    expect(chat).to_have_attribute("data-background",background)
                    expect(p.locator("#chat-preview")).to_have_attribute("data-background",background)
                    expect(p.locator("#chat-style-status")).to_have_text("Сохранено локально")
                p.locator("#chat-background").select_option("stars")
                p.screenshot(path="/tmp/ten15-settings.png",animations="disabled")
                p.locator(".chat-style-profiles summary").click()
                p.locator("#chat-profile-name").fill("Звёзды");p.locator("#chat-profile-save").click()
                p.locator("#chat-background").select_option("velvet");p.locator("#chat-profile").select_option("Звёзды")
                p.locator("#chat-profile-load").click();expect(chat).to_have_attribute("data-background","stars")
                expect(p.locator("#chat-style-status")).to_have_text("Сохранено локально")
                p.locator("#chat-cinematic").uncheck();expect(p.locator(".scene-heading")).to_have_count(0)
                p.locator("#chat-cinematic").check();expect(p.locator(".scene-heading")).to_have_count(2)
                p.locator("#cloud-dialog [data-close='cloud-dialog']").last.click()
                p.reload();expect(chat).to_have_attribute("data-background","stars")
                p.locator("#messages").evaluate("e=>e.scrollTop=0")
                p.screenshot(path="/tmp/ten15-stars.png",animations="disabled")
                # A narrow movable window on a wide monitor must itself use compact controls.
                p.evaluate("()=>fetch('/api/chat-geometry',{method:'POST',headers:{'X-Tenreisia':document.querySelector('meta[name=tenreisia-token]').content,'Content-Type':'application/json'},body:JSON.stringify({width:390,height:720,x:.5,y:.5})})")
                p.reload();expect(chat).to_be_visible()
                assert 385<chat.bounding_box()["width"]<400
                assert p.locator(".chat-head .avatar").evaluate("e=>e.getBoundingClientRect().width")<=41
                assert chat.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                p.evaluate("()=>fetch('/api/chat-geometry',{method:'POST',headers:{'X-Tenreisia':document.querySelector('meta[name=tenreisia-token]').content,'Content-Type':'application/json'},body:JSON.stringify({width:650,height:340,x:.5,y:.5})})")
                p.reload();expect(chat).to_be_visible()
                assert 335<chat.bounding_box()["height"]<350
                assert p.locator("#draft").evaluate("e=>getComputedStyle(e).maxHeight")=="88px"
                assert p.locator("#messages").bounding_box()["height"]>100
                p.set_viewport_size({"width":320,"height":650})
                assert chat.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                p.locator("#messages").evaluate("e=>e.scrollTop=0")
                p.screenshot(path="/tmp/ten15-mobile.png",animations="disabled")
                p.emulate_media(reduced_motion="no-preference")
                assert p.locator("#open-chat .avatar-figure").evaluate("e=>getComputedStyle(e).animationPlayState")=="paused"
                assert chat.evaluate("e=>getComputedStyle(e,'::backdrop').backdropFilter")=="none"
                p.locator("#chat-settings").click();p.locator("#settings-tab-look").click()
                p.locator("#chat-animate").uncheck()
                expect(chat).to_have_attribute("data-animate","false")
                assert chat.evaluate("e=>getComputedStyle(e).animationName")=="none"
                browser.close()
        finally:srv.shutdown()
print("Cinematic checks passed: four backgrounds, explicit scene markup, profiles, narrow window, mobile and static effects.")
