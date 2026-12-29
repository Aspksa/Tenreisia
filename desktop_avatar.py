"""Optional Windows desktop companion, with local shared appearance settings."""
from pathlib import Path
import argparse
import json
import math
import os
import sqlite3
import threading
import time
import urllib.request
import webbrowser
import avatar_preferences as prefs

SIZE=240
COLOR="#11121b"
PAD=6

def clamp_position(x,y,bounds,size=SIZE,visible=45):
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
    value=prefs.read_path(Path(data)/"tenreisia.sqlite3")["size"]
    return min(prefs.LEGACY,key=lambda k:abs(prefs.LEGACY[k]-value))

def write_size(data,value):
    if value not in prefs.LEGACY:raise ValueError("Invalid size")
    path=Path(data)/"tenreisia.sqlite3"
    prefs.save_path(path,{**prefs.read_path(path),"size":prefs.LEGACY[value]})

def asset_name(size):
    return {180:"empress-desktop-small.png",240:"empress-desktop.png",320:"empress-desktop-large.png"}.get(size,f"empress-desktop-{size}.png")

def system_motion_allowed():
    if os.name=="nt":
        try:
            import ctypes
            enabled=ctypes.c_int()
            if ctypes.windll.user32.SystemParametersInfoW(0x1042,0,ctypes.byref(enabled),0):
                return bool(enabled.value)
        except (OSError,AttributeError):pass
    return True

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
    root=tk.Tk();root.title("Tenreisia")
    root.overrideredirect(True);root.attributes("-topmost",True);root.configure(background=COLOR)
    if os.name=="nt":root.attributes("-transparentcolor",COLOR)
    root.resizable(False,False)
    db=args.data/"tenreisia.sqlite3"
    appearance=prefs.read_path(db);size=appearance["size"]
    image_dir=Path(__file__).resolve().parent/"web"
    picture=tk.PhotoImage(file=str(image_dir/asset_name(size)))
    canvas=tk.Canvas(root,bg=COLOR,bd=0,highlightthickness=0,width=size+2*PAD,height=size+2*PAD,cursor="hand2")
    canvas.pack()
    portrait=canvas.create_image(size/2+PAD,size/2+PAD,image=picture)
    particles=[]
    root.attributes("-alpha",appearance["opacity"]/100)
    root.update_idletasks()
    pos_path=args.data/"desktop-position.json"
    position=read_position(pos_path,screen_bounds(root),size+2*PAD)
    dragging=None;checking=False;settings=None;save_timer=None
    motion_supported=system_motion_allowed()
    def move(x,y):
        nonlocal position
        extent=size+2*PAD
        position=clamp_position(x,y,screen_bounds(root),extent)
        x,y=position
        if os.name=="nt":
            import ctypes
            from ctypes import wintypes
            user32=ctypes.windll.user32
            user32.GetParent.argtypes=[wintypes.HWND];user32.GetParent.restype=wintypes.HWND
            user32.SetWindowPos.argtypes=[wintypes.HWND,wintypes.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_uint]
            hwnd=user32.GetParent(root.winfo_id()) or root.winfo_id()
            user32.SetWindowPos(hwnd,-2 if settings is not None and settings.winfo_exists() else -1,x,y,extent,extent,0x0010|0x0040)
        else:root.geometry(f"{extent}x{extent}+{max(0,x)}+{max(0,y)}")
    def update_particles():
        count=math.ceil(appearance["particles"]*12/100)
        while len(particles)>count:canvas.delete(particles.pop())
        while len(particles)<count:
            item=canvas.create_oval(0,0,2,2,fill="#eac57b",outline="")
            canvas.tag_raise(item,portrait);particles.append(item)
    def apply_appearance(value):
        nonlocal appearance,size,picture
        value=prefs.validate(value)
        old_size=size
        appearance=value;size=value["size"]
        if old_size!=size:
            picture=tk.PhotoImage(file=str(image_dir/asset_name(size)))
            canvas.itemconfigure(portrait,image=picture)
            canvas.configure(width=size+2*PAD,height=size+2*PAD);canvas.coords(portrait,size/2+PAD,size/2+PAD)
            root.update_idletasks();move(*position)
        root.attributes("-alpha",value["opacity"]/100)
        update_particles()
    def animate():
        active=appearance["motion"] and motion_supported and dragging is None
        phase=time.monotonic() if active else 0
        center=size/2+PAD
        # The native window has a flat portrait. It breathes via gentle vertical motion;
        # the browser adds a separate masked hair effect.
        offset=math.sin(phase*2*math.pi/6.8)*1.6 if active else 0
        canvas.coords(portrait,center,center+offset)
        strength=appearance["particles"]/100
        for i,item in enumerate(particles):
            angle=i*2.399963;radius=size*(.41+(i%3)*.035)
            x=center+math.cos(angle)*radius
            y=center+math.sin(angle)*radius+(math.sin(phase*.9+i)*3 if active else 0)
            r=1+(i%3)*.35;canvas.coords(item,x-r,y-r,x+r,y+r)
            canvas.itemconfigure(item,fill="#ffe2a0" if strength>.5 and (not active or math.sin(phase+i)>.1) else "#b78b45")
        root.after(65 if active else 240,animate)
    def persist():
        nonlocal save_timer
        save_timer=None
        try:prefs.save_path(db,appearance)
        except (OSError,sqlite3.Error):pass
    def close(return_to_site=False):
        if save_timer is not None:
            root.after_cancel(save_timer);persist()
        try:save_position(pos_path,position)
        except OSError:pass
        root.destroy()
        if return_to_site:webbrowser.open(base,new=0)
    def open_chat():webbrowser.open(base+"?chat=1",new=0)
    def press(event):
        nonlocal dragging
        dragging=(event.x_root,event.y_root,position,False)
    def motion(event):
        nonlocal dragging
        if dragging is None:return
        x,y,original,moved=dragging;dx,dy=event.x_root-x,event.y_root-y
        if not moved and abs(dx)+abs(dy)<8:return
        dragging=(x,y,original,True);move(original[0]+dx,original[1]+dy)
    def release(event):
        nonlocal dragging
        if dragging is None:return
        moved=dragging[3];dragging=None
        if moved:
            try:save_position(pos_path,position)
            except OSError:pass
        else:open_chat()
    canvas.bind("<ButtonPress-1>",press);canvas.bind("<B1-Motion>",motion);canvas.bind("<ButtonRelease-1>",release)
    def open_settings(event=None):
        nonlocal settings
        if settings is not None and settings.winfo_exists():settings.lift();settings.focus_force();return
        settings=tk.Toplevel(root);settings.title("Настройки аватара");settings.configure(bg="#181922");settings.resizable(False,False)
        settings.attributes("-topmost",True);root.attributes("-topmost",False)
        width,height=390,465
        x=max(0,(root.winfo_screenwidth()-width)//2);y=max(0,(root.winfo_screenheight()-height)//2)
        settings.geometry(f"{width}x{height}+{x}+{y}")
        idx=tk.IntVar(value=prefs.SIZES.index(size));opacity=tk.IntVar(value=appearance["opacity"])
        particle=tk.IntVar(value=appearance["particles"]);moving=tk.BooleanVar(value=appearance["motion"])
        measure=tk.StringVar(value=f"{size} px")
        def changed(*unused):
            nonlocal save_timer
            value={"size":prefs.SIZES[idx.get()],"opacity":opacity.get(),"particles":particle.get(),"motion":bool(moving.get())}
            measure.set(f"{value['size']} px");apply_appearance(value)
            if save_timer is not None:root.after_cancel(save_timer)
            save_timer=root.after(220,persist)
        def dismiss():
            nonlocal settings
            if save_timer is not None:root.after_cancel(save_timer);persist()
            if settings is not None and settings.winfo_exists():settings.destroy()
            settings=None;root.attributes("-topmost",True)
        def reset():
            b=screen_bounds(root);move(b[2]-size-2*PAD-22,b[3]-size-2*PAD-80)
            try:save_position(pos_path,position)
            except OSError:pass
        tk.Label(settings,text="Аватар Тэнрейсии",bg="#181922",fg="#ead4af",font=("Segoe UI",15,"bold")).pack(pady=(15,5))
        tk.Label(settings,textvariable=measure,bg="#181922",fg="#e4be7d",font=("Segoe UI",10)).pack()
        def slider(title,var,lo,hi,show=True):
            tk.Scale(settings,label=title,variable=var,from_=lo,to=hi,orient="horizontal",length=310,showvalue=show,
                     bg="#181922",fg="#eee9df",troughcolor="#90754e",activebackground="#e4be7d",highlightthickness=0,
                     command=changed,font=("Segoe UI",10)).pack(pady=1)
        slider("Размер",idx,0,len(prefs.SIZES)-1,False);slider("Непрозрачность, %",opacity,30,100);slider("Золотые частицы, %",particle,0,100)
        tk.Checkbutton(settings,text="Плавное движение",variable=moving,command=changed,bg="#181922",fg="#eee9df",
                       selectcolor="#4c3b25",activebackground="#181922",activeforeground="#e4be7d",font=("Segoe UI",10)).pack(pady=6)
        def action(text,command):
            tk.Button(settings,text=text,command=command,bg="#2c2932",fg="#ead4af",activebackground="#423831",activeforeground="#ead4af",relief="flat",font=("Segoe UI",10),padx=10,pady=4).pack(fill="x",padx=45,pady=2)
        action("Сбросить положение",reset);action("Вернуть на сайт",lambda:close(True));action("Закрыть аватар",close);action("Готово",dismiss)
        settings.bind("<Escape>",lambda event:dismiss());settings.protocol("WM_DELETE_WINDOW",dismiss)
        settings.lift();settings.focus_force()
    canvas.bind("<Button-3>",open_settings);root.bind("<Escape>",lambda event:close());root.protocol("WM_DELETE_WINDOW",close)
    move(*position);update_particles();root.update();animate()
    (args.data/"desktop-avatar.ready").write_text("ready",encoding="ascii")
    failures=0
    def poll():
        nonlocal checking
        if checking:return
        checking=True
        def worker():
            try:
                req=urllib.request.Request(base,headers={"Accept":"text/html"})
                with urllib.request.urlopen(req,timeout=2) as res:ok=res.status==200 and b'Tenreisia' in res.read(8192)
            except OSError:ok=False
            try:root.after(0,lambda:finished(ok))
            except (RuntimeError,tk.TclError):pass
        threading.Thread(target=worker,daemon=True).start()
    def finished(ok):
        nonlocal checking,failures
        checking=False;failures=0 if ok else failures+1
        if not dragging and save_timer is None and (settings is None or not settings.winfo_exists()):
            new=prefs.read_path(db)
            if new!=appearance:apply_appearance(new)
        if failures>=2:close()
        else:root.after(3000,poll)
    root.after(3000,poll);root.mainloop()

if __name__=="__main__":main()
