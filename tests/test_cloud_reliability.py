import http.client
import json
import socket
import ssl
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path
import cloud_diagnostics as diag
import server

class CloudReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/"db.sqlite3"
        self.calls=[]
        self.release=threading.Event()
        self.fail=None
        def provider(key,route,body=None):
            self.calls.append(route)
            if self.fail:raise self.fail
            return {"data":[{"id":"test-model"}]}
        def stream(key,body):
            self.calls.append("generate")
            yield "Первая часть"
            self.release.wait(5)
            if self.fail:raise self.fail
            yield " и конец."
        self.app=server.App(self.path,provider,stream)
        self.app.connect("secret-key")
        self.app.select_model({"model":"test-model"})
        self.server=server.ThreadingHTTPServer(("127.0.0.1",0),server.make_handler(self.app))
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()

    def tearDown(self):
        self.release.set()
        self.server.shutdown();self.server.server_close()
        self.thread.join(2)
        self.temp.cleanup()

    def test_push_auth_and_recovery(self):
        data={"request_id":"r","text":"Привет","model":"test-model","send_action":True}
        other=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=2)
        other.request("GET","/api/chat-events?request_id=r")
        self.assertEqual(other.getresponse().status,403);other.close()
        self.app.start_stream(data)
        conn=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=3)
        conn.request("GET","/api/chat-events?request_id=r",headers={"X-Tenreisia":self.app.token})
        res=conn.getresponse();self.assertEqual(res.status,200)
        try:
            latest=json.loads(res.readline())
            if not latest["answer"]:latest=json.loads(res.readline())
            self.assertEqual(latest["answer"],"Первая часть")
            self.assertEqual(latest["state"],"pending")
            with self.assertRaises(server.InputError):self.app.start_stream({**data,"text":"Другое"})
            self.assertEqual(self.app.start_stream(data)["state"],"pending")
            self.release.set()
            while latest.get("state")!="done":
                latest=json.loads(res.readline())
            self.assertEqual(latest["answer"],"Первая часть и конец.")
            self.assertEqual(self.calls.count("generate"),1)
        finally:conn.close()

    def test_seal_prevents_late_post_across_restart(self):
        data={"request_id":"lost","text":"Привет","model":"test-model","send_action":True}
        self.assertEqual(self.app.seal_missing(data)["state"],"sealed")
        self.assertEqual(self.app.stream_status(data)["state"],"sealed")
        for app in (self.app,server.App(self.path,self.app.provider,self.app.stream_provider)):
            with self.assertRaises(server.InputError):app.start_stream(data)
            with self.assertRaises(server.InputError):app.send_direct(data)
            with self.assertRaises(server.InputError):app.send({"request_id":"lost","approved":True})
        self.assertNotIn("generate",self.calls)

    def test_diagnostic_catalog_only_and_safe_errors(self):
        before=len(self.calls)
        report=self.app.check_cloud()
        self.assertEqual(report["code"],"ok")
        self.assertEqual(self.calls[before:],["/models"])
        for code,expected in [(401,"auth"),(403,"forbidden"),(429,"rate_limit"),(402,"balance"),(404,"model"),(503,"server")]:
            self.fail=urllib.error.HTTPError("https://example.invalid",code,"SECRET BODY",None,None)
            r=self.app.check_cloud()
            self.assertEqual(r["code"],expected)
            self.assertNotIn("SECRET",json.dumps(r))
        self.assertEqual(diag.classify(urllib.error.URLError(socket.gaierror())), "dns")
        self.assertEqual(diag.classify(urllib.error.URLError(ssl.SSLError())), "tls")
        self.assertEqual(diag.classify(TimeoutError()),"timeout")
        self.assertNotIn("secret-key",json.dumps(self.app.cloud_state()))

    def test_failed_generation_diagnostic_survives_restart(self):
        self.app.start_stream({"request_id":"err","text":"Привет","model":"test-model","send_action":True})
        self.fail=urllib.error.HTTPError("https://example.invalid",429,"SECRET BODY",None,None)
        self.release.set()
        end=time.monotonic()+3
        while self.app.stream_status({"request_id":"err"})["state"]=="pending" and time.monotonic()<end:time.sleep(.02)
        r=self.app.stream_status({"request_id":"err"})
        self.assertEqual(r["state"],"unknown")
        self.assertIn("429",r["diagnostic"])
        self.assertNotIn("SECRET",str(r))
        restored=server.App(self.path,self.app.provider,self.app.stream_provider)
        self.assertEqual(restored.stream_status({"request_id":"err"})["diagnostic"],r["diagnostic"])
        self.assertEqual(self.calls.count("generate"),1)
