"""Visual and functional chat checks using a temporary local database and fake provider."""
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
    assert body["messages"][-1]["content"]=="Проверка прокрутки"
    time.sleep(.6)
    return {"choices":[{"message":{"content":"Проверка завершена. Новый ответ ниже, прежний текст не сдвинут."}}]}
def seed(app,pairs):
    with app.store.db() as c:
        for role,content in pairs:
            c.execute("INSERT INTO messages(role,content,model,created) VALUES(?,?,?,?)",(role,content,"test-model",server.now()))
with tempfile.TemporaryDirectory() as temp:
    app=server.App(Path(temp)/"db.sqlite3",provider)
    app.connect("synthetic-key")
    seed(app,[("user","Тэнрейсия, с чего начнём сегодня?"),
      ("assistant","Начнём с самого важного, хозяин.\n\n## Пространство для твоих идей\n\nМожно спокойно разобрать замысел, сохранить полезные знания или продолжить работу над проектом.\n\n- **Собрать мысли** и выделить главное.\n- **Разложить задачу** на понятные шаги.\n- **Оставить записи** в личной библиотеке.\n\n*А пока давай выберем то, что действительно интересно тебе.*"),
      ("user","Давай сделаем всё красиво и без лишнего шума."),
      ("assistant","Согласна. Пусть в центре внимания будет содержание, а всё остальное служит ему.")])
    with server.ThreadingHTTPServer(("127.0.0.1",0),server.make_handler(app)) as srv:
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        try:
            url=f"http://127.0.0.1:{srv.server_port}"
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or None,headless=True,args=["--no-sandbox"])
                ctx=browser.new_context(viewport={"width":1440,"height":920},permissions=["clipboard-read","clipboard-write"])
                p=ctx.new_page();p.goto(url+"?chat=1")
                expect(p.locator("#chat-panel")).to_be_visible();expect(p.locator(".message")).to_have_count(4)
                p.locator("#model").select_option("test-model")
                expect(p.locator(".chat-day")).to_have_count(1)
                expect(p.locator(".message-heading")).to_have_text("Пространство для твоих идей")
                expect(p.locator(".message-list li")).to_have_count(3)
                p.locator("#messages").evaluate("e=>e.scrollTop=0")
                if os.getenv("CHAT_DESKTOP"):p.screenshot(path=os.environ["CHAT_DESKTOP"],full_page=True,animations="disabled")
                p.get_by_role("button",name="Копировать ответ Тэнрейсии").first.click()
                expect(p.get_by_role("button",name="Копировать ответ Тэнрейсии").first).to_have_text("Скопировано")
                assert "Пространство для твоих идей" in p.evaluate("navigator.clipboard.readText()")
                for width,height in ((390,844),(320,640),(844,390)):
                    q=browser.new_page(viewport={"width":width,"height":height});q.goto(url+"?chat=1")
                    expect(q.locator("#chat-panel")).to_be_visible()
                    expect(q.locator(".message")).to_have_count(4)
                    assert q.locator("#chat-panel").evaluate("e=>e.scrollWidth<=e.clientWidth+1"),width
                    assert q.locator("#messages").evaluate("e=>e.clientHeight>45"),(width,height)
                    assert q.locator("#send").is_visible()
                    q.locator("#messages").evaluate("e=>e.scrollTop=0")
                    if width==390 and os.getenv("CHAT_MOBILE"):q.screenshot(path=os.environ["CHAT_MOBILE"],full_page=True,animations="disabled")
                    q.close()
                seed(app,[(("user" if i%2==0 else "assistant"),f"Сообщение {i}: "+"Длинный текст для проверки сохранения строки при новом ответе. "*9) for i in range(24)])
                p.reload();expect(p.locator(".message")).to_have_count(28)
                p.locator("#model").select_option("test-model")
                p.locator("#messages").evaluate("e=>e.scrollTop=550")
                expect(p.locator("#chat-latest")).to_be_visible()
                p.locator("#draft").fill("Проверка прокрутки")
                p.locator("#draft").press("Control+Enter")
                expect(p.locator("#preview-dialog")).to_be_visible()
                assert p.locator("#preview-text").inner_text().endswith("Проверка прокрутки")
                scroll_before=p.locator("#messages").evaluate("e=>e.scrollTop")
                p.locator("#approve").click()
                expect(p.locator("#chat-warning")).to_contain_text("готовит ответ")
                expect(p.locator(".message.assistant").last).to_contain_text("Проверка завершена")
                scroll_after=p.locator("#messages").evaluate("e=>e.scrollTop")
                assert abs(scroll_after-scroll_before)<5,(scroll_before,scroll_after)
                expect(p.locator("#chat-latest")).to_be_visible()
                p.locator("#chat-latest").click();expect(p.locator("#chat-latest")).to_be_hidden()
                assert p.locator("#messages").evaluate("e=>e.scrollHeight-e.scrollTop-e.clientHeight<5")
                expect(p.locator("#draft")).to_have_value("")
                p.locator("#messages").evaluate("e=>e.scrollTop=500");expect(p.locator("#chat-latest")).to_be_visible()
                p.locator("#close-chat").click();expect(p.locator("#chat-panel")).to_be_hidden()
                p.locator("#open-chat").click();expect(p.locator("#chat-panel")).to_be_visible()
                assert abs(p.locator("#messages").evaluate("e=>e.scrollTop")-500)<5
                browser.close()
        finally:srv.shutdown();t.join()
print("Chat checks passed: format, copy, mobile sizes, preview, Ctrl+Enter, scroll anchor and reopen.")
