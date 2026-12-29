"""Optional Windows desktop companion. Uses standard Tkinter, no installation."""
from pathlib import Path
import argparse
import contextlib
import json
import os
import sqlite3
import threading
import urllib.request
import webbrowser

SIZE=240
SIZES={"small":180,"normal":240,"large":320}
IMAGES={"small":"empress-desktop-small.png","normal":"empress-desktop.png","large":"empress-desktop-large.png"}
COLOR="#11121b"

def clamp_position(x,y,bounds,size=SIZE,visible=45):
    """Keep enough of the portrait visible, including on secondary monitors."""
    left,top,right,bottom=bounds
    return (max(left-size+visible,min(right-visible,int(x))),
            max(top-size+visible,min(bottom-visible,int(y))))

def screen_bounds(root):
    if os.name=="nt":
        import ctypes
        u=ctypes.windll.user32
        x,y,w,h=(u.GetSystemMetrics(i) for i in (76,77,78,79))
        if w>0 and h>0:return x,y,x+w,y+h
    return 0,0,root.winfo_screenwidth(),root.winfo_screenheight()

def save_position(path,position):
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(list(position)),encoding="utf-8")
    os.replace(temp,path)

def read_position(path,bounds,size=SIZE):
    try:
        x,y=json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(x,(int,float)) or not isinstance(y,(int,float)):raise ValueError()
        return clamp_position(x,y,bounds,size)
    except (OSError,ValueError,TypeError,OverflowError):
        return clamp_position(bounds[2]-size-22,bounds[3]-size-80,bounds,size)

def read_size(data):
    db=Path(data)/"tenreisia.sqlite3"
    if not db.is_file():return "normal"
    try:
        with contextlib.closing(sqlite3.connect(db,timeout=2)) as c:
            row=c.execute("SELECT value FROM settings WHERE key='avatar_size'").fetchone()
            return row[0] if row and row[0] in SIZES else "normal"
    except sqlite3.Error:return "normal"

