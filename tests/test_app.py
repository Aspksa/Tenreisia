import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer
import server

class TestApp(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/"data"/"db.sqlite3"
        self.calls=[]
        self.app=server.App(self.path,self.provider)
    def tearDown(self):
        self.temp.cleanup()
    def provider(self,key,path,body=None):
        self.calls.append((key,path,body))
        if path=="/models": return {"data":[{"id":"test-model"},{"id":"embedding","endpoints":["/embeddings"]}]}
        if body["messages"][-1]["content"]=="fail": raise OSError()
        return {"choices":[{"message":{"content":"Mock reply"}}]}
    def test_empty_real_database(self):
        self.assertEqual(self.app.store.state()["notes"],[])
        self.assertEqual(self.app.store.state()["messages"],[])
        self.assertTrue(self.path.is_file())
    def test_notes_and_restart(self):
        n=self.app.store.save_note({"title":"Первая","body":"Секрет","category":"Знания"})
        self.app.store.save_note({"id":n["id"],"title":"Вторая","body":"Новый","category":"Идеи"})
        self.app.store.savedraft("Черновик")
        another=server.App(self.path,self.provider)
        self.assertEqual(another.store.state()["notes"][0]["title"],"Вторая")
        self.assertEqual(another.store.state()["draft"],"Черновик")
        another.store.delete_note(n["id"])
        self.assertEqual(another.store.state()["notes"],[])
    def test_invalid_category(self):
        with self.assertRaises(server.InputError):
            self.app.store.save_note({"title":"A","category":"bad"})
    def test_no_model_or_consent_no_call(self):
        with self.assertRaises(server.InputError):self.app.preview({"text":"Hi","model":"test-model"})
        self.assertEqual(self.calls,[])
        c=self.app.connect("test-key")
        self.assertEqual(c["models"],[{"id":"test-model"}])
        p=self.app.preview({"text":"Hi","model":"test-model"})
        with self.assertRaises(server.InputError):self.app.send({"request_id":"r","token":p["token"]})
        self.assertEqual(len(self.calls),1)
    def test_preview_exact_no_private_notes_and_duplicate(self):
        self.app.store.save_note({"title":"PRIVATE NOTE","body":"PRIVATE BODY","category":"Личные"})
        self.app.connect("test-key")
        p=self.app.preview({"text":"Hi","model":"test-model"})
        s={"request_id":"r","token":p["token"],"approved":True}
        self.assertEqual(self.app.send(s)["state"],"done")
        self.assertEqual(self.app.send(s)["state"],"done")
        self.assertEqual(len(self.calls),2)
        self.assertEqual(self.calls[-1][2]["messages"],p["messages"])
        self.assertNotIn("PRIVATE",json.dumps(self.calls[-1][2]))
        self.assertEqual(len(self.app.store.state()["messages"]),2)
        self.assertNotIn(b"test-key",self.path.read_bytes())
        replay=server.App(self.path,self.provider)
        self.assertFalse(replay.cloud_state()["connected"])
        self.assertEqual(replay.send(s)["state"],"done")
    def test_unknown_not_retried(self):
        self.app.connect("key")
        p=self.app.preview({"text":"fail","model":"test-model"})
        s={"request_id":"r","token":p["token"],"approved":True}
        self.assertEqual(self.app.send(s)["state"],"unknown")
        self.assertEqual(self.app.send(s)["state"],"unknown")
        self.assertEqual(len(self.calls),2)
        self.assertEqual(self.app.store.state()["uncertain"],1)
    def test_direct_send_explicit_and_no_private_data(self):
        self.app.store.save_note({"title":"PRIVATE NOTE","body":"PRIVATE BODY","category":"Личные"})
        data={"request_id":"direct","text":"Hi","model":"test-model","send_action":True}
        with self.assertRaises(server.InputError):self.app.send_direct(data)
        self.assertEqual(self.calls,[])
        self.app.connect("test-key")
        with self.assertRaises(server.InputError):self.app.send_direct({**data,"send_action":False})
        with self.assertRaises(server.InputError):self.app.send_direct({**data,"model":"embedding"})
        self.assertEqual(len(self.calls),1)
        self.app.select_model({"model":"test-model"})
        with self.app.store.db() as c:
            c.execute("INSERT INTO messages(role,content,model,created) VALUES('assistant','OTHER MODEL HISTORY','other',?)",(server.now(),))
        expected=self.app.store.preview("test-model","Hi")
        self.assertEqual(self.app.send_direct(data)["state"],"done")
        self.assertEqual(self.app.send_direct(data)["state"],"done")
        self.assertEqual(len(self.calls),2)
        self.assertEqual(self.calls[-1][2]["messages"],expected)
        self.assertNotIn("PRIVATE",json.dumps(self.calls[-1][2]))
        self.assertNotIn("OTHER MODEL HISTORY",json.dumps(self.calls[-1][2]))
        self.assertNotIn(b"test-key",self.path.read_bytes())
        replay=server.App(self.path,self.provider)
        self.assertFalse(replay.cloud_state()["connected"])
        self.assertEqual(replay.cloud_state()["selected_model"],"")
        self.assertEqual(replay.send_direct(data)["state"],"done")
        self.assertEqual(replay.connect("new-key")["selected_model"],"test-model")
        with self.assertRaises(server.InputError):replay.select_model({"model":"unlisted"})
        self.assertEqual(replay.cloud_state()["selected_model"],"test-model")

    def test_direct_unknown_and_concurrent_duplicate(self):
        self.app.connect("key")
        data={"request_id":"unknown-direct","text":"fail","model":"test-model","send_action":True}
        self.assertEqual(self.app.send_direct(data)["state"],"unknown")
        self.assertEqual(self.app.send_direct(data)["state"],"unknown")
        self.assertEqual(len(self.calls),2)
        ready=threading.Event();release=threading.Event();calls=[]
        def slow(key,path,body):
            calls.append(body);ready.set();release.wait(3)
            return {"choices":[{"message":{"content":"Only once"}}]}
        self.app.provider=slow
        data={**data,"request_id":"parallel","text":"hello"}
        results=[]
        worker=threading.Thread(target=lambda:results.append(self.app.send_direct(data)))
        worker.start()
        try:
            self.assertTrue(ready.wait(3))
            self.assertEqual(self.app.send_direct(data)["state"],"pending")
        finally:release.set();worker.join(5)
        self.assertEqual(results[0]["state"],"done")
        self.assertEqual(len(calls),1)

    def test_chat_geometry_persist_and_validate(self):
        store=self.app.store
        self.assertEqual(store.state()["chat_geometry"],server.DEFAULT_CHAT_GEOMETRY)
        value={"width":700,"height":520,"x":.2,"y":.8}
        self.assertEqual(store.save_chat_geometry(value),value)
        self.assertEqual(server.Store(self.path).state()["chat_geometry"],value)
        for bad in ({**value,"width":0},{**value,"height":99999},{**value,"x":True},{**value,"y":-1},{"reset":1}):
            with self.assertRaises(server.InputError):store.save_chat_geometry(bad)
        self.assertEqual(store.state()["chat_geometry"],value)
        self.assertEqual(store.save_chat_geometry({"reset":True}),server.DEFAULT_CHAT_GEOMETRY)

    def test_lock(self):
        path=Path(self.temp.name)/"instance.lock"
        with server.process_lock(path):
            with self.assertRaises(RuntimeError):
                with server.process_lock(path):pass
        with server.process_lock(path):pass
    def test_http_and_token(self):
        with ThreadingHTTPServer(("127.0.0.1",0),server.make_handler(self.app)) as srv:
            t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
            base="http://127.0.0.1:"+str(srv.server_port)
            try:
                html=urllib.request.urlopen(base+"/").read().decode()
                self.assertIn(self.app.token,html)
                with self.assertRaises(urllib.error.HTTPError) as err:
                    urllib.request.urlopen(base+"/api/state")
                self.assertEqual(err.exception.code,403)
                req=urllib.request.Request(base+"/api/state",headers={"X-Tenreisia":self.app.token})
                self.assertEqual(json.load(urllib.request.urlopen(req))["notes"],[])
                req=urllib.request.Request(base+"/api/state",headers={"X-Tenreisia":self.app.token,"Origin":"http://evil.example"})
                with self.assertRaises(urllib.error.HTTPError) as err:urllib.request.urlopen(req)
                self.assertEqual(err.exception.code,403)
            finally:srv.shutdown();t.join()

if __name__=="__main__":unittest.main()
