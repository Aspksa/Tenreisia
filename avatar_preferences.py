"""Shared local avatar appearance, preset and custom profile model."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from avatar_catalog import BY_ID

SIZES=(160,180,200,220,240,280,320,360,400,440)
LEGACY={"small":180,"normal":240,"large":320}
DEFAULT={"size":240,"opacity":100,"particles":25,"motion":True}
EXTRAS={"pose":"classic","quality":"hd","glow":False,"shimmer":False,"petals":False,"float":False,"pulse":True,"locked":False}
PRESETS={
    "classic":{"particles":0,"motion":False,"glow":False,"shimmer":False,"petals":False,"float":False,"pulse":False},
    "living":{"particles":25,"motion":True,"glow":False,"shimmer":False,"petals":False,"float":False,"pulse":True},
    "imperial":{"particles":45,"motion":True,"glow":True,"shimmer":True,"petals":False,"float":True,"pulse":True},
    "magic":{"particles":70,"motion":True,"glow":True,"shimmer":True,"petals":True,"float":True,"pulse":True},
}
KEY="avatar_preferences"

def validate_appearance(value):
    if not isinstance(value,dict):raise ValueError("Неверные настройки аватара.")
    size,opacity,particles,motion=(value.get(k) for k in ("size","opacity","particles","motion"))
    if type(size) is not int or size not in SIZES:raise ValueError("Неверный размер.")
    if type(opacity) is not int or not 30<=opacity<=100:raise ValueError("Неверная прозрачность.")
    if type(particles) is not int or not 0<=particles<=100:raise ValueError("Неверная интенсивность.")
    if type(motion) is not bool:raise ValueError("Неверный режим движения.")
    result={"size":size,"opacity":opacity,"particles":particles,"motion":motion}
    for key,default in EXTRAS.items():
        val=value.get(key,default)
        if key=="quality":
            if val not in ("hd","balanced"):raise ValueError("Неверное качество изображения.")
        elif key=="pose":
            if not isinstance(val,str) or val not in BY_ID:raise ValueError("Неизвестная поза.")
        elif type(val) is not bool:raise ValueError("Неверный переключатель.")
        result[key]=val
    return result

def validate(value):
    result=validate_appearance(value)
    profiles=value.get("profiles",{})
    if not isinstance(profiles,dict) or len(profiles)>12:raise ValueError("Можно сохранить до 12 профилей.")
    clean={}
    for name,profile in profiles.items():
        if not isinstance(name,str) or not name.strip() or name!=name.strip() or len(name)>36 or any(ord(c)<32 for c in name):
            raise ValueError("Название профиля: от 1 до 36 символов.")
        if name in ("__proto__","constructor","prototype"):raise ValueError("Недопустимое название.")
        clean[name]=validate_appearance(profile)
    result["profiles"]=clean
    return result

def read_connection(c):
    try:
        row=c.execute("SELECT value FROM settings WHERE key=?",(KEY,)).fetchone()
        if row:return validate(json.loads(row[0]))
    except (ValueError,TypeError):
        pass
    old=c.execute("SELECT value FROM settings WHERE key='avatar_size'").fetchone()
    return validate({**DEFAULT,"size":LEGACY.get(old[0],240) if old else 240})

def save_connection(c,value):
    prefs=validate(value)
    c.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(KEY,json.dumps(prefs)))
    old=min(LEGACY,key=lambda k:abs(LEGACY[k]-prefs["size"]))
    c.execute("INSERT INTO settings VALUES('avatar_size',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(old,))
    return prefs

def read_path(path):
    path=Path(path)
    if not path.is_file():return validate(DEFAULT)
    try:
        with closing(sqlite3.connect(path,timeout=2)) as c:
            return read_connection(c)
    except sqlite3.Error:return validate(DEFAULT)

def is_working(path):
    if not Path(path).is_file():return False
    try:
        with closing(sqlite3.connect(path,timeout=1)) as c:
            return bool(c.execute("SELECT 1 FROM requests WHERE state='pending' LIMIT 1").fetchone())
    except sqlite3.Error:return False

def save_path(path,value):
    with closing(sqlite3.connect(path,timeout=2)) as c:
        with c:return save_connection(c,value)