def write_size(data,value):
    if value not in SIZES:raise ValueError("Invalid size")
    db=Path(data)/"tenreisia.sqlite3"
    with contextlib.closing(sqlite3.connect(db,timeout=2)) as c:
        with c:
            c.execute("INSERT INTO settings VALUES('avatar_size',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(value,))

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",required=True,type=int)
    parser.add_argument("--data",type=Path,required=True)
    args=parser.parse_args()
    if not 1<=args.port<=65535:raise ValueError("Invalid local port")
    base=f"http://127.0.0.1:{args.port}/"
    import tkinter as tk
    if os.name=="nt":
        import ctypes
        try:ctypes.windll.user32.SetProcessDPIAware()
        except OSError:pass
    root=tk.Tk()
    root.title("Tenreisia")
    root.overrideredirect(True)
    root.attributes("-topmost",True)
    root.configure(background=COLOR)
    if os.name=="nt":
        root.attributes("-transparentcolor",COLOR)
    root.resizable(False,False)
    size_name=read_size(args.data);size=SIZES[size_name]
    image_dir=Path(__file__).resolve().parent/"web"
    picture=tk.PhotoImage(file=str(image_dir/IMAGES[size_name]))
    label=tk.Label(root,image=picture,bg=COLOR,bd=0,highlightthickness=0,cursor="hand2")
    label.pack()
    root.update_idletasks()
    pos_path=args.data/"desktop-position.json"
    position=read_position(pos_path,screen_bounds(root),size)
    dragging=None
    checking=False
    settings=None
    def move(x,y):
        nonlocal position
        position=clamp_position(x,y,screen_bounds(root),size)
        x,y=position
        if os.name=="nt":
            import ctypes
            from ctypes import wintypes
            user32=ctypes.windll.user32
            user32.GetParent.argtypes=[wintypes.HWND];user32.GetParent.restype=wintypes.HWND
            user32.SetWindowPos.argtypes=[wintypes.HWND,wintypes.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_uint]
            hwnd=user32.GetParent(root.winfo_id()) or root.winfo_id()
            user32.SetWindowPos(hwnd,-2 if settings is not None and settings.winfo_exists() else -1,x,y,size,size,0x0010|0x0040)
        else:
            root.geometry(f"{size}x{size}+{max(0,x)}+{max(0,y)}")
    def close(return_to_site=False):
        try:save_position(pos_path,position)
        except OSError:pass
        root.destroy()
        if return_to_site:webbrowser.open(base,new=0)
    def open_chat():
        webbrowser.open(base+"?chat=1",new=0)
    def press(event):
        nonlocal dragging
        dragging=(event.x_root,event.y_root,position,False)
    def motion(event):
        nonlocal dragging
        if dragging is None:return
        x,y,original,moved=dragging
        dx,dy=event.x_root-x,event.y_root-y
        if not moved and abs(dx)+abs(dy)<8:return
        dragging=(x,y,original,True)
        move(original[0]+dx,original[1]+dy)
    def release(event):
        nonlocal dragging
        if dragging is None:return
        moved=dragging[3];dragging=None
        if moved:
            try:save_position(pos_path,position)
            except OSError:pass
        else:open_chat()
    label.bind("<ButtonPress-1>",press);label.bind("<B1-Motion>",motion);label.bind("<ButtonRelease-1>",release)
    def apply_size(value):
        nonlocal size_name,size,picture
        if value not in SIZES or value==size_name:return
        size_name=value;size=SIZES[value]
        picture=tk.PhotoImage(file=str(image_dir/IMAGES[value]))
        label.configure(image=picture)
        root.update_idletasks();move(*position)
    def open_settings(event=None):
        nonlocal settings
        if settings is not None and settings.winfo_exists():
            settings.lift();settings.focus_force();return
        settings=tk.Toplevel(root)
        settings.title("Настройки аватара")
        settings.configure(bg="#181922")
        settings.resizable(False,False)
        settings.attributes("-topmost",True)
        root.attributes("-topmost",False)
        width,height=390,300
        x=max(0,(root.winfo_screenwidth()-width)//2)
        y=max(0,(root.winfo_screenheight()-height)//2)
        settings.geometry(f"{width}x{height}+{x}+{y}")
        active=tk.StringVar(value=size_name)
        error=tk.StringVar()
        def dismiss():
            nonlocal settings
            if settings is not None and settings.winfo_exists():settings.destroy()
            settings=None;root.attributes("-topmost",True)
        def select():
            try:write_size(args.data,active.get());apply_size(active.get())
            except (OSError,sqlite3.Error):error.set("Не удалось сохранить размер.")
        def reset():
            b=screen_bounds(root);move(b[2]-size-22,b[3]-size-80)
            try:save_position(pos_path,position)
            except OSError:error.set("Не удалось сохранить положение.")
        tk.Label(settings,text="Аватар Тэнрейсии",bg="#181922",fg="#ead4af",font=("Segoe UI",15,"bold")).pack(pady=(17,12))
        row=tk.Frame(settings,bg="#181922");row.pack(pady=(0,12))
        for value,text in (("small","Маленький"),("normal","Обычный"),("large","Крупный")):
            tk.Radiobutton(row,text=text,value=value,variable=active,command=select,bg="#181922",fg="#eee9df",selectcolor="#4c3b25",activebackground="#292630",activeforeground="#e4be7d",font=("Segoe UI",10)).pack(side="left",padx=2)
        def action(text,command):
            tk.Button(settings,text=text,command=command,bg="#2c2932",fg="#ead4af",activebackground="#423831",activeforeground="#ead4af",relief="flat",font=("Segoe UI",10),padx=10,pady=5).pack(fill="x",padx=45,pady=3)
        action("Сбросить положение",reset)
        action("Вернуть на сайт",lambda:close(True))
        action("Закрыть аватар",close)
        tk.Label(settings,textvariable=error,bg="#181922",fg="#efb0ab",font=("Segoe UI",9)).pack()
        action("Готово",dismiss)
        settings.bind("<Escape>",lambda event:dismiss())
        settings.protocol("WM_DELETE_WINDOW",dismiss)
        settings.lift();settings.focus_force()
    label.bind("<Button-3>",open_settings)
    root.bind("<Escape>",lambda event:close())
    root.protocol("WM_DELETE_WINDOW",close)
    move(*position)
    root.update()
    # Readiness is local only; it is not permission to send any AI request.
    (args.data/"desktop-avatar.ready").write_text("ready",encoding="ascii")
    failures=0
    def poll():
        nonlocal checking,failures
        if checking:return
        checking=True
        def worker():
            try:
                req=urllib.request.Request(base,headers={"Accept":"text/html"})
                with urllib.request.urlopen(req,timeout=2) as res:
                    ok=res.status==200 and b'Tenreisia' in res.read(8192)
            except OSError:ok=False
            try:root.after(0,lambda:finished(ok))
            except (RuntimeError,tk.TclError):pass
        threading.Thread(target=worker,daemon=True).start()
    def finished(ok):
        nonlocal checking,failures
        checking=False;failures=0 if ok else failures+1
        if not dragging:apply_size(read_size(args.data))
        if failures>=2:close()
        else:root.after(3000,poll)
    root.after(3000,poll)
    root.mainloop()

if __name__=="__main__":main()
