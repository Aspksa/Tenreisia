import tempfile
import threading
import time
import unittest
from pathlib import Path
import server

class DraftRevisionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/"db.sqlite3"
        self.release=threading.Event()
        self.calls=[]
        def provider(key,route,body=None):return {"data":[{"id":"test-model"}]}
        def stream(key,body):
            self.calls.append(body)
            yield "Начало"
            self.release.wait(5)
            yield "Конец"
        self.app=server.App(self.path,provider,stream)
        self.app.connect("test-key")
        self.app.select_model({"model":"test-model"})

    def tearDown(self):
        self.release.set()
        end=time.monotonic()+3
        while self.app.store.state()["latest_request"] and self.app.store.state()["latest_request"]["state"]=="pending" and time.monotonic()<end:time.sleep(.02)
        self.temp.cleanup()

    def wait_done(self,ident):
        self.release.set()
        end=time.monotonic()+3
        while self.app.store.request_status(ident)["state"]=="pending" and time.monotonic()<end:time.sleep(.02)
        self.assertEqual(self.app.store.request_status(ident)["state"],"done")

    def test_out_of_order_revision_and_migration(self):
        self.assertEqual(self.app.store.state()["draft_revision"],0)
        self.assertTrue(self.app.store.savedraft("новый",200)["accepted"])
        self.assertFalse(self.app.store.savedraft("старый",199)["accepted"])
        self.assertFalse(self.app.store.savedraft("другой",200)["accepted"])
        self.assertTrue(self.app.store.savedraft("новый",200)["accepted"])
        self.assertEqual(self.app.store.state()["draft"],"новый")
        self.assertEqual(server.Store(self.path).state()["draft_revision"],200)
        for value in (True,0,-1,"200",10**18):
            with self.assertRaises(server.InputError):self.app.store.savedraft("bad",value)

    def test_atomic_send_and_late_draft_does_not_resurrect(self):
        data={"request_id":"r","text":"  Привет  ","model":"test-model","send_action":True,"draft_revision":300}
        self.app.store.savedraft("предыдущий",299)
        self.app.start_stream(data)
        self.assertEqual(self.app.store.state()["draft"],"  Привет  ")
        self.assertFalse(self.app.store.savedraft("устаревший",299)["accepted"])
        self.assertEqual(self.app.stream_status(data)["draft_revision"],300)
        self.wait_done("r")
        self.assertEqual(self.app.store.state()["draft"],"")
        self.assertEqual(self.app.store.state()["draft_revision"],301)
        self.assertFalse(self.app.store.savedraft("  Привет  ",300)["accepted"])
        self.assertEqual(self.app.store.state()["draft"],"")
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.app.start_stream(data)["state"],"done")
        self.assertEqual(len(self.calls),1)

    def test_same_text_newer_edit_survives_response(self):
        data={"request_id":"r2","text":"Привет","model":"test-model","send_action":True,"draft_revision":300}
        self.app.start_stream(data)
        self.app.store.savedraft("Привет",400)
        self.wait_done("r2")
        self.assertEqual(self.app.store.state()["draft"],"Привет")
        self.assertEqual(self.app.store.state()["draft_revision"],400)
