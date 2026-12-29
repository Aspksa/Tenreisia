"""Fixed gallery of the author's supplied portraits. No network or arbitrary paths."""
from pathlib import Path

CATALOG = [
    dict(id="classic", label="Оригинал", hd="/empress.webp",
         balanced="/empress-balanced.webp", thumb="/empress-balanced.webp"),
] + [
    dict(id=f"pose-{i:02}", label=f"Поза {i}", hd=f"/poses/pose-{i:02}.png",
         balanced=f"/poses/pose-{i:02}-balanced.webp", thumb=f"/poses/pose-{i:02}-thumb.webp")
    for i in range(1,11)
]
BY_ID = {p["id"]: p for p in CATALOG}
STATIC = {p[k]: (p[k][1:], "image/png" if p[k].endswith(".png") else "image/webp")
          for p in CATALOG for k in ("hd","balanced","thumb")}

def native_image(web, cache, pose, size):
    """Resize the original with Windows GDI+; cache only derived local assets."""
    from avatar_monitors import PHYSICAL_SIZES
    if pose not in BY_ID or size not in PHYSICAL_SIZES:
        raise ValueError("Invalid portrait or size")
    web,cache=Path(web),Path(cache)
    if pose=="classic":
        return web / {180:"empress-desktop-small.png",240:"empress-desktop.png",
                      320:"empress-desktop-large.png"}.get(size,f"empress-desktop-{size}.png")
    source=web / BY_ID[pose]["hd"][1:]
    if size==1254:return source
    import hashlib
    name=hashlib.sha256(source.read_bytes()).hexdigest()[:20]
    target=cache / f"{pose}-{name}-{size}.png"
    cache.mkdir(parents=True,exist_ok=True)
    import struct
    def valid(p):
        try:
            with p.open("rb") as f:header=f.read(24)
            return header[:8]==b"\x89PNG\r\n\x1a\n" and struct.unpack(">II",header[16:24])==(size,size)
        except (OSError,struct.error):return False
    if valid(target):return target
    import os,tempfile
    fd, filename=tempfile.mkstemp(suffix=".png",dir=cache)
    os.close(fd)
    tmp=Path(filename)
    tmp.unlink()
    try:
        _resize_windows(source,tmp,size)
        if not valid(tmp):raise OSError("Invalid resized portrait")
        os.replace(tmp,target)
        return target
    finally:
        tmp.unlink(missing_ok=True)

def _resize_windows(source,target,size):
    import ctypes as c
    from ctypes import wintypes as w
    import uuid
    dll=c.WinDLL("gdiplus")
    ptr=c.c_void_p
    class Startup(c.Structure):
        _fields_=[("version",c.c_uint),("callback",ptr),("no_thread",w.BOOL),("no_codecs",w.BOOL)]
    def bind(name,types):
        f=getattr(dll,name);f.argtypes=types;f.restype=c.c_int
        return f
    def check(f,*args):
        rc=f(*args)
        if rc:raise OSError(f"{f.__name__}: {rc}")
    token=c.c_size_t()
    check(bind("GdiplusStartup",[c.POINTER(c.c_size_t),c.POINTER(Startup),ptr]),c.byref(token),c.byref(Startup(1,None,False,False)),None)
    src=ptr();dst=ptr();graphics=ptr()
    dispose=bind("GdipDisposeImage",[ptr])
    try:
        check(bind("GdipCreateBitmapFromFile",[w.LPCWSTR,c.POINTER(ptr)]),str(source),c.byref(src))
        check(bind("GdipCreateBitmapFromScan0",[c.c_int,c.c_int,c.c_int,c.c_int,ptr,c.POINTER(ptr)]),size,size,0,0x26200A,None,c.byref(dst))
        check(bind("GdipGetImageGraphicsContext",[ptr,c.POINTER(ptr)]),dst,c.byref(graphics))
        check(bind("GdipGraphicsClear",[ptr,c.c_uint32]),graphics,0)
        check(bind("GdipSetCompositingMode",[ptr,c.c_int]),graphics,1)
        check(bind("GdipSetInterpolationMode",[ptr,c.c_int]),graphics,7)
        check(bind("GdipSetPixelOffsetMode",[ptr,c.c_int]),graphics,4)
        check(bind("GdipDrawImageRectI",[ptr,ptr,c.c_int,c.c_int,c.c_int,c.c_int]),graphics,src,0,0,size,size)
        check(bind("GdipDeleteGraphics",[ptr]),graphics);graphics=ptr()
        guid=(c.c_ubyte*16).from_buffer_copy(uuid.UUID("557cf406-1a04-11d3-9a73-0000f81ef32e").bytes_le)
        check(bind("GdipSaveImageToFile",[ptr,w.LPCWSTR,ptr,ptr]),dst,str(target),c.byref(guid),None)
    finally:
        if graphics:bind("GdipDeleteGraphics",[ptr])(graphics)
        if dst:dispose(dst)
        if src:dispose(src)
        shutdown=dll.GdiplusShutdown;shutdown.argtypes=[c.c_size_t];shutdown.restype=None;shutdown(token)
