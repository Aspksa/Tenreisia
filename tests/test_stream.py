import io
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
import chat_stream
import chat_preferences
import server

def sse(*objects):
    return io.BytesIO(b"".join(("data: "+(obj if isinstance(obj,str) else json.dumps(obj,ensure_ascii=False))+"\n\n").encode() for obj in objects))

class StreamTests(unittest.TestCase):
    def test_sse_text_only_and_terminal(self):
        data=sse({"choices":[]},{"choices":[{"index":0,"delta":{"reasoning_content":"private","content":"Привет, "},"finish_reason":None}]},
                 {"choices":[{"index":0,"delta":{"content":"хозяин"},"finish_reason":"stop"}]})
        self.assertEqual(list(chat_stream.parse_chunks(data)),["Привет, ","хозяин"])
        self.assertEqual(list(chat_stream.parse_chunks(sse({"choices":[{"delta":{"content":"A"}}]},"[DONE]"))),["A"])
        broken=chat_stream.parse_chunks(sse({"choices":[{"delta":{"content":"partial"}}]}))
        self.assertEqual(next(broken),"partial")
        with self.assertRaises(chat_stream.IncompleteStream):next(broken)
        with self.assertRaises(chat_stream.IncompleteStream):list(chat_stream.parse_chunks(sse({"error":{"message":"failed"}})))
        with self.assertRaises(chat_stream.IncompleteStream):list(chat_stream.parse_chunks(sse({"choices":[{"delta":{},"finish_reason":"tool_calls"}]})))

    def test_true_stream_duplicate_and_recovery(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"db.sqlite3";ready=threading.Event();release=threading.Event();calls=[]
            def provider(key,route,body=None):
                self.assertEqual(route,"/models");return {"data":[{"id":"test-model"}]}
            def stream(key,body):
                calls.append(body);yield "Первая ";ready.set();release.wait(5);yield "часть."
            app=server.App(path,provider,stream)
            app.store.save_note({"title":"PRIVATE","body":"PRIVATE BODY","category":"Личные"})
            app.connect("test-key");app.select_model({"model":"test-model"})
            data={"request_id":"r","text":"Привет","model":"test-model","send_action":True}
            with self.assertRaises(server.InputError):app.start_stream({**data,"send_action":False})
            self.assertEqual(app.start_stream(data)["state"],"pending")
            try:
                self.assertTrue(ready.wait(3))
                partial=app.stream_status({"request_id":"r"})
                self.assertEqual(partial["state"],"pending");self.assertEqual(partial["answer"],"Первая ")
                self.assertEqual(app.store.state()["latest_request"]["id"],"r")
                self.assertEqual(app.start_stream(data)["state"],"pending")
                with self.assertRaises(server.InputError):app.start_stream({**data,"request_id":"other"})
                self.assertEqual(len(calls),1)
                self.assertTrue(calls[0]["stream"])
                self.assertNotIn("PRIVATE",str(calls[0]))
            finally:release.set()
            until=time.monotonic()+3
            while app.stream_status({"request_id":"r"})["state"]=="pending" and time.monotonic()<until:time.sleep(.02)
            self.assertEqual(app.stream_status({"request_id":"r"})["answer"],"Первая часть.")
            self.assertEqual(app.store.state()["messages"][-1]["content"],"Первая часть.")
            self.assertEqual(len(app.store.state()["messages"]),2)
            self.assertEqual(app.start_stream(data)["state"],"done")
            self.assertEqual(len(calls),1)
            replay=server.App(path,provider,stream)
            self.assertEqual(replay.stream_status({"request_id":"r"})["state"],"done")
            self.assertEqual(replay.start_stream(data)["state"],"done")
            self.assertEqual(len(calls),1)
            self.assertFalse(replay.cloud_state()["connected"])

    def test_interrupted_stream_and_restart_no_resend(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"db.sqlite3";calls=[]
            def provider(key,route,body=None):return {"data":[{"id":"test-model"}]}
            def stream(key,body):
                calls.append(body);yield "Только часть";raise OSError()
            app=server.App(path,provider,stream);app.connect("key")
            data={"request_id":"unknown","text":"Привет","model":"test-model","send_action":True}
            app.start_stream(data);until=time.monotonic()+3
            while app.stream_status({"request_id":"unknown"})["state"]=="pending" and time.monotonic()<until:time.sleep(.02)
            self.assertEqual(app.stream_status({"request_id":"unknown"})["state"],"unknown")
            self.assertEqual(app.stream_status({"request_id":"unknown"})["answer"],"Только часть")
            self.assertEqual(app.store.state()["messages"],[])
            self.assertEqual(app.start_stream(data)["state"],"unknown")
            with app.store.db() as c:c.execute("INSERT INTO requests VALUES('crash','Q','test-model','pending','saved partial','now')")
            replay=server.App(path,provider,stream)
            self.assertEqual(replay.stream_status({"request_id":"crash"})["state"],"unknown")
            self.assertEqual(replay.stream_status({"request_id":"crash"})["answer"],"saved partial")
            self.assertEqual(len(calls),1)
            self.assertEqual(replay.stream_status({"request_id":"missing"})["state"],"missing")

    def test_view_and_reading_migration(self):
        with tempfile.TemporaryDirectory() as d:
            store=server.Store(Path(d)/"db.sqlite3")
            self.assertEqual(store.state()["chat_view"],chat_preferences.DEFAULT_VIEW)
            self.assertEqual(store.state()["chat_reading"],chat_preferences.DEFAULT_READING)
            view={**chat_preferences.DEFAULT_VIEW,"theme":"night","font":"large","width":"wide","fullscreen":True}
            reading={"bottom":False,"message_id":7,"offset":-23}
            store.save_chat_setting("chat_view",view,chat_preferences.view)
            store.save_chat_setting("chat_reading",reading,chat_preferences.reading)
            store=server.Store(store.path)
            self.assertEqual(store.state()["chat_view"],view)
            self.assertEqual(store.state()["chat_reading"],reading)
            with self.assertRaises(server.InputError):store.save_chat_setting("chat_view",{**view,"theme":"bogus"},chat_preferences.view)
            with self.assertRaises(server.InputError):store.save_chat_setting("chat_reading",{**reading,"message_id":True},chat_preferences.reading)

    def test_new_theme_profiles_and_migration(self):
        old={"theme":"gold","font":"large","width":"wide","cinematic":True,"animate":False,"fullscreen":True}
        restored=chat_preferences.view(old)
        self.assertEqual(restored["theme"],"gold")
        self.assertEqual(restored["fontFamily"],"system")
        self.assertEqual(restored["profiles"],{})
        for theme in chat_preferences.THEMES:
            profile=chat_preferences.style({**restored,"theme":theme,"fontFamily":"book","sceneFont":"system"})
            self.assertEqual(profile["theme"],theme)
            self.assertNotIn("profiles",profile)
        with tempfile.TemporaryDirectory() as d:
            store=server.Store(Path(d)/"db.sqlite3")
            profile=chat_preferences.style({**restored,"theme":"porcelain","fontFamily":"serif","glow":False})
            value={**restored,"profiles":{"Фарфор":profile}}
            store.save_chat_setting("chat_view",value,chat_preferences.view)
            self.assertEqual(server.Store(store.path).state()["chat_view"],value)
            for bad in ({**value,"glow":0},{**value,"fontFamily":"remote"},{**value,"profiles":{"__proto__":profile}},{**value,"profiles":{"bad":{**profile,"sceneFont":"bad"}}},{**value,"profiles":{str(i):profile for i in range(13)}}):
                with self.assertRaises(server.InputError):store.save_chat_setting("chat_view",bad,chat_preferences.view)
            self.assertEqual(store.state()["chat_view"],value)

if __name__=="__main__":unittest.main()
