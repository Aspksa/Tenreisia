"""Browser integration: push before terminal answer, recovery, local seal, diagnostics."""
import os,sys,tempfile,threading,urllib.error,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
from playwright.sync_api import sync_playwright,expect
calls=[];release=threading.Event();fault=[None]
def provider(key,path,body=None):
    calls.append(path)
    if fault[0]:raise fault[0]
    return {"data":[{"id":"test-model"}]}
def stream(key,body):
    calls.append("generate")
    yield "Первый текст"
    release.wait(10)
    yield " — конец"
with tempfile.TemporaryDirectory() as temp:
    app=server.App(Path(temp)/"db.sqlite3",provider,stream)
    app.connect("test-key");app.select_model({"model":"test-model"})
    with server.ThreadingHTTPServer(("127.0.0.1",0),server.make_handler(app)) as srv:
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or None,headless=True,args=["--no-sandbox"])
                p=browser.new_page(viewport={"width":1440,"height":920})
                requests=[]
                p.on("request",lambda req:requests.append(req.url))
                p.goto(f"http://127.0.0.1:{srv.server_port}/?chat=1")
                expect(p.locator("#chat-panel")).to_be_visible()
                p.locator("#chat-settings").click()
                p.locator(".cloud-diagnostic summary").click()
                p.locator("#cloud-check").click()
                expect(p.locator("#cloud-diagnostic-status")).to_contain_text("Каталог моделей доступен")
                fault[0]=urllib.error.HTTPError("https://example.invalid",429,"PRIVATE BODY",None,None)
                p.locator("#cloud-check").click()
                expect(p.locator("#cloud-diagnostic-status")).to_contain_text("429")
                assert "PRIVATE BODY" not in p.locator("#cloud-diagnostic-status").inner_text()
                fault[0]=None
                p.screenshot(path="/tmp/ten13-diagnostic.png")
                p.locator("#cloud-dialog [data-close='cloud-dialog']").last.click()
                p.locator("#draft").fill("Проверка потока");p.locator("#send").click()
                expect(p.locator(".live-answer")).to_contain_text("Первый текст")
                assert any("/api/chat-events?" in x for x in requests)
                assert not any("/api/request-status" in x for x in requests),requests
                assert calls.count("generate")==1 and not release.is_set()
                saved=p.evaluate("()=>localStorage.getItem('tenreisia.active-request.v1')")
                assert saved
                p.reload();expect(p.locator(".live-answer")).to_contain_text("Первый текст")
                assert calls.count("generate")==1
                release.set();expect(p.locator(".message.assistant").last).to_contain_text("конец")
                expect(p.locator(".live-exchange")).to_have_count(0)
                assert not p.evaluate("()=>localStorage.getItem('tenreisia.active-request.v1')")
                # A POST which never arrives must be sealed before another manual send.
                p.route("**/api/start-stream",lambda route:route.abort("failed"),times=1)
                p.locator("#draft").fill("Не принятый запрос");p.locator("#send").click()
                p.wait_for_function("()=>!!localStorage.getItem('tenreisia.active-request.v1')")
                missing=p.evaluate("()=>localStorage.getItem('tenreisia.active-request.v1')")
                p.reload()
                expect(p.locator("#chat-warning")).to_contain_text("Поздняя отправка заблокирована",timeout=12000)
                assert app.stream_status({"request_id":missing})["state"]=="sealed"
                try:app.start_stream({"request_id":missing,"text":"Не принятый запрос","model":"test-model","send_action":True})
                except server.InputError:pass
                else:raise AssertionError("late POST accepted")
                assert calls.count("generate")==1
                expect(p.locator("#draft")).to_have_value("Не принятый запрос")
                # Fallback to polling uses the same durable ID; it cannot start another generation.
                release.clear()
                p.route("**/api/chat-events?*",lambda route:route.abort("failed"),times=1)
                p.locator("#draft").fill("Проверка резервного канала");p.locator("#send").click()
                expect(p.locator(".live-answer")).to_contain_text("Первый текст")
                assert any("/api/request-status" in x for x in requests)
                assert calls.count("generate")==2
                release.set();expect(p.locator(".live-exchange")).to_have_count(0)
                assert calls.count("generate")==2
                browser.close()
        finally:release.set();srv.shutdown()
print("Cloud browser checks passed: push without polling, reload, diagnostics, sealed delayed POST.")
