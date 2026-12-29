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
import avatar_catalog as gallery
import avatar_monitors as displays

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
    displays.enable_dpi_awareness()
    root=tk.Tk();root.title("Tenreisia")
    root.overrideredirect(True);root.attributes("-topmost",True);root.configure(background=COLOR)
    if os.name=="nt":root.attributes("-transparentcolor",COLOR)
    root.resizable(False,False)
    db=args.data/"tenreisia.sqlite3"
    appearance=prefs.read_path(db)
    monitor_path=args.data/"desktop-monitors.json"
    monitor_positions=displays.read_positions(monitor_path)
    screens=displays.monitors(root)
    active_monitor=next((m for m in screens if m["id"]==monitor_positions["last"]),next((m for m in screens if m["primary"]),screens[0]))
    def render_size():
        n=displays.physical_size(appearance["size"],active_monitor["dpi"])
        return n
    size=render_size()
    image_dir=Path(__file__).resolve().parent/"web"
    picture=tk.PhotoImage(file=str(gallery.native_image(image_dir,args.data/"avatar-cache",appearance["pose"],size)))
    canvas=tk.Canvas(root,bg=COLOR,bd=0,highlightthickness=0,width=size+2*PAD,height=size+2*PAD,cursor="hand2")
    canvas.pack()
    portrait=canvas.create_image(size/2+PAD,size/2+PAD,image=picture)
    particles=[];petals=[];sparkles=[]
    working=False
    glow_items=[canvas.create_oval(0,0,0,0,outline="",width=2) for _ in range(9)]
    for item in glow_items:canvas.tag_lower(item,portrait)
    root.attributes("-alpha",appearance["opacity"]/100)
    root.update_idletasks()
    pos_path=args.data/"desktop-position.json"
    position=read_position(pos_path,screen_bounds(root),size+2*PAD)
    saved=monitor_positions["positions"].get(active_monitor["id"])
    if saved is not None:position=displays.from_normalized(saved,active_monitor["bounds"],size+2*PAD)
    else:
        active_monitor=displays.monitor_at(screens,position[0]+size/2,position[1]+size/2)
        new_size=render_size()
        if new_size!=size:
            size=new_size;picture=tk.PhotoImage(file=str(gallery.native_image(image_dir,args.data/"avatar-cache",appearance["pose"],size)))
            canvas.itemconfigure(portrait,image=picture);canvas.configure(width=size+2*PAD,height=size+2*PAD)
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
    def save_monitor_position():
        nonlocal monitor_positions
        try:
            save_position(pos_path,position)
            monitor_positions=displays.save_positions(monitor_path,monitor_positions,active_monitor,position,size+2*PAD)
        except OSError:pass
    def apply_appearance(value):
        nonlocal appearance,size,picture
        value=prefs.validate(value)
        old_size=size
        new_size=displays.physical_size(value["size"],active_monitor["dpi"])
        if old_size!=new_size or appearance["pose"]!=value["pose"]:
            new_picture=tk.PhotoImage(file=str(gallery.native_image(image_dir,args.data/"avatar-cache",value["pose"],new_size)))
            picture=new_picture;size=new_size
            canvas.itemconfigure(portrait,image=picture)
            canvas.configure(width=size+2*PAD,height=size+2*PAD);canvas.coords(portrait,size/2+PAD,size/2+PAD)
            root.update_idletasks();move(*position)
        appearance=value
        root.attributes("-alpha",value["opacity"]/100)
        update_particles()
        for collection,key,count,kind in ((petals,"petals",7,"petal"),(sparkles,"shimmer",5,"sparkle")):
            desired=count if value[key] else 0
            while len(collection)>desired:canvas.delete(collection.pop())
            while len(collection)<desired:
                item=canvas.create_polygon(0,0,1,1,0,2,fill="#eac57b",outline="")
                collection.append(item)
    def switch_monitor(m,restore=False):
        nonlocal active_monitor
        active_monitor=m
        apply_appearance(appearance)
        if restore:
            saved=monitor_positions["positions"].get(m["id"],[1,.9])
            move(*displays.from_normalized(saved,m["bounds"],size+2*PAD))
    def animate():
        active=appearance["motion"] and motion_supported and dragging is None
        phase=time.monotonic() if active else 0
        center=size/2+PAD
        # The native window has a flat portrait. It breathes via gentle vertical motion;
        # the browser adds a separate masked hair effect.
        offset=math.sin(phase*2*math.pi/(5.8 if appearance["float"] else 6.8))*(5 if appearance["float"] else 1.6) if active else 0
        canvas.coords(portrait,center,center+offset)
        strength=appearance["particles"]/100
        for i,item in enumerate(particles):
            angle=i*2.399963;radius=size*(.41+(i%3)*.035)
            x=center+math.cos(angle)*radius
            y=center+math.sin(angle)*radius+(math.sin(phase*.9+i)*3 if active else 0)
            r=1+(i%3)*.35;canvas.coords(item,x-r,y-r,x+r,y+r)
            canvas.itemconfigure(item,fill="#ffe2a0" if strength>.5 and (not active or math.sin(phase+i)>.1) else "#b78b45")
        for i,item in enumerate(glow_items):
            angle=i*2.399963;radius=size*.43
            x=center+math.cos(angle)*radius;y=center+math.sin(angle)*radius
            r=max(3,size*.017)+(math.sin(phase*2+i)*1.2 if active else 0)
            canvas.coords(item,x-r,y-r,x+r,y+r)
            canvas.itemconfigure(item,state="normal" if appearance["glow"] else "hidden",fill="#ac813d",outline="")
        for i,item in enumerate(petals):
            x=center+math.cos(i*2.399963)*size*.46+(math.sin(phase+i)*4 if active else 0)
            y=center+math.sin(i*2.399963)*size*.43+(math.sin(phase*.8+i)*5 if active else 0)
            r=max(2,size*.008);canvas.coords(item,x-r,y,x,y-r*2,x+r,y,x,y+r*2)
            canvas.itemconfigure(item,fill="#ffd893" if i%2 else "#d2a460")
        for i,item in enumerate(sparkles):
            x=center+(i%3-1)*size*.13;y=center+size*(.07+i*.06)+offset
            r=1.6 if not active else 1.3+max(0,math.sin(phase*2+i))*2
            canvas.coords(item,x-r,y,x,y-r,x+r,y,x,y+r)
            canvas.itemconfigure(item,fill="#fff2c6")
        if working and appearance["pulse"]:
            r=4+(3*max(0,math.sin(phase*4)) if active else 0)
            x=center+size*.40;y=center-size*.28
            canvas.coords(work_light,x-r,y-r,x+r,y+r)
            canvas.itemconfigure(work_light,state="normal")
        else:canvas.itemconfigure(work_light,state="hidden")
        root.after(65 if active else 240,animate)
    def persist():
        nonlocal save_timer
        save_timer=None
        try:prefs.save_path(db,appearance)
        except (OSError,sqlite3.Error):pass
    def close(return_to_site=False):
        if save_timer is not None:
            root.after_cancel(save_timer);persist()
        save_monitor_position()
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
        dragging=(x,y,original,True)
        if not appearance["locked"]:move(original[0]+dx,original[1]+dy)
    def release(event):
        nonlocal dragging
        if dragging is None:return
        moved=dragging[3];dragging=None
        if moved:
            if not appearance["locked"]:
                refreshed=displays.monitors(root)
                m=displays.monitor_at(refreshed,position[0]+size/2,position[1]+size/2)
                switch_monitor(m)
                save_monitor_position()
        else:open_chat()
    canvas.bind("<ButtonPress-1>",press);canvas.bind("<B1-Motion>",motion);canvas.bind("<ButtonRelease-1>",release)
    def open_settings(event=None):
        nonlocal settings
        if settings is not None and settings.winfo_exists():settings.lift();settings.focus_force();return
        settings=tk.Toplevel(root);settings.title("Настройки аватара");settings.configure(bg="#181922");settings.resizable(False,False)
        settings.attributes("-topmost",True);root.attributes("-topmost",False)
        from tkinter import ttk, simpledialog, messagebox
        l,t,r,b=active_monitor["bounds"]
        width,height=min(460,r-l-20),min(530,b-t-20)
        settings.geometry(f"{width}x{height}+{max(0,(r-l-width)//2)}+{max(0,(b-t-height)//2)}")
        if os.name=="nt":
            try:
                import ctypes
                from ctypes import wintypes
                settings.update_idletasks();u=ctypes.windll.user32
                u.GetParent.argtypes=[wintypes.HWND];u.GetParent.restype=wintypes.HWND
                u.SetWindowPos(u.GetParent(settings.winfo_id()) or settings.winfo_id(),-1,l+(r-l-width)//2,t+(b-t-height)//2,width,height,0x0040)
            except (OSError,AttributeError):pass
        style=ttk.Style(settings);style.theme_use("clam")
        style.configure("Imperial.TNotebook",background="#181922",borderwidth=0)
        style.configure("Imperial.TNotebook.Tab",background="#25232c",foreground="#d8c29a",padding=(10,8))
        style.map("Imperial.TNotebook.Tab",background=[("selected","#57432a")],foreground=[("selected","#fff0d4")])
        tk.Label(settings,text="Аватар Тэнрейсии",bg="#181922",fg="#ead4af",font=("Segoe UI",15,"bold")).pack(pady=(13,5))
        tabs=ttk.Notebook(settings,style="Imperial.TNotebook");tabs.pack(fill="both",expand=True,padx=12,pady=4)
        look,fx,behavior=[tk.Frame(tabs,bg="#181922") for _ in range(3)]
        for tab,label in zip((look,fx,behavior),("Внешность","Эффекты","Поведение")):tabs.add(tab,text=label)
        idx=tk.IntVar(value=prefs.SIZES.index(appearance["size"]));opacity=tk.IntVar(value=appearance["opacity"])
        particle=tk.IntVar(value=appearance["particles"]);moving=tk.BooleanVar(value=appearance["motion"])
        measure=tk.StringVar(value=f"{appearance['size']} px · {size} физических")
        options={key:tk.BooleanVar(value=appearance[key]) for key in ("glow","shimmer","petals","float","pulse","locked")}
        style_var=tk.StringVar(value="Выбрать стиль")
        profile_var=tk.StringVar(value="")
        profilebox=None
        pose_labels={p["label"]:p["id"] for p in gallery.CATALOG}
        pose_var=tk.StringVar(value=gallery.BY_ID[appearance["pose"]]["label"])
        def sync():
            pose_var.set(gallery.BY_ID[appearance["pose"]]["label"])
            idx.set(prefs.SIZES.index(appearance["size"]));opacity.set(appearance["opacity"]);particle.set(appearance["particles"]);moving.set(appearance["motion"])
            for key,var in options.items():var.set(appearance[key])
            measure.set(f"{appearance['size']} px · {size} физических")
            if profilebox is not None:profilebox.configure(values=list(appearance["profiles"]))
        def changed(*unused):
            nonlocal save_timer
            value={**appearance,"pose":pose_labels[pose_var.get()],"size":prefs.SIZES[idx.get()],"opacity":opacity.get(),"particles":particle.get(),"motion":bool(moving.get()),**{key:bool(var.get()) for key,var in options.items()}}
            apply_appearance(value);measure.set(f"{value['size']} px · {size} физических")
            if save_timer is not None:root.after_cancel(save_timer)
            save_timer=root.after(220,persist)
        def dismiss():
            nonlocal settings
            if save_timer is not None:root.after_cancel(save_timer);persist()
            if settings is not None and settings.winfo_exists():settings.destroy()
            settings=None;root.attributes("-topmost",True)
        def reset():
            b=active_monitor["bounds"];move(*displays.from_normalized([1,.9],b,size+2*PAD));save_monitor_position()
        def slider(parent,title,var,lo,hi,show=True):
            tk.Scale(parent,label=title,variable=var,from_=lo,to=hi,orient="horizontal",length=310,showvalue=show,
                     bg="#181922",fg="#eee9df",troughcolor="#90754e",activebackground="#e4be7d",highlightthickness=0,
                     command=changed,font=("Segoe UI",10)).pack(pady=1)
        def check(parent,label,var):
            tk.Checkbutton(parent,text=label,variable=var,command=changed,bg="#181922",fg="#eee9df",
                           selectcolor="#4c3b25",activebackground="#181922",activeforeground="#e4be7d",font=("Segoe UI",10)).pack(anchor="w",padx=15)
        def label(parent,text):
            tk.Label(parent,text=text,bg="#181922",fg="#c7b9a2",font=("Segoe UI",10),wraplength=360).pack(pady=5)
        def action(parent,text,command):
            tk.Button(parent,text=text,command=command,bg="#2c2932",fg="#ead4af",activebackground="#423831",activeforeground="#ead4af",relief="flat",font=("Segoe UI",10),padx=10,pady=4).pack(fill="x",padx=20,pady=2)
        tk.Label(look,textvariable=measure,bg="#181922",fg="#e4be7d",font=("Segoe UI",10)).pack(pady=8)
        label(look,"Образ императрицы")
        posebox=ttk.Combobox(look,textvariable=pose_var,values=list(pose_labels),state="readonly");posebox.pack(fill="x",padx=15,pady=3)
        posebox.bind("<<ComboboxSelected>>",changed)
        slider(look,"Размер",idx,0,len(prefs.SIZES)-1,False);slider(look,"Непрозрачность, %",opacity,30,100)
        label(look,"PNG без потерь · масштаб под DPI монитора. HD / экономичный режим применяется в браузере.")
        labels={"Классический":"classic","Живой":"living","Императорский":"imperial","Магический":"magic"}
        combo=ttk.Combobox(fx,textvariable=style_var,values=list(labels),state="readonly");combo.pack(fill="x",padx=15,pady=5)
        def set_preset(event=None):
            value=prefs.PRESETS.get(labels.get(style_var.get()))
            if value:apply_appearance({**appearance,**value});sync();persist()
        combo.bind("<<ComboboxSelected>>",set_preset)
        slider(fx,"Золотые частицы",particle,0,100)
        check(fx,"Плавное движение",moving)
        for key,title in (("glow","Золотое сияние"),("shimmer","Искры на одежде"),("petals","Магические лепестки"),("float","Лёгкое парение"),("pulse","Импульс при работе ИИ")):check(fx,title,options[key])
        check(behavior,"Зафиксировать положение",options["locked"])
        current_screens=displays.monitors(root)
        monitor_labels={f"Экран {i+1} · {m['dpi']} DPI":m for i,m in enumerate(current_screens)}
        monitor_selection=tk.StringVar(value=next((k for k,m in monitor_labels.items() if m["id"]==active_monitor["id"]),""))
        monbox=ttk.Combobox(behavior,textvariable=monitor_selection,values=list(monitor_labels),state="readonly");monbox.pack(fill="x",padx=15,pady=5)
        def move_display(event=None):
            target=monitor_labels.get(monitor_selection.get())
            if target:
                save_monitor_position();switch_monitor(target,True);save_monitor_position();sync()
        monbox.bind("<<ComboboxSelected>>",move_display)
        label(behavior,"Мои профили")
        profilebox=ttk.Combobox(behavior,textvariable=profile_var,values=list(appearance["profiles"]),state="readonly");profilebox.pack(fill="x",padx=15)
        def save_profile():
            name=simpledialog.askstring("Профиль","Название:",parent=settings)
            if name is None:return
            name=name.strip();profiles=dict(appearance["profiles"])
            if name in profiles and not messagebox.askyesno("Профиль","Заменить профиль?",parent=settings):return
            profiles[name]=prefs.validate_appearance(appearance)
            try:apply_appearance({**appearance,"profiles":profiles})
            except ValueError as exc:messagebox.showerror("Профиль",str(exc),parent=settings);return
            persist();sync();profile_var.set(name)
        def load_profile():
            value=appearance["profiles"].get(profile_var.get())
            if value:apply_appearance({**appearance,**value});sync();persist()
        def remove_profile():
            name=profile_var.get()
            if name not in appearance["profiles"] or not messagebox.askyesno("Профиль","Удалить профиль?",parent=settings):return
            profiles=dict(appearance["profiles"]);profiles.pop(name)
            apply_appearance({**appearance,"profiles":profiles});persist();sync();profile_var.set("")
        for text,cmd in (("Сохранить профиль",save_profile),("Применить профиль",load_profile),("Удалить профиль",remove_profile),("Сбросить положение",reset),("Вернуть на сайт",lambda:close(True))):action(behavior,text,cmd)
        action(settings,"Готово",dismiss);action(settings,"Закрыть аватар",close)
        settings.bind("<Escape>",lambda event:dismiss());settings.protocol("WM_DELETE_WINDOW",dismiss)
        settings.lift();settings.focus_force()
    canvas.bind("<Button-3>",open_settings);root.bind("<Escape>",lambda event:close());root.protocol("WM_DELETE_WINDOW",close)
    work_light=canvas.create_oval(0,0,0,0,fill="#ffe4a0",outline="",state="hidden")
    move(*position);apply_appearance(appearance);root.update();animate()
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
        nonlocal checking,failures,working
        working=prefs.is_working(db)
        checking=False;failures=0 if ok else failures+1
        if not dragging and save_timer is None and (settings is None or not settings.winfo_exists()):
            new=prefs.read_path(db)
            current=displays.monitors(root)
            m=next((v for v in current if v["id"]==active_monitor["id"]),None)
            if m is None:
                m=displays.monitor_at(current,position[0]+size/2,position[1]+size/2);switch_monitor(m,True)
            elif m!=active_monitor:switch_monitor(m,True)
            if new!=appearance:apply_appearance(new)
        if failures>=2:close()
        else:root.after(3000,poll)
    root.after(3000,poll);root.mainloop()

if __name__=="__main__":main()
