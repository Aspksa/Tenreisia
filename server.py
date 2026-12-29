"""Tenreisia local web application. Python 3.10+, no third-party packages."""
import argparse
import contextlib
import datetime
import json
import math
import importlib.util
import subprocess
import sys
import time
import os
from pathlib import Path
import secrets
import sqlite3
import threading
import urllib.error
import urllib.request
import urllib.parse
import cloud_diagnostics as diag
import uuid
import webbrowser
import avatar_preferences
import avatar_catalog
import chat_preferences
import chat_stream
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent
API = "https://foundation-models.api.cloud.ru/v1"
CATEGORIES = ("Знания", "Воспоминания", "Навыки", "Проекты", "Идеи", "Личные")
PERSONA = ("Ты Тэнрейсия, виртуальная помощница с характером гордой, умной, "
           "изящной и находчивой императрицы. Общайся естественно по-русски, "
           "называй собеседника «хозяин» когда уместно. Помогай по существу, "
           "не придумывай факты и честно объясняй ограничения. Образ вымышленный.")

def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")

class InputError(Exception):
    pass

DEFAULT_CHAT_GEOMETRY={"width":866,"height":844,"x":.5,"y":.5}

def validate_chat_geometry(value):
    if not isinstance(value,dict):raise InputError("Неверное положение чата.")
    w,h=value.get("width"),value.get("height")
    if type(w) is not int or type(h) is not int or not 360<=w<=3000 or not 320<=h<=2200:
        raise InputError("Неверный размер чата.")
    xy=validate_position({"x":value.get("x"),"y":value.get("y")})
    return {"width":w,"height":h,**xy}

