"""Stress the actual composer with an intentionally delayed local draft writer."""
import os,sys,time,tempfile,threading
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
from playwright.sync_api import sync_playwright,expect
with tempfile.TemporaryDirectory() as tmp:
    writes=[];generation=[];release=threading.Event();block_save=threading.Event()
    def provider(k,p,b=None):return {"data":[{"id":"test-model"}]}
    def stream(k,b):
        generation.append(time.perf_counter())
        yield "Первый текст"
        release.wait(10)
        yield "Ответ"
    app=server.App(Path(tmp)/"db.sqlite3",provider,stream)
    app.connect("key");app.select_model({"model":"test-model"})
    save=app.store.savedraft
    def slow(*args,**kwargs):
        writes.append(time.perf_counter())
        block_save.wait(6)
        return save(*args,**kwargs)
    app.store.savedraft=slow
    with server.ThreadingHTTPServer(("127.0.0.1",0),server.make_handler(app)) as srv:
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or None,headless=True,args=["--no-sandbox"])
                p=browser.new_page(viewport={"width":1440,"height":920})
                p.goto(f"http://127.0.0.1:{srv.server_port}/?chat=1")
                expect(p.locator("#chat-panel")).to_be_visible()
                p.locator("#draft").evaluate("(e)=>{for(let i=0;i<80;i++){e.value+='а';e.dispatchEvent(new Event('input',{bubbles:true}));}}")
                # Let exactly one background save start and remain blocked.
                end=time.monotonic()+3
                while not writes and time.monotonic()<end:time.sleep(.02)
                assert len(writes)==1,writes
                start=time.perf_counter();p.locator("#send").click()
                expect(p.locator(".live-answer")).to_contain_text("Первый текст",timeout=3000)
                assert generation and generation[0]-start<2.5
                assert len(generation)==1 and len(writes)==1
                # A new draft just after send must survive the old autosave and the answer.
                p.locator("#draft").fill("Следующий черновик")
                p.reload()
                expect(p.locator("#draft")).to_have_value("Следующий черновик")
                block_save.set();release.set()
                expect(p.locator(".message.assistant").last).to_contain_text("Ответ")
                expect(p.locator("#draft")).to_have_value("Следующий черновик")
                p.wait_for_function("()=>fetch('/api/state',{headers:{'X-Tenreisia':document.querySelector('meta[name=tenreisia-token]').content}}).then(r=>r.json()).then(d=>d.draft==='Следующий черновик')")
                p.reload();expect(p.locator("#draft")).to_have_value("Следующий черновик")
                assert len(generation)==1
                # Empty composer edits must persist too.
                p.locator("#draft").fill("")
                p.wait_for_function("()=>fetch('/api/state',{headers:{'X-Tenreisia':document.querySelector('meta[name=tenreisia-token]').content}}).then(r=>r.json()).then(d=>d.draft==='')")
                p.reload();expect(p.locator("#draft")).to_have_value("")
                print("Fast input: blocked writer did not delay generation; newer draft survived reload, old save and completion.",flush=True)
                browser.close()
        finally:block_save.set();release.set();srv.shutdown()
