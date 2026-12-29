"""Pure geometry and Windows monitor discovery; positions are relative to each display."""
import ctypes
from ctypes import wintypes
import json
import math
import os
from pathlib import Path

PHYSICAL_SIZES=(160,180,200,220,240,280,320,360,400,440,480,560,640,720,800,880,1000,1120,1254)

def physical_size(logical, dpi):
    target=logical*max(96,min(288,dpi))/96
    return min(PHYSICAL_SIZES,key=lambda n:abs(n-target))

def enable_dpi_awareness():
    if os.name!="nt":return
    try:
        f=ctypes.windll.user32.SetProcessDpiAwarenessContext
        f.argtypes=[ctypes.c_void_p];f.restype=wintypes.BOOL
        if f(ctypes.c_void_p(-4)):return
    except (AttributeError,OSError):pass
    try:
        if ctypes.windll.shcore.SetProcessDpiAwareness(2)==0:return
    except (AttributeError,OSError):pass
    try:ctypes.windll.user32.SetProcessDPIAware()
    except (AttributeError,OSError):pass

def monitors(root):
    if os.name=="nt":
        try:
            class Info(ctypes.Structure):
                _fields_=[("cbSize",wintypes.DWORD),("rcMonitor",wintypes.RECT),("rcWork",wintypes.RECT),("dwFlags",wintypes.DWORD),("szDevice",wintypes.WCHAR*32)]
            user=ctypes.windll.user32
            result=[]
            cbtype=ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HMONITOR,wintypes.HDC,ctypes.POINTER(wintypes.RECT),wintypes.LPARAM)
            user.GetMonitorInfoW.argtypes=[wintypes.HMONITOR,ctypes.POINTER(Info)]
            def callback(handle,dc,rect,param):
                info=Info();info.cbSize=ctypes.sizeof(info)
                if user.GetMonitorInfoW(handle,ctypes.byref(info)):
                    dpi=ctypes.c_uint(96);dy=ctypes.c_uint(96)
                    try:
                        f=ctypes.windll.shcore.GetDpiForMonitor
                        f.argtypes=[wintypes.HMONITOR,ctypes.c_int,ctypes.POINTER(ctypes.c_uint),ctypes.POINTER(ctypes.c_uint)]
                        if f(handle,0,ctypes.byref(dpi),ctypes.byref(dy))!=0:dpi.value=96
                    except (AttributeError,OSError):pass
                    r=info.rcWork
                    result.append({"id":str(info.szDevice),"bounds":(r.left,r.top,r.right,r.bottom),"dpi":dpi.value,"primary":bool(info.dwFlags&1)})
                return True
            cb=cbtype(callback)
            user.EnumDisplayMonitors.argtypes=[wintypes.HDC,ctypes.POINTER(wintypes.RECT),cbtype,wintypes.LPARAM]
            user.EnumDisplayMonitors(None,None,cb,0)
            if result:return result
        except (AttributeError,OSError,TypeError):pass
    return [{"id":"primary","bounds":(0,0,root.winfo_screenwidth(),root.winfo_screenheight()),"dpi":96,"primary":True}]

def monitor_at(displays,x,y):
    def distance(m):
        l,t,r,b=m["bounds"]
        return max(l-x,0,x-r)**2+max(t-y,0,y-b)**2
    return min(displays,key=distance)

def normalized(position,bounds,extent):
    l,t,r,b=bounds
    clamp=lambda x:max(0,min(1,x))
    return [clamp((position[0]-l)/max(1,r-l-extent)),clamp((position[1]-t)/max(1,b-t-extent))]

def from_normalized(value,bounds,extent):
    l,t,r,b=bounds
    return int(l+max(0,r-l-extent)*value[0]),int(t+max(0,b-t-extent)*value[1])

def read_positions(path):
    try:
        obj=json.loads(Path(path).read_text(encoding="utf-8"))
        last=obj.get("last")
        pos=obj.get("positions")
        if not isinstance(last,str) or not isinstance(pos,dict) or len(pos)>32:raise ValueError()
        valid={}
        for key,v in pos.items():
            if isinstance(key,str) and isinstance(v,list) and len(v)==2 and all(type(n) in (float,int) and math.isfinite(n) and 0<=n<=1 for n in v):valid[key]=v
        return {"last":last,"positions":valid}
    except (OSError,ValueError,TypeError,AttributeError):return {"last":"","positions":{}}

def save_positions(path,positions,monitor,position,extent):
    path=Path(path);data={"last":monitor["id"],"positions":{**positions["positions"],monitor["id"]:normalized(position,monitor["bounds"],extent)}}
    if len(data["positions"])>32:data["positions"]=dict(list(data["positions"].items())[-32:])
    tmp=path.with_suffix(".tmp");tmp.write_text(json.dumps(data),encoding="utf-8");os.replace(tmp,path)
    return data