class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript("""
            CREATE TABLE IF NOT EXISTS notes(
                id TEXT PRIMARY KEY, category TEXT NOT NULL, title TEXT NOT NULL,
                body TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS messages(
                id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL,
                content TEXT NOT NULL, model TEXT NOT NULL, created TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS requests(
                id TEXT PRIMARY KEY, prompt TEXT NOT NULL, model TEXT NOT NULL,
                state TEXT NOT NULL, answer TEXT, created TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sealed_requests(id TEXT PRIMARY KEY, created TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS request_errors(id TEXT PRIMARY KEY, code TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS request_drafts(id TEXT PRIMARY KEY, revision INTEGER NOT NULL);
            """)
            c.execute("UPDATE requests SET state='unknown' WHERE state='pending'")

    @contextlib.contextmanager
    def db(self):
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()

    def state(self):
        with self.db() as c:
            return dict(
                notes=[dict(r) for r in c.execute("SELECT * FROM notes ORDER BY updated DESC,rowid DESC")],
                messages=[dict(r) for r in c.execute("SELECT * FROM messages ORDER BY id DESC LIMIT 200")][::-1],
                avatar_position=self.avatar_position(c),
                chat_geometry=self.chat_geometry(c),
                chat_view=self.read_chat_setting(c,"chat_view",chat_preferences.view,chat_preferences.DEFAULT_VIEW),
                chat_reading=self.read_chat_setting(c,"chat_reading",chat_preferences.reading,chat_preferences.DEFAULT_READING),
                latest_request=self.latest_request(c),
                avatar_size=self.avatar_size(c),
                avatar_preferences=avatar_preferences.read_connection(c),
                avatar_sizes=list(avatar_preferences.SIZES),
                avatar_presets=avatar_preferences.PRESETS,
                avatar_catalog=avatar_catalog.CATALOG,
                message_count=c.execute("SELECT count(*) FROM messages").fetchone()[0],
                draft=(c.execute("SELECT value FROM settings WHERE key='draft'").fetchone() or [""])[0],
                draft_revision=self.draft_revision(c),
                uncertain=c.execute("SELECT count(*) FROM requests WHERE state='unknown'").fetchone()[0],
                categories=list(CATEGORIES))

    def read_chat_setting(self,c,key,validator,default):
        row=c.execute("SELECT value FROM settings WHERE key=?",(key,)).fetchone()
        try:return validator(json.loads(row[0])) if row else dict(default)
        except (ValueError,TypeError):return dict(default)

    def save_chat_setting(self,key,data,validator):
        try:value=validator(data)
        except ValueError as exc:raise InputError(str(exc)) from exc
        with self.db() as c:
            c.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(key,json.dumps(value)))
        return value

    def latest_request(self,c):
        row=c.execute("SELECT id,prompt,model,state,answer,created FROM requests ORDER BY (state='pending') DESC,rowid DESC LIMIT 1").fetchone()
        # Completed replies are already in messages; only pending or incomplete data need recovery.
        return self.request_result(c,row) if row and row["state"]!="done" else None

    def request_status(self,ident):
        with self.db() as c:
            row=c.execute("SELECT id,prompt,model,state,answer,created FROM requests WHERE id=?",(ident,)).fetchone()
            if row:return self.request_result(c,row)
            sealed=c.execute("SELECT 1 FROM sealed_requests WHERE id=?",(ident,)).fetchone()
            return {"id":ident,"state":"sealed" if sealed else "missing"}

    def request_result(self,c,row):
        result=dict(row)
        revision=c.execute("SELECT revision FROM request_drafts WHERE id=?",(result["id"],)).fetchone()
        if revision:result["draft_revision"]=revision[0]
        if result["state"]=="unknown":
            error=c.execute("SELECT code FROM request_errors WHERE id=?",(result["id"],)).fetchone()
            result["diagnostic"]=diag.MESSAGES.get(error[0] if error else "interrupted",diag.MESSAGES["interrupted"])
        return result

    def chat_geometry(self,c):
        row=c.execute("SELECT value FROM settings WHERE key='chat_geometry'").fetchone()
        try:return validate_chat_geometry(json.loads(row[0])) if row else dict(DEFAULT_CHAT_GEOMETRY)
        except (ValueError,TypeError,InputError):return dict(DEFAULT_CHAT_GEOMETRY)

    def save_chat_geometry(self,data):
        if not isinstance(data,dict):raise InputError("Неверное положение чата.")
        value=dict(DEFAULT_CHAT_GEOMETRY) if data.get("reset") is True and len(data)==1 else validate_chat_geometry(data)
        with self.db() as c:
            c.execute("INSERT INTO settings VALUES('chat_geometry',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(json.dumps(value),))
        return value

    def chat_model(self):
        with self.db() as c:
            row=c.execute("SELECT value FROM settings WHERE key='chat_model'").fetchone()
            return row[0] if row else ""

    def save_chat_model(self,model):
        with self.db() as c:
            c.execute("INSERT INTO settings VALUES('chat_model',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(model,))

    def avatar_position(self, c):
        row=c.execute("SELECT value FROM settings WHERE key='avatar_position'").fetchone()
        try:
            v=json.loads(row[0]) if row else {"x":1,"y":1}
            return validate_position(v)
        except (ValueError,TypeError,InputError):
            return {"x":1,"y":1}

    def save_avatar_position(self, data):
        v=validate_position(data)
        with self.db() as c:
            c.execute("INSERT INTO settings VALUES('avatar_position',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(json.dumps(v),))
        return v

    def avatar_size(self,c):
        row=c.execute("SELECT value FROM settings WHERE key='avatar_size'").fetchone()
        return row[0] if row and row[0] in ("small","normal","large") else "normal"

    def save_avatar_size(self,data):
        size=data.get("size")
        if size not in ("small","normal","large"):raise InputError("Неверный размер аватара.")
        with self.db() as c:
            prefs=avatar_preferences.read_connection(c)
            avatar_preferences.save_connection(c,{**prefs,"size":avatar_preferences.LEGACY[size]})
        return {"size":size}

    def save_avatar_preferences(self,data):
        try:
            with self.db() as c:return avatar_preferences.save_connection(c,data)
        except ValueError as exc:
            raise InputError(str(exc)) from exc

    def draft_revision(self,c):
        row=c.execute("SELECT value FROM settings WHERE key='draft_revision'").fetchone()
        try:return int(row[0]) if row else 0
        except (ValueError,TypeError):return 0

    def write_draft(self,c,text,revision=None):
        # Caller starts a write transaction before reading the current revision.
        text=field(text,12000,allow_empty=True)
        current=self.draft_revision(c)
        revision=current+1 if revision is None else validate_draft_revision(revision)
        if revision<=current:
            old=(c.execute("SELECT value FROM settings WHERE key='draft'").fetchone() or [""])[0]
            return {"ok":True,"accepted":revision==current and old==text,"revision":current}
        c.execute("INSERT INTO settings VALUES('draft',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(text,))
        c.execute("INSERT INTO settings VALUES('draft_revision',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(str(revision),))
        return {"ok":True,"accepted":True,"revision":revision}

    def savedraft(self,text,revision=None):
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            return self.write_draft(c,text,revision)

    def save_note(self, data):
        title=field(data.get("title"),160)
        body=field(data.get("body",""),40000,allow_empty=True)
        category=data.get("category")
        if category not in CATEGORIES: raise InputError("Выбери раздел.")
        ident=data.get("id")
        stamp=now()
        with self.db() as c:
            if ident:
                if c.execute("UPDATE notes SET category=?,title=?,body=?,updated=? WHERE id=?",
                             (category,title,body,stamp,ident)).rowcount != 1:
                    raise InputError("Запись не найдена.")
            else:
                ident=str(uuid.uuid4())
                c.execute("INSERT INTO notes VALUES(?,?,?,?,?,?)",(ident,category,title,body,stamp,stamp))
        return {"id":ident}

    def delete_note(self, ident):
        with self.db() as c:
            if c.execute("DELETE FROM notes WHERE id=?",(ident,)).rowcount != 1:
                raise InputError("Запись не найдена.")
        return {"ok":True}

    def preview(self, model, prompt):
        with self.db() as c:
            rows=c.execute("SELECT role,content FROM messages WHERE model=? ORDER BY id DESC LIMIT 8",(model,)).fetchall()
        pairs=[dict(r) for r in rows][::-1]
        while pairs and sum(len(r["content"]) for r in pairs)>18000:
            pairs=pairs[2:]
        return [{"role":"system","content":PERSONA},*pairs,{"role":"user","content":prompt}]

def field(value, limit, allow_empty=False):
    if not isinstance(value,str) or len(value)>limit or (not allow_empty and not value.strip()):
        raise InputError("Проверь длину и содержимое поля.")
    return value if allow_empty else value.strip()

def cloud_request(key,path,body=None):
    raw=json.dumps(body,ensure_ascii=False).encode() if body is not None else None
    req=urllib.request.Request(API+path, data=raw, headers={"Authorization":"Bearer "+key,
        "Content-Type":"application/json","Accept":"application/json"})
    # No redirects to another endpoint carrying credentials.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs): return None
    with urllib.request.build_opener(NoRedirect).open(req, timeout=60) as response:
        payload=response.read(5_000_001)
        if len(payload)>5_000_000: raise ValueError("Too large")
        return json.loads(payload)

def validate_draft_revision(value):
    # JSON-safe integer below 2^53; leave room for the server's clear revision.
    if type(value) is not int or not 1<=value<=9_000_000_000_000_000:raise InputError("Неверная версия черновика.")
    return value

def validate_position(v):
    if not isinstance(v,dict):raise InputError("Неверное положение аватара.")
    x,y=v.get("x"),v.get("y")
    if any(type(n) not in (int,float) or not 0<=n<=1 or not math.isfinite(n) for n in (x,y)):
        raise InputError("Неверное положение аватара.")
    return {"x":x,"y":y}

class DesktopCompanion:
    def __init__(self,data):
        self.data=Path(data)
        self.process=None
        self.lock=threading.RLock()
        self.supported=os.name=="nt" and importlib.util.find_spec("tkinter") is not None

    def status(self):
        with self.lock:
            return {"supported":self.supported,"active":self.process is not None and self.process.poll() is None}

    def show(self,port):
        with self.lock:
            if not self.supported:raise InputError("Режим рабочего стола доступен в Windows с Tkinter.")
            if self.status()["active"]:return self.status()
            marker=self.data/"desktop-avatar.ready"
            marker.unlink(missing_ok=True)
            try:
                with (self.data/"desktop-avatar.log").open("a",encoding="utf-8") as log:
                    self.process=subprocess.Popen(
                        [sys.executable,str(ROOT/"desktop_avatar.py"),"--port",str(port),"--data",str(self.data)],
                        stdout=log,stderr=log,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                deadline=time.monotonic()+5
                while self.process.poll() is None and time.monotonic()<deadline:
                    if marker.is_file():return self.status()
                    time.sleep(.05)
                self.hide()
                raise InputError("Не удалось открыть аватар. Проверь Tkinter в Python; подробности в локальном журнале.")
            except OSError:
                self.hide()
                raise InputError("Не удалось запустить аватар рабочего стола.")

    def hide(self):
        with self.lock:
            if self.process is not None and self.process.poll() is None:
                self.process.terminate()
                try:self.process.wait(timeout=2)
                except subprocess.TimeoutExpired:self.process.kill();self.process.wait()
            self.process=None
            (self.data/"desktop-avatar.ready").unlink(missing_ok=True)
            return self.status()

class App:
    def __init__(self, path, provider=cloud_request, stream_provider=None):
        self.store=Store(path)
        self.desktop=DesktopCompanion(Path(path).parent)
        self.provider=provider
        self.stream_provider=stream_provider or (chat_stream.cloud_stream if provider is cloud_request else self._test_stream_adapter)
        self.key=""
        self.models={}
        self.pending={}
        self.lock=threading.RLock()
        self.token=secrets.token_urlsafe(32)
        self.updates=threading.Condition()
        self.listeners=threading.BoundedSemaphore(8)
        self.diagnostic=diag.report("no_key","catalog")

    def _test_stream_adapter(self,key,body):
        # Dependency-injected test providers can return a complete JSON answer.
        # The production default always uses the SSE parser.
        result=self.provider(key,"/chat/completions",body)
        yield result["choices"][0]["message"]["content"]

    def stream_status(self,data):
        return self.store.request_status(field(data.get("request_id"),80))

    def signal_update(self):
        with self.updates:self.updates.notify_all()

    def request_updates(self,ident):
        previous=None
        while True:
            # Read and wait under the condition to avoid missing a notification.
            with self.updates:
                result=self.store.request_status(ident)
                if result==previous:
                    self.updates.wait(timeout=10)
                    result=self.store.request_status(ident)
                unchanged=result==previous
            if unchanged:
                yield {"heartbeat":True}
            else:
                yield result
                previous=result
                if result["state"]!="pending":return

    def seal_missing(self,data):
        ident=field(data.get("request_id"),80)
        with self.lock:
            with self.store.db() as c:
                row=c.execute("SELECT * FROM requests WHERE id=?",(ident,)).fetchone()
                if row:return self.store.request_result(c,row)
                c.execute("INSERT OR IGNORE INTO sealed_requests VALUES(?,?)",(ident,now()))
        self.signal_update()
        return {"id":ident,"state":"sealed"}

    def check_sealed(self,c,ident):
        if c.execute("SELECT 1 FROM sealed_requests WHERE id=?",(ident,)).fetchone():
            raise InputError("Запрос закрыт локально. Отправь новый только вручную.")

    def start_stream(self,data):
        ident=field(data.get("request_id"),80)
        if data.get("send_action") is not True:raise InputError("Отправка требует явного действия.")
        raw=field(data.get("text"),12000,allow_empty=True)
        prompt=field(raw,12000);model=field(data.get("model"),512)
        revision=data.get("draft_revision")
        if revision is not None:revision=validate_draft_revision(revision)
        with self.lock:
            with self.store.db() as c:
                c.execute("BEGIN IMMEDIATE")
                existing=c.execute("SELECT id,prompt,model,state,answer,created FROM requests WHERE id=?",(ident,)).fetchone()
                if existing:
                    if existing["prompt"]!=prompt or existing["model"]!=model:raise InputError("Идентификатор уже принадлежит другому запросу.")
                    return self.store.request_result(c,existing)
                self.check_sealed(c,ident)
                if c.execute("SELECT 1 FROM requests WHERE state='pending' LIMIT 1").fetchone():
                    raise InputError("Другой запрос уже выполняется. Дождись его завершения.")
                if not self.key or model not in self.models:raise InputError("Сначала выбери модель в настройках.")
                messages=self.store.preview(model,prompt);key=self.key
                c.execute("INSERT INTO requests VALUES(?,?,?,?,?,?)",(ident,prompt,model,"pending","",now()))
                if revision is not None:
                    self.store.write_draft(c,raw,revision)
                    c.execute("INSERT INTO request_drafts VALUES(?,?)",(ident,revision))
            self.signal_update()
            # The worker is independent of the browser request or tab lifetime.
            try:threading.Thread(target=self._stream_worker,args=(ident,model,prompt,messages,key),daemon=True).start()
            except Exception:
                with self.store.db() as c:c.execute("UPDATE requests SET state='unknown' WHERE id=?",(ident,))
                self.signal_update()
        return self.store.request_status(ident)

    def _stream_worker(self,ident,model,prompt,messages,key):
        answer=""
        try:
            for chunk in self.stream_provider(key,{"model":model,"messages":messages,"max_tokens":1500,"stream":True}):
                if not isinstance(chunk,str):raise ValueError("Invalid text")
                if not chunk:continue
                answer+=chunk
                if len(answer)>200000:raise ValueError("Reply too large")
                # Persist even a final short fragment before a long provider pause.
                with self.store.db() as c:c.execute("UPDATE requests SET answer=? WHERE id=? AND state='pending'",(answer,ident))
                self.signal_update()
            if not answer.strip():raise ValueError("No reply")
            self._save_completed(ident,model,prompt,answer)
        except Exception as exc:
            self.mark_unknown(ident,answer[:200000],exc)

    def mark_unknown(self,ident,answer,exc):
        code=diag.classify(exc)
        with self.store.db() as c:
            c.execute("UPDATE requests SET state='unknown',answer=? WHERE id=? AND state='pending'",(answer,ident))
            c.execute("INSERT OR REPLACE INTO request_errors VALUES(?,?)",(ident,code))
        with self.lock:self.diagnostic=diag.report(code,"generation")
        self.signal_update()

    def _save_completed(self,ident,model,prompt,answer):
        with self.store.db() as c:
            claimed=c.execute("UPDATE requests SET state='done',answer=? WHERE id=? AND state='pending'",(answer,ident))
            if claimed.rowcount!=1:return
            c.executemany("INSERT INTO messages(role,content,model,created) VALUES(?,?,?,?)",[("user",prompt,model,now()),("assistant",answer,model,now())])
            submitted=c.execute("SELECT revision FROM request_drafts WHERE id=?",(ident,)).fetchone()
            if submitted:
                current=self.store.draft_revision(c)
                draft=(c.execute("SELECT value FROM settings WHERE key='draft'").fetchone() or [""])[0]
                if current==submitted[0] and draft.strip()==prompt:
                    self.store.write_draft(c,"")
            else:
                changed=c.execute("UPDATE settings SET value='' WHERE key='draft' AND value=?",(prompt,))
                if changed.rowcount: c.execute("INSERT INTO settings VALUES('draft_revision',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(str(self.store.draft_revision(c)+1),))
        with self.lock:self.diagnostic=diag.report("generation_ok","generation")
        self.signal_update()

    def connect(self,key):
        key=field(key,4096)
        started=time.monotonic()
        try:
            data=self.provider(key,"/models")["data"]
            models={}
            for m in data:
                if not isinstance(m,dict) or not isinstance(m.get("id"),str): continue
                methods=m.get("supported_endpoints") or m.get("endpoints")
                if isinstance(methods,list) and methods and not any("chat/completions" in str(x) for x in methods): continue
                # Unknown pricing is never presented as free.
                models[m["id"]]={"id":m["id"]}
            if not models: raise ValueError("No models")
        except Exception as exc:
            with self.lock:self.diagnostic=diag.report(diag.classify(exc),"catalog",started)
            raise InputError(diag.MESSAGES[diag.classify(exc)]) from None
        with self.lock:
            self.key=key
            self.models=models
            self.pending.clear()
            self.diagnostic=diag.report("ok","catalog",started)
        return self.cloud_state()

    def check_cloud(self):
        with self.lock:key=self.key
        if not key:raise InputError(diag.MESSAGES["no_key"])
        started=time.monotonic()
        try:
            data=self.provider(key,"/models")["data"]
            if not isinstance(data,list) or not any(isinstance(m,dict) and isinstance(m.get("id"),str) for m in data):raise ValueError("Invalid catalog")
            selected=self.store.chat_model()
            accessible={m["id"] for m in data if isinstance(m,dict) and isinstance(m.get("id"),str)}
            result=diag.report("model" if selected and selected not in accessible else "ok","catalog",started)
        except Exception as exc:result=diag.report(diag.classify(exc),"catalog",started)
        with self.lock:
            if self.key==key:self.diagnostic=result
            return dict(self.diagnostic)

    def cloud_state(self):
        with self.lock:
            stored=self.store.chat_model()
            return {"connected":bool(self.key),"models":list(self.models.values()),"selected_model":stored if stored in self.models else "","diagnostic":dict(self.diagnostic)}

    def select_model(self,data):
        model=field(data.get("model"),512,allow_empty=True)
        with self.lock:
            if model and (not self.key or model not in self.models):raise InputError("Модель недоступна.")
            self.store.save_chat_model(model)
            return self.cloud_state()

    def disconnect(self):
        with self.lock:
            self.key=""
            self.models={}
            self.pending.clear()
            self.diagnostic=diag.report("no_key","catalog")
        return self.cloud_state()

    def preview(self,data):
        prompt=field(data.get("text"),12000)
        model=field(data.get("model"),512)
        with self.lock:
            if not self.key or model not in self.models: raise InputError("Сначала подключи модель.")
            messages=self.store.preview(model,prompt)
            token=secrets.token_urlsafe(24)
            # Exact preview; for a second attempt issue a new token.
            self.pending={token:(model,prompt,messages,self.key)}
        return {"token":token,"model":model,"messages":messages,"max_tokens":1500}

    def send(self,data):
        ident=field(data.get("request_id"),80)
        with self.lock:
            with self.store.db() as c:
                old=c.execute("SELECT state,answer FROM requests WHERE id=?",(ident,)).fetchone()
                if old: return dict(old)
                self.check_sealed(c,ident)
                if c.execute("SELECT 1 FROM requests WHERE state='pending' LIMIT 1").fetchone():raise InputError("Другой запрос уже выполняется.")
                if data.get("approved") is not True: raise InputError("Нужно подтвердить отправку.")
                item=self.pending.pop(data.get("token",""),None)
                if item is None: raise InputError("Предпросмотр устарел. Открой его снова.")
                model,prompt,messages,key=item
                c.execute("INSERT INTO requests VALUES(?,?,?,?,?,?)",(ident,prompt,model,"pending",None,now()))
        return self.complete_request(ident,model,prompt,messages,key)

    def send_direct(self,data):
        # The manual Send button is the explicit request. No second dialog or token is necessary.
        ident=field(data.get("request_id"),80)
        if data.get("send_action") is not True:raise InputError("Отправка требует явного действия.")
        prompt=field(data.get("text"),12000)
        model=field(data.get("model"),512)
        with self.lock:
            with self.store.db() as c:
                old=c.execute("SELECT * FROM requests WHERE id=?",(ident,)).fetchone()
                if old:
                    if old["prompt"]!=prompt or old["model"]!=model:raise InputError("Идентификатор уже принадлежит другому запросу.")
                    return self.store.request_result(c,old)
                self.check_sealed(c,ident)
                if c.execute("SELECT 1 FROM requests WHERE state='pending' LIMIT 1").fetchone():raise InputError("Другой запрос уже выполняется.")
                if not self.key or model not in self.models:raise InputError("Сначала выбери модель в настройках.")
                # Reuse the same bounded context, never notes or different-model history.
                messages=self.store.preview(model,prompt)
                key=self.key
                c.execute("INSERT INTO requests VALUES(?,?,?,?,?,?)",(ident,prompt,model,"pending",None,now()))
        return self.complete_request(ident,model,prompt,messages,key)

    def complete_request(self,ident,model,prompt,messages,key):
        try:
            answer=self.provider(key,"/chat/completions",{"model":model,"messages":messages,
                "max_tokens":1500,"stream":False})["choices"][0]["message"]["content"]
            if not isinstance(answer,str) or not answer.strip(): raise ValueError("No reply")
        except Exception as exc:
            self.mark_unknown(ident,None,exc)
            return {"state":"unknown","answer":None}
        self._save_completed(ident,model,prompt,answer)
        return {"state":"done","answer":answer}

def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def respond(self,status,payload,content_type="application/json; charset=utf-8"):
            if not isinstance(payload,bytes): payload=json.dumps(payload,ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type",content_type)
            self.send_header("Content-Length",str(len(payload)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            try:self.end_headers(); self.wfile.write(payload)
            except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
                # Reload/close after a committed local request is not a server error.
                self.close_connection=True

        def allowed(self):
            expected="127.0.0.1:"+str(self.server.server_port)
            return self.headers.get("Host")==expected and self.headers.get("Origin") in (None,"http://"+expected)

        def api_ok(self):
            return self.allowed() and secrets.compare_digest(self.headers.get("X-Tenreisia",""),app.token)

        def stream_events(self,ident):
            if not app.listeners.acquire(blocking=False):
                return self.respond(503,{"error":"Используй локальное восстановление."})
            try:
                self.send_response(200)
                self.send_header("Content-Type","application/x-ndjson; charset=utf-8")
                self.send_header("Cache-Control","no-store")
                self.send_header("X-Content-Type-Options","nosniff")
                self.send_header("Connection","close")
                self.end_headers()
                self.close_connection=True
                self.connection.settimeout(15)
                for update in app.request_updates(ident):
                    self.wfile.write((json.dumps(update,ensure_ascii=False)+"\n").encode())
                    self.wfile.flush()
            except (OSError,ConnectionError):pass
            finally:app.listeners.release()

        def do_GET(self):
            if not self.allowed(): return self.respond(403,{"error":"Недопустимый адрес."})
            route=self.path.split("?")[0]
            if route=="/":
                body=(ROOT/"web/index.html").read_text(encoding="utf-8").replace("{{TOKEN}}",app.token)
                return self.respond(200,body.encode(),"text/html; charset=utf-8")
            static={"/style.css":("style.css","text/css; charset=utf-8"),
                    "/app.js":("app.js","text/javascript; charset=utf-8"),
                    "/chat-palace.svg":("chat-palace.svg","image/svg+xml"),
                    "/empress.webp":("empress.webp","image/webp"),
                    "/empress-balanced.webp":("empress-balanced.webp","image/webp")}
            static.update(avatar_catalog.STATIC)
            if route in static:
                f,ct=static[route]; return self.respond(200,(ROOT/"web"/f).read_bytes(),ct)
            if not self.api_ok(): return self.respond(403,{"error":"Нет доступа."})
            if route=="/api/chat-events":
                try:
                    query=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                    ident=field(query.get("request_id",[""])[0],80)
                except (InputError,ValueError):return self.respond(400,{"error":"Неверный запрос."})
                return self.stream_events(ident)
            if route=="/api/cloud-diagnostic":return self.respond(200,app.cloud_state()["diagnostic"])
            if route=="/api/state": return self.respond(200,{**app.store.state(),"cloud":app.cloud_state(),"desktop":app.desktop.status()})
            if route=="/api/desktop/status":return self.respond(200,app.desktop.status())
            return self.respond(404,{"error":"Не найдено."})

        def do_POST(self):
            if not self.api_ok(): return self.respond(403,{"error":"Нет доступа."})
            try:
                length=int(self.headers.get("Content-Length",0))
                if not 0<length<=250000: raise InputError("Недопустимый размер запроса.")
                obj=json.loads(self.rfile.read(length))
                if not isinstance(obj,dict): raise InputError("Неверный формат.")
                routes={"/api/note":lambda:app.store.save_note(obj),
                        "/api/delete":lambda:app.store.delete_note(field(obj.get("id"),80)),
                        "/api/draft":lambda:app.store.savedraft(obj.get("text"),obj.get("revision")),
                        "/api/avatar-position":lambda:app.store.save_avatar_position(obj),
                        "/api/chat-geometry":lambda:app.store.save_chat_geometry(obj),
                        "/api/chat-model":lambda:app.select_model(obj),
                        "/api/send-direct":lambda:app.send_direct(obj),
                        "/api/start-stream":lambda:app.start_stream(obj),
                        "/api/request-status":lambda:app.stream_status(obj),
                        "/api/seal-missing":lambda:app.seal_missing(obj),
                        "/api/cloud-check":app.check_cloud,
                        "/api/chat-view":lambda:app.store.save_chat_setting("chat_view",obj,chat_preferences.view),
                        "/api/chat-reading":lambda:app.store.save_chat_setting("chat_reading",obj,chat_preferences.reading),
                        "/api/avatar-size":lambda:app.store.save_avatar_size(obj),
                        "/api/avatar-preferences":lambda:app.store.save_avatar_preferences(obj),
                        "/api/desktop/show":lambda:app.desktop.show(self.server.server_port),
                        "/api/desktop/hide":app.desktop.hide,
                        "/api/connect":lambda:app.connect(obj.get("key")),
                        "/api/disconnect":app.disconnect,
                        "/api/preview":lambda:app.preview(obj),
                        "/api/send":lambda:app.send(obj)}
                fun=routes.get(self.path)
                if fun is None: return self.respond(404,{"error":"Не найдено."})
                return self.respond(200,fun())
            except (InputError,ValueError,TypeError) as e:
                return self.respond(400,{"error":str(e) if isinstance(e,InputError) else "Неверные данные."})
            except Exception:
                return self.respond(500,{"error":"Внутренняя ошибка. Данные не отправляются повторно."})
    return Handler

@contextlib.contextmanager
def process_lock(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    file=open(path,"a+b")
    try:
        if os.name=="nt":
            import msvcrt
            file.seek(0)
            if not file.read(1): file.write(b"0"); file.flush()
            file.seek(0); msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(file.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:
        file.close()
        raise RuntimeError("Tenreisia is already running. Check the browser or close the first window.")
    try:
        yield
    finally:
        file.close()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=0)
    parser.add_argument("--no-browser",action="store_true")
    parser.add_argument("--data",type=Path,default=ROOT/"data")
    args=parser.parse_args()
    with process_lock(args.data/"instance.lock"):
        app=App(args.data/"tenreisia.sqlite3")
        with ThreadingHTTPServer(("127.0.0.1",args.port),make_handler(app)) as server:
            url=f"http://127.0.0.1:{server.server_port}"
            print("Tenreisia: "+url,flush=True)
            if not args.no_browser: threading.Timer(0.3,lambda:webbrowser.open(url)).start()
            try: server.serve_forever()
            except KeyboardInterrupt: pass
            finally: app.desktop.hide()

if __name__=="__main__":
    main()
