"""Optional Windows desktop companion. Uses standard Tkinter, no installation."""
from pathlib import Path
import argparse
import json
import os
import threading
import urllib.request
import webbrowser

SIZE=180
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

def read_position(path,bounds):
    try:
        x,y=json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(x,(int,float)) or not isinstance(y,(int,float)):raise ValueError()
        return clamp_position(x,y,bounds)
    except (OSError,ValueError,TypeError,OverflowError):
        return clamp_position(bounds[2]-SIZE-22,bounds[3]-SIZE-80,bounds)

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
    picture=tk.PhotoImage(file=str(Path(__file__).resolve().parent/"web"/"empress-desktop.png"))
    label=tk.Label(root,image=picture,bg=COLOR,bd=0,highlightthickness=0,cursor="hand2")
    label.pack()
    root.update_idletasks()
    pos_path=args.data/"desktop-position.json"
    position=read_position(pos_path,screen_bounds(root))
    dragging=None
    checking=False
    def move(x,y):
        nonlocal position
        position=clamp_position(x,y,screen_bounds(root))
        x,y=position
        if os.name=="nt":
            import ctypes
            from ctypes import wintypes
            user32=ctypes.windll.user32
            user32.GetParent.argtypes=[wintypes.HWND];user32.GetParent.restype=wintypes.HWND
            user32.SetWindowPos.argtypes=[wintypes.HWND,wintypes.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_uint]
            hwnd=user32.GetParent(root.winfo_id()) or root.winfo_id()
            user32.SetWindowPos(hwnd,-1,x,y,SIZE,SIZE,0x0010|0x0040)
        else:
            root.geometry(f"{SIZE}x{SIZE}+{max(0,x)}+{max(0,y)}")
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
    menu=tk.Menu(root,tearoff=False)
    menu.add_command(label="Открыть чат",command=open_chat)
    menu.add_command(label="Вернуть на сайт",command=lambda:close(True))
    menu.add_separator();menu.add_command(label="Закрыть аватар",command=close)
    def popup(event):
        try:menu.tk_popup(event.x_root,event.y_root)
        finally:menu.grab_release()
    label.bind("<Button-3>",popup)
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
        if failures>=2:close()
        else:root.after(3000,poll)
    root.after(3000,poll)
    root.mainloop()

if __name__=="__main__":main()
