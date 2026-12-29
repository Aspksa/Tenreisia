"""Shared, local-only avatar preference model for browser and desktop."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

SIZES=(160,180,200,220,240,280,320,360,400,440)
LEGACY={"small":180,"normal":240,"large":320}
DEFAULT={"size":240,"opacity":100,"particles":25,"motion":True}
KEY="avatar_preferences"

def validate(value):
    if not isinstance(value,dict):raise ValueError("Неверные настройки аватара.")
    size,opacity,particles,motion=(value.get(k) for k in ("size","opacity","particles","motion"))
    if type(size) is not int or size not in SIZES:raise ValueError("Неверный размер.")
    if type(opacity) is not int or not 30<=opacity<=100:raise ValueError("Неверная прозрачность.")
    if type(particles) is not int or not 0<=particles<=100:raise ValueError("Неверная интенсивность.")
    if type(motion) is not bool:raise ValueError("Неверный режим движения.")
    return {"size":size,"opacity":opacity,"particles":particles,"motion":motion}

def read_connection(c):
    try:
        row=c.execute("SELECT value FROM settings WHERE key=?",(KEY,)).fetchone()
        if row:return validate(json.loads(row[0]))
    except (ValueError,TypeError):
        pass
    old=c.execute("SELECT value FROM settings WHERE key='avatar_size'").fetchone()
    return {**DEFAULT,"size":LEGACY.get(old[0],240) if old else 240}

def save_connection(c,value):
    prefs=validate(value)
    c.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(KEY,json.dumps(prefs)))
    # Legacy clients retain a reasonable closest preset.
    old=min(LEGACY,key=lambda k:abs(LEGACY[k]-prefs["size"]))
    c.execute("INSERT INTO settings VALUES('avatar_size',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(old,))
    return prefs

def read_path(path):
    path=Path(path)
    if not path.is_file():return dict(DEFAULT)
    try:
        with closing(sqlite3.connect(path,timeout=2)) as c:
            return read_connection(c)
    except sqlite3.Error:return dict(DEFAULT)

def save_path(path,value):
    with closing(sqlite3.connect(path,timeout=2)) as c:
        with c:return save_connection(c,value)
