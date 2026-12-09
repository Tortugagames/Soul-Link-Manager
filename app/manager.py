import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
import pathlib, json, time, threading, copy, queue, socket, secrets, urllib.request, urllib.error, os, sys
import core, engine, startsave, localdata, updater, desktop, design
import logging, datetime, re, base64, struct
import tkinter.font as tkfont
from version import VERSION

C=design.palette(desktop.prefs().get('theme','Crimson'))
FONT='Segoe UI' if os.name=='nt' else 'DejaVu Sans'
F=lambda n=10,w='normal':(FONT,n,w)

def rounded(canvas,x1,y1,x2,y2,r,**kw):
    r=max(0,min(r,(x2-x1)/2,(y2-y1)/2))
    return canvas.create_polygon(x1+r,y1,x2-r,y1,x2,y1,x2,y1+r,x2,y2-r,x2,y2,x2-r,y2,x1+r,y2,x1,y2,x1,y2-r,x1,y1+r,x1,y1,smooth=True,splinesteps=20,**kw)

class Button(tk.Canvas):
    def __init__(self,parent,text,command,*,accent=False,bg=None,nav=False,icon=None):
        self.accent=accent; self.icon=icon; self.compact=False; self.drawn=None; self.hover_amount=0.0; self.hover_job=None; self.base=C['red'] if accent else C['raised']; self.hover=C['hover'] if accent else C['edge']; self.command=command; self.label=text; self.nav=nav; self.active=False; self.enabled=True; self.inside=False; self.parentbg=bg or parent.cget('bg'); self.textfont=tkfont.Font(parent,font=F(10,'bold')); self.label_width=self.textfont.measure(text)
        super().__init__(parent,bg=self.parentbg,highlightthickness=0,bd=0,height=38 if nav else 42,width=max(110,self.label_width+32+(26 if icon else 0)),cursor='hand2',takefocus=True)
        self.bind('<Configure>',self.draw); self.bind('<Enter>',lambda e:self.over(True)); self.bind('<Leave>',lambda e:self.over(False)); self.bind('<Button-1>',lambda e:self.focus_set()); self.bind('<ButtonRelease-1>',lambda e:self.click() if 0<=e.x<self.winfo_width() and 0<=e.y<self.winfo_height() else None); self.bind('<Return>',lambda e:self.click()); self.bind('<space>',lambda e:self.click()); self.bind('<FocusIn>',self.draw); self.bind('<FocusOut>',self.draw)
    def over(self,b):
        self.inside=b
        if self.hover_job is not None:self.after_cancel(self.hover_job);self.hover_job=None
        self.animate_hover()
    def animate_hover(self):
        self.hover_job=None; target=1.0 if self.inside else 0.0
        self.hover_amount=min(1.0,self.hover_amount+.25) if target else max(0.0,self.hover_amount-.25)
        self.draw()
        if self.hover_amount!=target:self.hover_job=self.after(18,self.animate_hover)
    def destroy(self):
        if self.hover_job is not None:
            try:self.after_cancel(self.hover_job)
            except tk.TclError:pass
        super().destroy()
    def blend(self,a,b):
        return '#'+''.join(f'{round(int(a[i:i+2],16)*(1-self.hover_amount)+int(b[i:i+2],16)*self.hover_amount):02x}' for i in (1,3,5))
    def click(self):
        if self.enabled: self.command()
    def draw(self,event=None):
        w,h=self.winfo_width(),self.winfo_height(); signature=(w,h,self.label,self.hover_amount,self.active,self.enabled,self.compact,self.focus_get()==self)
        if signature==self.drawn:return
        self.drawn=signature; self.delete('all'); fill=self.blend(self.base,self.hover)
        if self.nav: fill=C['soft'] if self.active else self.blend(self.parentbg,C['navhover'])
        if not self.enabled: fill=C['card']
        rounded(self,1,1,w-1,h-1,13,fill=fill,outline=C['muted'] if self.focus_get()==self else fill)
        color=(C['accent_text'] if self.accent else C['text']) if self.enabled else C['muted']
        if self.icon:
            x=(w-20)/2 if self.compact else 13 if self.nav else max(8,(w-self.textfont.measure(self.label)-26)/2)
            design.draw_icon(self,self.icon,x,(h-20)/2,C['danger'] if self.nav and self.active else color,20)
        if not self.compact:
            self.create_text(42 if self.nav and self.icon else 15 if self.nav else w/2+(13 if self.icon else 0),h/2,text=self.label,anchor='w' if self.nav else 'center',font=F(10,'bold' if self.active or not self.nav else 'normal'),fill=color)

    def set_enabled(self,b): self.enabled=b; self.draw()

class Card(tk.Canvas):
    def __init__(self,parent):
        super().__init__(parent,bg=parent.cget('bg'),bd=0,highlightthickness=0,height=60,width=120)
        self.body=tk.Frame(self,bg=C['card']); self.win=self.create_window(17,17,anchor='nw',window=self.body); self.shape=None; self.last_size=None; self.height_job=None
        self.bind('<Configure>',self.layout); self.body.bind('<Configure>',self.queue_height)
    def queue_height(self,e=None):
        if self.height_job is None:self.height_job=self.after_idle(self.resize_height)
    def resize_height(self):
        self.height_job=None
        if not self.winfo_exists(): return
        h=self.body.winfo_reqheight()+34
        if int(self.cget('height'))!=h: self.configure(height=h)
    def destroy(self):
        if self.height_job is not None:
            try:self.after_cancel(self.height_job)
            except tk.TclError:pass
        super().destroy()
    def layout(self,e=None):
        w,h=self.winfo_width(),self.winfo_height()
        if (w,h)==self.last_size:return
        self.last_size=(w,h)
        if int(float(self.itemcget(self.win,'width')))!=max(1,w-34):self.itemconfigure(self.win,width=max(1,w-34))
        if self.shape: self.delete(self.shape)
        self.shape=rounded(self,1,1,w-1,h-1,20,fill=C['card'],outline=C['edge']); self.tag_lower(self.shape); self.queue_height()

def label(parent,text='',size=10,muted=False,bold=False,**kw):
    limit=kw.get('wraplength')
    widget=tk.Label(parent,text=text,bg=parent.cget('bg'),fg=C['muted'] if muted else C['text'],font=F(size,'bold' if bold else 'normal'),anchor='w',justify='left',**kw)
    if limit:
        def wrap(e):
            width=min(int(limit),max(40,e.width-4))
            if int(widget.cget('wraplength'))!=width:widget.configure(wraplength=width)
        widget.bind('<Configure>',wrap)
    return widget

def entry(parent,var):
    return tk.Entry(parent,textvariable=var,bg=C['raised'],fg=C['text'],insertbackground=C['text'],relief='flat',bd=8,font=F(),highlightthickness=1,highlightbackground=C['edge'],highlightcolor=C['red'])

def card(parent,title='',subtitle=''):
    a=Card(parent); b=a.body
    if title: label(b,title,13,bold=True).pack(fill='x',pady=(0,5))
    if subtitle: label(b,subtitle,10,muted=True,wraplength=620).pack(fill='x',pady=(0,12))
    return a,b

def duration(sec):
    sec=max(0,int(sec)); return f'{sec//3600} h {sec//60%60:02d} min' if sec>=3600 else f'{sec//60} min'

class Dialogs:
    def ask(self,title,message,parent,mode='info',initialvalue='',minvalue=None,maxvalue=None):
        result=[None]; win=tk.Toplevel(parent); win.withdraw(); win.title(title); win.configure(bg=C['bg']); win.transient(parent); win.resizable(False,False); desktop.set_icon(win)
        wrap,body=card(win); wrap.pack(fill='both',expand=True,padx=12,pady=12); wrap.configure(width=470)
        label(body,title,16,bold=True,wraplength=420).pack(fill='x',pady=(0,12)); label(body,str(message),11,wraplength=420).pack(fill='x',pady=(0,12))
        var=tk.StringVar(value=str(initialvalue)); field=None; err=None
        if mode in ('string','integer'):
            field=entry(body,var); field.pack(fill='x',pady=(0,6)); err=label(body,'',9,muted=True); err.pack(fill='x')
        def finish(accept=False):
            if accept and mode in ('string','integer'):
                value=var.get()
                if mode=='integer':
                    try:
                        value=int(value)
                        if (minvalue is not None and value<minvalue) or (maxvalue is not None and value>maxvalue):raise ValueError()
                    except ValueError:err.config(text=f'Bitte eine ganze Zahl zwischen {minvalue} und {maxvalue} eingeben.');return
                result[0]=value
            else:result[0]=bool(accept) if mode=='yesno' else None
            win.destroy()
        bar=tk.Frame(body,bg=C['card']);bar.pack(fill='x',pady=(8,0)); Button(bar,'Bestätigen' if mode=='yesno' else 'OK',lambda:finish(True),accent=True).pack(side='right');
        if mode in ('yesno','string','integer'):Button(bar,'Abbrechen',lambda:finish(False)).pack(side='right',padx=8)
        win.protocol('WM_DELETE_WINDOW',lambda:finish(False));win.bind('<Escape>',lambda e:finish(False));win.bind('<Return>',lambda e:finish(True) if mode!='yesno' else None)
        win.geometry(f'494x{250 if field is None else 310}');win.update_idletasks();height=max(190,body.winfo_reqheight()+60);win.geometry(f'494x{height}+{max(0,parent.winfo_rootx()+(parent.winfo_width()-494)//2)}+{max(0,parent.winfo_rooty()+(parent.winfo_height()-height)//2)}');win.deiconify();win.grab_set()
        if field:field.focus_set();field.select_range(0,'end')
        win.wait_window();return result[0]
    def askyesno(self,title,msg,*,parent):return self.ask(title,msg,parent,'yesno')
    def showinfo(self,title,msg,*,parent):return self.ask(title,msg,parent)
    def showerror(self,title,msg,*,parent):logging.error('%s: %s',title,msg);return self.ask(title,msg,parent)
    def askstring(self,title,msg,*,parent,initialvalue=''):return self.ask(title,msg,parent,'string',initialvalue)
    def askinteger(self,title,msg,*,parent,initialvalue=0,minvalue=None,maxvalue=None):return self.ask(title,msg,parent,'integer',initialvalue,minvalue,maxvalue)
DIALOG=Dialogs()

class App:
    def __init__(self,root):
        self.root=root; self.s=copy.deepcopy(core.STATE); self.player=0; self.remote=None; self.server=None; self.busy=False; self.net_busy=False; self.q=queue.Queue(); self.page=None; self.buttons={}; self.last_notes=self.s['notes']; self.notes_job=None; self.notes_dirty=False; self.note_pending=False; self.config_error=''; self.discovery={}; self.setup_dirty=False; self.config_confirmed=False; self.update_busy=False; self.update_check_busy=False
        try: self.cfg=engine.read_config(); self.config_confirmed=bool(self.cfg.get('confirmed_original',False))
        except Exception as e: self.cfg={}; self.config_error=str(e)
        self.appearance=desktop.prefs(); self.collapsed=bool(self.appearance.get('collapsed',False)); self.geometry_job=None; self.stats_player='Beide'; self.stats_period='Alle'; self.stats_run='Alle'; self.normal_geometry=None
        root.title(desktop.TITLE); root.geometry('1220x820'); root.minsize(850,650); root.configure(bg=C['bg']); root.protocol('WM_DELETE_WINDOW',self.close); desktop.set_icon(root)
        self.restore_geometry(); root.bind('<Configure>',self.queue_geometry,add='+')
        self.apply_styles()
        self.shell(); self.show('overview'); self.root.after(70,self.drain); self.root.after(1400,self.poll); self.root.after(1000,self.tick)
        if self.config_error: self.root.after(100,lambda:DIALOG.showerror('Konfiguration',self.config_error,parent=root))
        if not self.config_confirmed: self.root.after(350,self.autodetect)
        self.root.after(800,self.check_update)
        self.root.after(1000,self.setup_shortcut)
    def apply_styles(self):
        style=ttk.Style(self.root); style.theme_use('clam'); style.configure('Treeview',background=C['card'],fieldbackground=C['card'],foreground=C['text'],rowheight=34,borderwidth=0,font=F()); style.configure('Treeview.Heading',background=C['raised'],foreground=C['text'],relief='flat',font=F(10,'bold')); style.map('Treeview',background=[('selected',C['soft'])],foreground=[('selected',C['text'])]); style.configure('TCombobox',fieldbackground=C['raised'],background=C['raised'],foreground=C['text'],arrowcolor=C['text'],padding=6); style.map('TCombobox',fieldbackground=[('readonly',C['raised'])],foreground=[('readonly',C['text'])]); style.configure('Vertical.TScrollbar',background=C['raised'],troughcolor=C['bg'],bordercolor=C['bg'],arrowcolor=C['muted']); style.configure('Horizontal.TScrollbar',background=C['raised'],troughcolor=C['bg']); style.configure('TProgressbar',background=C['red'],troughcolor=C['raised'],bordercolor=C['card'],lightcolor=C['red'],darkcolor=C['red'])

        style.configure('TCombobox',bordercolor=C['edge'],lightcolor=C['edge'],darkcolor=C['edge'],selectbackground=C['raised'],selectforeground=C['text']); style.configure('Vertical.TScrollbar',width=9,relief='flat',lightcolor=C['bg'],darkcolor=C['bg'],bordercolor=C['bg']); style.layout('Vertical.TScrollbar',[('Vertical.Scrollbar.trough',{'sticky':'ns','children':[('Vertical.Scrollbar.thumb',{'expand':'1','sticky':'nswe'})]})]); style.map('Vertical.TScrollbar',background=[('active',C['muted'])]); style.configure('Horizontal.TScrollbar',lightcolor=C['bg'],darkcolor=C['bg'],bordercolor=C['bg'])

    def shell(self):
        side=tk.Frame(self.root,bg=C['side'],width=238); side.pack(side='left',fill='y'); side.pack_propagate(False); self.side=side
        brand=tk.Frame(side,bg=C['side']); brand.pack(fill='x',padx=12,pady=(14,8)); raw=base64.b64decode(desktop.ICON_DATA); _,_,_,_,_,_,length,offset=struct.unpack_from('<BBBBHHII',raw,6+16); self.brand_image=tk.PhotoImage(data=base64.b64encode(raw[offset:offset+length])); self.brand_icon=tk.Label(brand,image=self.brand_image,bg=C['side'],bd=0); self.brand_icon.pack(side='left',padx=(3,6)); self.brand=label(brand,'Soul Link',15,bold=True); self.brand.pack(side='left'); self.toggle=Button(brand,'',self.toggle_sidebar,nav=True,icon='menu'); self.toggle.configure(width=38,height=38); self.toggle.compact=True; self.toggle.pack(side='right')
        self.version_label=label(side,'POKÉMON Y  /  V'+VERSION,9,muted=True); self.version_label.pack(fill='x',padx=20,pady=(0,10))
        self.player_var=tk.StringVar(value=self.s['players'][self.player]); self.player_picker=ttk.Combobox(side,textvariable=self.player_var,values=self.s['players'],state='readonly'); self.player_picker.current(self.player); self.player_picker.pack(fill='x',padx=16,pady=(0,8)); self.player_picker.bind('<<ComboboxSelected>>',self.change_player)
        self.nav_frame=tk.Frame(side,bg=C['side']); self.nav_frame.pack(fill='x')
        for k,t,ic in design.NAV:
            b=Button(self.nav_frame,t,lambda k=k:self.show(k),nav=True,icon=ic); b.pack(fill='x',padx=10,pady=1); self.buttons[k]=b
        bottom=tk.Frame(side,bg=C['side']); bottom.pack(side='bottom',fill='x',padx=12,pady=10); self.bottom=bottom; self.connection=label(bottom,'Lokal',10,muted=True); self.connection.pack(fill='x',pady=(0,8)); self.reset_button=Button(bottom,'Run abschließen',self.reset,icon='check'); self.reset_button.pack(fill='x'); self.update_status=label(bottom,'Version '+VERSION,9,muted=True,wraplength=202); self.update_status.pack(fill='x',pady=(10,5)); self.update_button=Button(bottom,'Update suchen',self.install_update,icon='refresh'); self.update_button.pack(fill='x'); self.no_spoilers=label(bottom,'Nur Organisation · keine Spoiler',9,muted=True,wraplength=202); self.no_spoilers.pack(fill='x',pady=(8,0))
        self.nav_frame.pack_configure(after=bottom); self.set_sidebar(self.collapsed,save=False)
        main=tk.Frame(self.root,bg=C['bg']); main.pack(side='left',fill='both',expand=True)
        head=tk.Frame(main,bg=C['bg']); head.pack(fill='x',padx=28,pady=(20,15)); self.title=label(head,'',23,bold=True); self.title.pack(side='left'); self.head_status=label(head,'',10,muted=True); self.head_status.pack(side='right')
        wrap=tk.Frame(main,bg=C['bg']); wrap.pack(fill='both',expand=True,padx=(24,12),pady=(0,16)); self.canvas=tk.Canvas(wrap,bg=C['bg'],highlightthickness=0,yscrollincrement=12); scroll=ttk.Scrollbar(wrap,orient='vertical',command=self.canvas.yview); self.canvas.configure(yscrollcommand=scroll.set); scroll.pack(side='right',fill='y'); self.canvas.pack(side='left',fill='both',expand=True); self.content=tk.Frame(self.canvas,bg=C['bg']); self.content_id=self.canvas.create_window(0,0,anchor='nw',window=self.content); self.canvas.bind('<Configure>',self.resize_content); self.content.bind('<Configure>',self.queue_scrollregion); self.root.bind_all('<MouseWheel>',self.wheel); self.root.bind_all('<Button-4>',self.wheel); self.root.bind_all('<Button-5>',self.wheel)
        foot=tk.Frame(main,bg=C['bg']); foot.pack(fill='x',padx=28,pady=(0,10)); self.toast=label(foot,'Bereit.',9,muted=True); self.toast.pack(side='left',fill='x',expand=True)
    def resize_content(self,e):
        if int(float(self.canvas.itemcget(self.content_id,'width')))!=e.width:
            self.canvas.itemconfigure(self.content_id,width=e.width)
        self.queue_scrollregion()
    def queue_scrollregion(self,e=None):
        if getattr(self,'scroll_job',None) is None: self.scroll_job=self.root.after_idle(self.update_scrollregion)
    def update_scrollregion(self):
        self.scroll_job=None
        box=self.canvas.bbox(self.content_id)
        if box: self.canvas.configure(scrollregion=box)
    def wheel(self,e):
        if isinstance(e.widget,(tk.Text,ttk.Treeview,ttk.Combobox)): return
        if str(e.widget).startswith(str(self.content)) or e.widget==self.canvas:
            if getattr(e,'delta',0):
                delta=-e.delta/120
            else: delta=-1 if getattr(e,'num',0)==4 else 1
            self.wheel_delta=getattr(self,'wheel_delta',0)+delta*3
            if getattr(self,'wheel_job',None) is None: self.wheel_job=self.root.after(16,self.flush_wheel)
            return 'break'
    def flush_wheel(self):
        self.wheel_job=None; steps=int(self.wheel_delta); self.wheel_delta-=steps
        if steps: self.canvas.yview_scroll(steps,'units')
    def announce(self,text): self.toast.config(text=str(text))
    def show(self,page):
        if self.update_busy: return
        if self.page=='notes' and self.note_pending:
            self.announce('Notizen werden synchronisiert.'); return
        if self.page=='notes' and self.notes_dirty:
            self.save_notes()
            if self.notes_dirty or self.net_busy: return
        if self.page=='randomizer' and hasattr(self,'vars'):
            self.capture_draft()
            if self.setup_dirty and self.config_confirmed and not self.busy:self.save_setup(quiet=True)
            if getattr(self,'field_job',None):self.root.after_cancel(self.field_job); self.field_job=None
        self.page=page
        for k,b in self.buttons.items(): b.active=k==page; b.draw()
        for w in self.content.winfo_children(): w.destroy()
        self.title.config(text={'overview':'Übersicht','pairs':'Soul Links','stats':'Statistiken','randomizer':'Randomizer','lobby':'Lobby','notes':'Notizen & Regeln','grave':'Friedhof','settings':'Einstellungen'}[page]); getattr(self,'build_'+page)(); self.canvas.yview_moveto(0); self.refresh_header()
    def refresh_header(self):
        self.head_status.config(text=f'Run {self.s["run"]}  ·  {self.s["players"][self.player]}'); self.player_picker.configure(values=self.s['players'],state='disabled' if self.server or self.remote else 'readonly'); self.player_picker.current(self.player)
        self.connection.config(text='Lobby verbunden' if self.remote else 'Lobby aktiv · Host' if self.server else 'Lokale Sitzung')
    def change_player(self,e=None): self.player=self.player_picker.current(); self.refresh_header()
    def metric(self,parent,title,value,sub='',color=None):
        a,b=card(parent); label(b,title,10,muted=True).pack(fill='x'); v=label(b,value,24,bold=True); v.pack(fill='x',pady=(5,3)); v.config(fg=color or C['text']); label(b,sub,9,muted=True,wraplength=230).pack(fill='x'); return a
    def metrics(self,items):
        row=tk.Frame(self.content,bg=C['bg']); row.pack(fill='x',pady=(0,8)); cards=[self.metric(row,*item) for item in items]; current=[0]
        def layout(e=None):
            cols=min(len(cards),max(1,row.winfo_width()//185))
            if cols==current[0]:return
            current[0]=cols
            for j in range(len(cards)):row.columnconfigure(j,weight=1 if j<cols else 0,uniform='m' if j<cols else '')
            for i,a in enumerate(cards):a.grid(row=i//cols,column=i%cols,sticky='nsew',padx=5,pady=5)
        row.bind('<Configure>',layout); layout()
    def section(self,title,sub=''):
        a,b=card(self.content,title,sub); a.pack(fill='x',pady=(0,14)); return b
    def actionrow(self,parent,items):
        f=tk.Frame(parent,bg=parent.cget('bg')); f.pack(fill='x',pady=(8,0)); buttons=[]; previous=[None]
        for t,fn,accent in items: buttons.append(Button(f,t,fn,accent=accent,icon='play' if t=='Pokémon starten' else 'shuffle' if t=='Neuen Seed erstellen' else None))
        def layout(e=None):
            width=f.winfo_width(); wanted=[int(button.cget('width')) for button in buttons]; positions=[]; x=0; row=0; col=0
            for i,w in enumerate(wanted):
                if x and x+w>width: row+=1; col=0; x=0
                positions.append((row,col)); x+=w+8; col+=1
            if positions==previous[0]:return
            previous[0]=positions
            for button,(r,c) in zip(buttons,positions):button.grid(row=r,column=c,sticky='w',padx=(0,8),pady=3)
        f.bind('<Configure>',layout); layout()
    def build_overview(self):
        s=self.s; team=sum(x['status']=='Team' for x in s['pairs']); deaths=sum(x['status']=='Tot' for x in s['pairs']); limit=6 if min(s['badges'])>=8 else 4
        label(self.content,'DEINE CHALLENGE',9,muted=True,bold=True).pack(fill='x',pady=(0,4)); label(self.content,f'Run #{s["run"]:02d}',26,bold=True).pack(fill='x',pady=(0,14))
        self.metrics([('Orden',f'{min(8,min(s["badges"]))} / 8','Gemeinsam',None),('Level-Cap',str(core.CAPS[min(9,min(s["badges"]))]) if min(s['badges'])<10 else '–','Vereinbarte Regel',None),('Teampaare',f'{team} / {limit}','Dokumentiert',None),('Verlorene Paare',str(deaths),'Aktueller Run',C['danger'])])
        b=self.section('Euer Fortschritt','Nur manuell dokumentierter Fortschritt – keine Gegner- oder Kampfdaten.')
        for i in range(2):
            f=tk.Frame(b,bg=C['card']); f.pack(fill='x',pady=(5,8)); label(f,s['players'][i],12,bold=True).pack(side='left'); label(f,f'{s["badges"][i]} / 10 Meilensteine  ·  '+('Bereit' if s['ready'][i] else 'Nicht bereit'),10,muted=True).pack(side='right'); bar=tk.Canvas(b,bg=C['card'],height=12,highlightthickness=0); bar.pack(fill='x',pady=(0,8)); bar.bind('<Configure>',lambda e,n=s['badges'][i]:self.progress_segments(e.widget,n))
        self.actionrow(b,[('Fortschritt eintragen',self.progress,False),('Bereit umschalten',lambda:self.act('ready'),False)])
        b=self.section('Schnellstart','Randomizer und Tracker bleiben bewusst getrennt, damit ein lokaler ROM-Reset nicht die gemeinsamen Daten löscht.')
        self.actionrow(b,[('Pokémon starten',self.quick_launch,True),('Neuen Seed erstellen',lambda:self.show('randomizer'),False),('Encounter eintragen',self.encounter,False)])
        self.elapsed=label(b,'',10,muted=True); self.elapsed.pack(fill='x',pady=(14,0)); self.tick_label()
    def progress_segments(self,canvas,value):
        canvas.delete('all'); w=canvas.winfo_width(); step=w/10
        for i in range(10):rounded(canvas,i*step+1,2,(i+1)*step-4,10,4,fill=C['red'] if i<value else C['edge'],outline='')
    def tree(self,parent,columns,height=8):
        f=tk.Frame(parent,bg=C['card']); f.pack(fill='x',pady=(3,8)); tree=ttk.Treeview(f,columns=[x[0] for x in columns],show='headings',selectmode='browse',height=height); vs=ttk.Scrollbar(f,orient='vertical',command=tree.yview); hs=ttk.Scrollbar(f,orient='horizontal',command=tree.xview); tree.configure(yscrollcommand=vs.set,xscrollcommand=hs.set); f.columnconfigure(0,weight=1); tree.grid(row=0,column=0,sticky='nsew'); vs.grid(row=0,column=1,sticky='ns'); hs.grid(row=1,column=0,sticky='ew');
        for k,t,w in columns: tree.heading(k,text=t); tree.column(k,width=w,minwidth=60,anchor='w')
        tree.tag_configure('Tot',foreground=C['danger']); tree.tag_configure('Team',foreground=C['green']); return tree
    def build_pairs(self):
        b=self.section('Soul Link Paare','Gebiet identisch benennen. Shiny als eigenes Gebiet mit Zusatz „Shiny“ erfassen.')
        self.pair_tree=self.tree(b,[('area','Gebiet',155),('a',self.s['players'][0],145),('b',self.s['players'][1],145),('status','Status',100),('cause','Todesursache',200)],12)
        for i,x in enumerate(self.s['pairs']): self.pair_tree.insert('','end',iid=str(i),values=(x['area'],*x['mons'],x['status'],x['cause']),tags=(x['status'],))
        self.actionrow(b,[('Encounter eintragen',self.encounter,True),('Ins Team',lambda:self.status('Team'),False),('In die Box',lambda:self.status('Box'),False),('Paar gestorben',lambda:self.status('Tot'),False)])
    def build_stats(self):
        allhist=self.s['history']; allruns=allhist+[self.s]; b=self.section('Challenge-Statistiken','Filter für dokumentierte Daten. Keine spielerischen Analysen.')
        filters=tk.Frame(b,bg=C['card']); filters.pack(fill='x'); selectors=[('Spieler','stats_player',['Beide','Spieler 1','Spieler 2']),('Zeitraum','stats_period',['Alle','7 Tage','30 Tage','90 Tage']),('Run','stats_run',['Alle']+[str(h['run']) for h in allruns])]
        for col,(caption,attr,options) in enumerate(selectors):
            if getattr(self,attr) not in options:setattr(self,attr,'Alle' if attr!='stats_player' else 'Beide')
            f=tk.Frame(filters,bg=C['card']); f.grid(row=0,column=col,sticky='ew',padx=5); filters.columnconfigure(col,weight=1); label(f,caption,9,muted=True).pack(fill='x'); var=tk.StringVar(value=getattr(self,attr)); cb=ttk.Combobox(f,textvariable=var,values=options,state='readonly',width=12); cb.pack(fill='x',pady=(4,0)); cb.bind('<<ComboboxSelected>>',lambda e,a=attr,v=var:self.filter_stats(a,v.get()))
        player=None if self.stats_player=='Beide' else int(self.stats_player[-1])-1
        def in_filter(h):
            if self.stats_run!='Alle' and str(h['run'])!=self.stats_run:return False
            if self.stats_period=='Alle':return True
            ts=h.get('ended',h.get('start'))
            return isinstance(ts,(float,int)) and ts>=time.time()-int(self.stats_period.split()[0])*86400
        hist=[h for h in allhist if in_filter(h)]; runs=[h for h in allruns if in_filter(h)]; dead=[x for h in runs for x in h['pairs'] if x['status']=='Tot']; selected=[x for x in dead if player is None or x.get('death_player')==player]; total=sum(h['duration'] for h in hist); wins=sum(h['result'].casefold()=='gewonnen' for h in hist)
        if self.stats_period!='Alle' and any('start' not in h and 'ended' not in h for h in allhist):label(b,'Ältere Runs ohne Datum sind nur unter „Alle“ sichtbar.',9,muted=True,wraplength=550).pack(fill='x',pady=(10,0))
        self.metrics([('Archivierte Runs',str(len(hist)),f'{wins} gewonnen',None),('Tote Paare' if player is None else 'Verursachte Tode',str(len(selected)),'Ausgewählte Runs',C['danger']),('Archivierte Dauer',duration(total),'Kalenderzeit, nicht aktive Spielzeit',None)])
        b=self.section('Fortschrittsentwicklung','Gemeinsames Minimum oder Fortschritt des ausgewählten Spielers.')
        chart=tk.Canvas(b,bg=C['card'],height=220,highlightthickness=0); chart.pack(fill='x'); data=runs[-24:]
        def progress(r):return min(r['badges']) if player is None else r['badges'][player]
        def draw(e=None):
            chart.delete('all'); w=chart.winfo_width(); h=chart.winfo_height(); left=31; base=h-30; span=max(10,w-left-14); top=20
            for n in (0,2,4,6,8,10):
                y=base-(base-top)*n/10; chart.create_line(left,y,w-10,y,fill=C['edge']); chart.create_text(12,y,text=str(n),fill=C['muted'],font=F(8))
            if not data:chart.create_text(w/2,h/2,text='Keine Runs im gewählten Filter',fill=C['muted'],font=F());return
            step=span/max(1,len(data)); points=[]
            for i,r in enumerate(data):
                x=left+step*(i+.5); y=base-(base-top)*progress(r)/10; points.extend((x,y))
                if len(data)<=12 or i%2==0:chart.create_text(x,base+15,text=f'#{r["run"]}',fill=C['muted'],font=F(8))
            if len(points)>2:chart.create_line(*points,fill=C['red'],width=3,joinstyle='round')
            for x,y in zip(points[::2],points[1::2]):chart.create_oval(x-4,y-4,x+4,y+4,fill=C['red'],outline=C['card'],width=1)
        chart.bind('<Configure>',draw)
        b=self.section('Verursachte Todesfälle'); counts=[sum(x.get('death_player')==i for x in dead) for i in range(2)]
        row=tk.Frame(b,bg=C['card']);row.pack(fill='x');label(row,f'{self.s["players"][0]} · {counts[0]}',11,bold=True).pack(side='left');label(row,f'{self.s["players"][1]} · {counts[1]}',11,bold=True).pack(side='right')
        split=tk.Canvas(b,bg=C['card'],height=22,highlightthickness=0);split.pack(fill='x',pady=(7,8))
        def split_draw(e=None):
            split.delete('all');w=split.winfo_width();rounded(split,1,3,w-1,19,8,fill=C['edge'],outline=''); n=sum(counts)
            if n:
                x=1+(w-2)*counts[0]/n
                if counts[0]:rounded(split,1,3,x,19,8,fill=C['red'],outline='')
                if counts[1]:rounded(split,x+1 if counts[0] else 1,3,w-1,19,8,fill=C['secondary_plot'],outline='')
        split.bind('<Configure>',split_draw)
        b=self.section('Weitere Kennzahlen')
        for text in [f'Bester Fortschritt: {max([progress(r) for r in runs] or [0])}/10',f'Längster archivierter Run: {duration(max([h["duration"] for h in hist] or [0]))}',f'Erfolgreiche Fangpaare: {sum(all(x["mons"]) and "FEHLGESCHLAGEN" not in x["mons"] for r in runs for x in r["pairs"])}']:label(b,text,10).pack(fill='x',pady=3)
        b=self.section('Run-Archiv'); self.hist_tree=self.tree(b,[('run','Run',65),('progress','Fortschritt',120),('dead','Tote Paare',100),('time','Dauer',130),('result','Ergebnis',150)],6)
        for i,h in enumerate(allhist):
            if in_filter(h):self.hist_tree.insert('','end',iid=str(i),values=(h['run'],' / '.join(map(str,h['badges'])),sum(x['status']=='Tot' for x in h['pairs']),duration(h['duration']),h['result']))
        self.actionrow(b,[('Details / Friedhof',self.details,False),('Export JSON (alle Runs)',self.export,False)])
    def filter_stats(self,attr,val):
        setattr(self,attr,val); self.show('stats')
    def build_lobby(self):
        b=self.section('Gemeinsame Lobby','Verwendet dasselbe LAN oder ein privates VPN (z. B. Tailscale). Keine öffentliche Portfreigabe.')
        self.lobby_label=label(b,getattr(self,'lobby_text','Keine Verbindung eingerichtet.'),10,wraplength=650); self.lobby_label.pack(fill='x',pady=8)
        self.actionrow(b,[('Lobby hosten',self.host,True),('Lobby beitreten',self.join,False),('Trennen',self.disconnect,False)])
        self.actionrow(b,[('Spielername ändern',self.name,False),('Lobby-Code kopieren',self.copy_code,False)])
    def build_notes(self):
        b=self.section('Gemeinsame Notizen','Änderungen werden automatisch gespeichert. Bei gleichzeitigem Bearbeiten wird ein Konflikt gemeldet.')
        self.notes=tk.Text(b,height=9,bg=C['raised'],fg=C['text'],insertbackground=C['text'],wrap='word',relief='flat',font=F(),padx=12,pady=12); self.notes.pack(fill='x'); self.notes.insert('1.0',self.s['notes']); self.last_notes=self.s['notes']; self.notes_dirty=False; self.notes.edit_modified(False); self.notes.bind('<<Modified>>',self.notes_changed); self.actionrow(b,[('Jetzt speichern',self.save_notes,False)])
        b=self.section('Challenge-Regeln'); rules=['K. o. bedeutet dauerhaft tot. Beide Pokémon eines Soul Links sind verloren.','Nur erster Encounter pro Gebiet; Fehlfang = Chance verloren.','Duplicate- und Shiny-Klausel.','Ein Heilitem pro Kampf.','Maximal vier Pokémon; Top 4: sechs.','Level-Caps gemäß vereinbartem Regelblatt.']
        for r in rules: label(b,'•  '+r,10,wraplength=660).pack(fill='x',pady=4)
        for i,cap in enumerate(core.CAPS): label(b,('Arena '+str(i+1) if i<8 else ['Top 4','Champion'][i-8])+f'  ·  Lv. {cap}',10,muted=True).pack(fill='x',pady=2)
    def build_randomizer(self):
        b=self.section('Neuen Seed generieren')
        self.job_status=label(b,getattr(self,'job_text','Bereit.'),10,muted=True,wraplength=650); self.job_status.pack(fill='x',pady=(3,6)); self.job_bar=ttk.Progressbar(b,maximum=100,value=getattr(self,'job_pct',0)); self.job_bar.pack(fill='x'); self.gen_button=Button(b,'Neuen Seed erstellen & Spielstand löschen',self.generate,accent=True); self.gen_button.pack(fill='x',pady=(12,5)); self.gen_button.set_enabled(not self.busy); self.actionrow(b,[('Pokémon Y starten',self.launch,False)])
        b=self.section('Schnellstart & Superbonbons')
        available=engine.TEMPLATE.is_file()
        self.template_enabled=tk.BooleanVar(value=available and self.cfg.get('use_template',False))
        self.candy_enabled=tk.BooleanVar(value=self.template_enabled.get() and bool(self.cfg.get('candy_stacks',2)))
        self.template_status=label(b,'',10,muted=True); self.template_status.pack(fill='x',pady=(0,8))
        options=tk.Frame(b,bg=C['card']); options.pack(fill='x',pady=(0,4))
        self.template_check=tk.Checkbutton(options,text='Direkt vor der Starterwahl starten',variable=self.template_enabled,bg=C['card'],fg=C['text'],activebackground=C['card'],activeforeground=C['text'],selectcolor=C['raised'],disabledforeground=C['muted'],font=F(),command=self.template_changed)
        self.template_check.pack(anchor='w',pady=2)
        self.candy_check=tk.Checkbutton(options,text='Superbonbons',variable=self.candy_enabled,bg=C['card'],fg=C['text'],activebackground=C['card'],activeforeground=C['text'],selectcolor=C['raised'],disabledforeground=C['muted'],font=F(),command=self.mark_draft)
        self.candy_check.pack(anchor='w',pady=2)
        self.actionrow(b,[('Aktuellen Spielstand als Vorlage übernehmen',self.import_template,True)])
        actions=tk.Frame(b,bg=C['card']); actions.pack(fill='x',pady=(4,0))
        Button(actions,'Andere main-Datei wählen',lambda:self.import_template(True)).pack(side='left',padx=(0,8),pady=2)
        self.template_reset=Button(actions,'Vorlage zurücksetzen',self.remove_template); self.template_reset.pack(side='left',pady=2)
        self.refresh_template_controls()
        b=self.section('Einrichtung','V3/V4/V2-Pfade können übernommen werden. Auto-Erkennung schlägt nur eindeutige Treffer vor; nicht erkennbare Pfade einfach einfügen.')
        self.vars={}; self.field_labels={}; self.setup_status=None; fields=[('jar','Randomizer ZX','PokeRandoZX.jar'),('rom','Originales Pokémon Y','Unrandomisierte, entschlüsselte .3ds / .cci / .cxi'),('settings','Einstellungen','Gespeicherte .rnqs aus dem Randomizer'),('output','ROM-Ausgabeordner','RandomizedSeed.cxi wird hier erstellt'),('saveParent','Azahar-Spielstandpfad','Explorer-Pfad aus „Spielstand-Speicherort öffnen“ einfügen'),('java','Java','java.exe'),('azahar','Azahar','azahar.exe')]
        self.actionrow(b,[('Automatisch suchen',self.autodetect,True),('Alte Einrichtung importieren',self.import_config,False)])
        self.detect_info=label(b,getattr(self,'detect_text',''),9,muted=True,wraplength=650); self.detect_info.pack(fill='x',pady=(8,2))
        for k,t,sub in fields:
            row=tk.Frame(b,bg=C['card']); row.pack(fill='x',pady=(9,1)); label(row,t,10,bold=True).pack(side='left'); l=label(row,'',9,muted=True); l.pack(side='right'); self.field_labels[k]=l
            label(b,sub,9,muted=True).pack(fill='x'); line=tk.Frame(b,bg=C['card']); line.pack(fill='x',pady=(3,0)); v=tk.StringVar(value=self.cfg.get(k,'')); self.vars[k]=v; entry(line,v).pack(side='left',fill='x',expand=True,padx=(0,8)); Button(line,'Auswählen',lambda k=k:self.browse(k)).pack(side='right'); v.trace_add('write',lambda *_, k=k:self.field_changed(k))
        self.confirm=tk.BooleanVar(value=self.config_confirmed); tk.Checkbutton(b,text='Ich bestätige: Die gewählte ROM ist mein unrandomisiertes Original.',variable=self.confirm,bg=C['card'],fg=C['text'],activebackground=C['card'],activeforeground=C['text'],selectcolor=C['raised'],font=F(),command=self.mark_draft).pack(anchor='w',pady=(12,4))
        self.auto_launch=tk.BooleanVar(value=self.cfg.get('auto_launch',True)); tk.Checkbutton(b,text='Azahar nach erfolgreicher Generierung automatisch starten',variable=self.auto_launch,bg=C['card'],fg=C['text'],activebackground=C['card'],activeforeground=C['text'],selectcolor=C['raised'],font=F(),command=self.mark_draft).pack(anchor='w')
        self.actionrow(b,[('Einrichtung speichern',self.save_setup,True),('Einstellungen vergleichen',self.fingerprint,False)])
        self.setup_status=label(b,'',10,muted=True,wraplength=650); self.setup_status.pack(fill='x',pady=(8,0))
        self.update_fields()
    def refresh_template_controls(self):
        available=engine.TEMPLATE.is_file()
        active=available and self.template_enabled.get()
        if not available: self.template_enabled.set(False)
        if not active: self.candy_enabled.set(False)
        self.template_check.configure(state='normal' if available and not self.busy else 'disabled')
        self.candy_check.configure(state='normal' if active and not self.busy else 'disabled')
        self.template_reset.set_enabled(available and not self.busy)
        if available and not engine.template_metadata().is_file():
            self.template_status.configure(text='Ältere Vorlage · Azahar-Metadaten werden beim Reset geprüft',fg=C['warn']); return
        self.template_status.configure(text=('Startvorlage gespeichert' if active else 'Startvorlage vorhanden · deaktiviert' if available else 'Keine Startvorlage gespeichert'),fg=C['green'] if active else C['muted'])
    def template_changed(self):
        self.refresh_template_controls(); self.mark_draft()
    def remove_template(self):
        if self.busy or not engine.TEMPLATE.is_file(): return
        if not DIALOG.askyesno('Vorlage zurücksetzen','Gespeicherte Startvorlage endgültig entfernen? Der aktuelle Spielstand, deine ROM und Statistiken bleiben unverändert.',parent=self.root): return
        try:
            engine.remove_start_template()
            self.cfg.update(use_template=False,candy_stacks=0)
            self.template_enabled.set(False); self.candy_enabled.set(False)
            self.refresh_template_controls(); self.announce('Startvorlage entfernt.')
            self.update_fields()
        except Exception as e: self.error('Startvorlage',e)
    def import_template(self,choose=False):
        if self.busy:return
        self.capture_draft()
        try:
            engine.assert_closed(self.cfg)
            if choose:
                selected=filedialog.askopenfilename(parent=self.root,title='Normal gespeicherte main-Datei vor der Starterwahl auswählen')
                if not selected:return
                source=pathlib.Path(selected)
            else:
                source=engine.save_parent(self.cfg.get('saveParent',''))/engine.TITLE_FOLDER/'data'/'00000001'/'main'
            if not DIALOG.askyesno('Startpunkt bestätigen','Hast du in Pokémon Y unmittelbar vor der Starterwahl normal im Spiel gespeichert, noch keinen Starter gewählt und Azahar geschlossen? Die Vorlage wird außerhalb des Spielstandordners gespeichert.',parent=self.root):return
            engine.import_start_template(self.cfg,source)
            self.template_enabled.set(True); self.refresh_template_controls(); self.mark_draft()
            self.save_setup()
        except Exception as e:self.error('Startvorlage',e)
    def field_changed(self,k):
        if k=='rom' and hasattr(self,'confirm'): self.confirm.set(False)
        self.mark_draft()
    def mark_draft(self):
        self.setup_dirty=True
        if self.page=='randomizer' and getattr(self,'setup_status',None) is not None:
            if getattr(self,'field_job',None): self.root.after_cancel(self.field_job)
            self.field_job=self.root.after(220,self.refresh_field_status)
    def refresh_field_status(self):
        self.field_job=None; self.update_fields()
        if self.page=='randomizer' and self.setup_dirty and self.confirm.get() and not self.busy:self.save_setup(quiet=True)
    def capture_draft(self):
        if self.page!='randomizer' or not hasattr(self,'vars'): return
        new={k:v.get().strip() for k,v in self.vars.items()}; self.cfg.update(new); self.cfg['auto_launch']=self.auto_launch.get(); self.cfg['use_template']=self.template_enabled.get(); self.cfg['candy_stacks']=2 if self.template_enabled.get() and self.candy_enabled.get() else 0; self.config_confirmed=self.confirm.get()
    def update_fields(self):
        if self.page!='randomizer' or getattr(self,'setup_status',None) is None: return
        for k,v in self.vars.items():
            value=v.get().strip(); status='Fehlt'
            if value:
                try:
                    p=engine.clean_path(value); status='Gefunden' if p.exists() else ('Wird erstellt' if k=='output' else 'Pfad prüfen')
                    if k=='saveParent': engine.save_parent(value); status='Erkannt'
                except Exception: status='Pfad prüfen'
            self.field_labels[k].config(text=status,fg=C['green'] if status in ('Gefunden','Erkannt') else C['warn'])
        self.setup_status.config(text='Änderungen noch nicht gespeichert.' if self.setup_dirty else 'Einrichtung gespeichert.' if engine.CONFIG.exists() else 'Bitte einmalig prüfen und speichern.')
    def browse(self,k):
        if self.busy: return
        if k in ('output','saveParent'): p=filedialog.askdirectory(parent=self.root,title='Ordner auswählen (Pfad kann auch direkt eingefügt werden)')
        else: p=filedialog.askopenfilename(parent=self.root,title='Datei auswählen',filetypes={'jar':[('Randomizer','*.jar')],'rom':[('3DS-ROM','*.3ds *.cci *.cxi')],'settings':[('Einstellungen','*.rnqs')],'java':[('Java','*.exe')],'azahar':[('Azahar','*.exe')]}[k]+[('Alle Dateien','*.*')])
        if p:
            self.vars[k].set(p)
            if k=='rom': self.confirm.set(False)
    def import_config(self):
        if self.busy: return
        p=filedialog.askopenfilename(parent=self.root,title='config.json aus V4, V1 oder V2 auswählen (ggf. internal öffnen)',filetypes=[('JSON','*.json')]);
        if not p: return
        try:
            folder=pathlib.Path(p).parent; folder=folder.parent if folder.name=='internal' else folder; imported=engine.read_config(folder)
            for k,v in self.vars.items(): v.set(imported.get(k,''))
            self.confirm.set(False); self.auto_launch.set(imported.get('auto_launch',True)); self.detect_text='Alte Pfade übernommen. Bitte Original-ROM und Spielstandpfad prüfen.'; self.detect_info.config(text=self.detect_text); self.mark_draft()
            old=folder/'tracker.json'
            if old.is_file() and not core.DATA.exists() and not self.s['pairs'] and not self.s['history'] and not self.remote and not self.server and DIALOG.askyesno('Tracker übernehmen','Vorhandenen Tracker und Statistiken aus dieser Version ebenfalls übernehmen?',parent=self.root):
                s=json.loads(old.read_text(encoding='utf-8-sig')); core.persist(s); core.STATE=s; self.s=copy.deepcopy(s); self.refresh_header()
        except Exception as e: self.error('Import',e)
    def autodetect(self):
        if getattr(self,'detect_busy',False) or self.busy: return
        if self.page=='randomizer': self.capture_draft()
        snapshot=dict(self.cfg); self.detect_busy=True; self.detect_text='Suche in üblichen Installations- und Downloadordnern …'; self.announce(self.detect_text)
        if self.page=='randomizer': self.detect_info.config(text=self.detect_text)
        self.worker(lambda:engine.discover(snapshot),self.detect_done,lambda e:self.detect_done((snapshot,{}),str(e)))
    def detect_done(self,result,error=None):
        self.detect_busy=False; found,candidates=result; self.discovery=candidates
        if self.page=='randomizer': self.capture_draft()
        for k,v in found.items():
            if not self.cfg.get(k) or (k in engine.KEYS and not engine.clean_path(self.cfg[k]).exists()):
                if v: self.cfg[k]=v
        if self.page=='randomizer':
            for k,v in self.vars.items():
                if self.cfg.get(k) and v.get()!=self.cfg[k]: v.set(self.cfg[k]); self.confirm.set(False) if k=='rom' else None
        amb=[k for k,vals in candidates.items() if len(vals)>1 and not self.cfg.get(k)]; self.detect_text=error or ('Mehrere Treffer für '+', '.join(amb)+'. Bitte dort selbst auswählen.' if amb else 'Suche abgeschlossen. Fehlende Pfade bitte ergänzen; Treffer vor dem Speichern prüfen.')
        self.announce(self.detect_text)
        if self.page=='randomizer': self.detect_info.config(text=self.detect_text); self.update_fields()
    def save_setup(self,quiet=False):
        if self.busy: return False
        self.capture_draft()
        try:
            if not self.config_confirmed: raise ValueError('Bitte bestätige zuerst, dass die ROM dein Original ist.')
            c=engine.validate(self.cfg,create_output=not quiet); c['confirmed_original']=True; engine.atomic_json(engine.CONFIG,c); self.cfg=c; self.setup_dirty=False
            if self.page=='randomizer' and self.vars['saveParent'].get()!=c['saveParent']: self.vars['saveParent'].set(c['saveParent'])
            self.setup_dirty=False; self.update_fields(); self.announce('Einrichtung gespeichert.'); return True
        except Exception as e:
            if not quiet:self.error('Einrichtung',e)
            return False
    def generate(self):
        if self.busy: return
        if not self.save_setup(): return
        c=dict(self.cfg); target=pathlib.Path(c['saveParent'])/engine.TITLE_FOLDER
        mode=(' Danach wird deine Startvorlage' + (' mit 2 × 999 Superbonbons' if c.get('candy_stacks') else '') + ' eingesetzt.') if c.get('use_template') else ''
        if not DIALOG.askyesno('Spielstand endgültig löschen?',f'Neue ROM erstellen und anschließend diesen Ordner dauerhaft löschen?\n\n{target}\n\nAzahar muss geschlossen sein. Keine Backups. Cheats bleiben unverändert.{mode}',parent=self.root): return
        self.busy=True; self.set_job(3,'Prüfe Voraussetzungen …'); self.gen_button.set_enabled(False); self.refresh_template_controls()
        def run():
            dest=engine.generate(c,lambda n,m:self.q.put((self.set_job,(n,m))))
            if c.get('auto_launch'):
                try: engine.launch(c); return str(dest),True,None
                except Exception as e: return str(dest),False,str(e)
            return str(dest),False,None
        self.worker(run,self.generated,self.job_error)
    def set_job(self,pct,text):
        self.job_pct=pct; self.job_text=text; self.announce(text)
        if self.page=='randomizer': self.job_bar.configure(value=pct); self.job_status.config(text=text)
    def generated(self,data):
        self.busy=False; dest,launched,err=data; self.set_job(100,'Neue ROM bereit. '+('Startvorlage eingesetzt. ' if self.cfg.get('use_template') else '')+('Azahar gestartet.' if launched else 'Azahar nicht gestartet.'));
        if self.page=='randomizer': self.gen_button.set_enabled(True); self.refresh_template_controls()
        if err: self.error('ROM fertig – Start fehlgeschlagen',err)
    def job_error(self,e):
        self.busy=False; self.set_job(0,str(e));
        if self.page=='randomizer': self.gen_button.set_enabled(True); self.refresh_template_controls()
        self.error('Randomizer',e)
    def launch(self):
        if self.busy: return
        if self.save_setup():
            self.worker(lambda:engine.launch(dict(self.cfg)),lambda _:self.announce('Azahar gestartet.'),lambda e:self.error('Azahar',e))
    def quick_launch(self):
        if self.busy:return
        if not self.config_confirmed or self.setup_dirty:
            self.show('randomizer'); self.announce('Bitte Einrichtung prüfen.'); return
        self.worker(lambda:engine.launch(dict(self.cfg)),lambda _:self.announce('Azahar gestartet.'),lambda e:self.error('Azahar',e))
    def setup_shortcut(self,force=False):
        def done(ok):
            if force:self.announce('Windows-Verknüpfung erstellt.' if ok else 'Windows-Funktion nicht verfügbar.')
        def failed(e):
            logging.warning('Startmenü: %s',e)
            if force:self.error('Windows-Verknüpfung',e)
        self.worker(lambda:desktop.install_shortcut(force),done,failed)
    def restore_geometry(self):
        g=self.appearance.get('geometry','')
        if isinstance(g,str) and re.fullmatch(r'\d+x\d+[+-]\d+[+-]\d+',g):
            # Keep at least the title bar reachable on the current primary screen.
            w,h,x,y=map(int,re.match(r'(\d+)x(\d+)([+-]\d+)([+-]\d+)',g).groups())
            sw,sh=self.root.winfo_screenwidth(),self.root.winfo_screenheight(); w=min(max(w,850),max(850,sw)); h=min(max(h,650),max(650,sh))
            if x+w<80 or x>sw-80 or y<0 or y>sh-60:x,y=20,20
            self.root.geometry(f'{w}x{h}{x:+d}{y:+d}'); self.normal_geometry=self.root.geometry()
        if self.appearance.get('maximized') and os.name=='nt':self.root.state('zoomed')
    def queue_geometry(self,e=None):
        if e is not None and e.widget!=self.root:return
        if self.root.state()=='normal':self.normal_geometry=self.root.geometry()
        if self.geometry_job is not None:self.root.after_cancel(self.geometry_job)
        self.geometry_job=self.root.after(500,self.persist_geometry)
    def persist_geometry(self):
        if self.geometry_job is not None:
            try:self.root.after_cancel(self.geometry_job)
            except tk.TclError:pass
            self.geometry_job=None
        if self.root.state()=='normal':self.normal_geometry=self.root.geometry()
        if self.normal_geometry:self.appearance['geometry']=self.normal_geometry
        self.appearance.update(collapsed=self.collapsed,maximized=self.root.state()=='zoomed')
        try:desktop.save_prefs(self.appearance)
        except OSError:logging.exception('Fenstereinstellungen')
    def toggle_sidebar(self):self.set_sidebar(not self.collapsed)
    def set_sidebar(self,collapsed,save=True):
        self.collapsed=collapsed; self.side.configure(width=68 if collapsed else 238)
        for b in [*self.buttons.values(),self.reset_button,self.update_button]:b.compact=collapsed; b.draw()
        if collapsed:
            self.brand_icon.pack_forget(); self.brand.pack_forget(); self.version_label.pack_forget(); self.player_picker.pack_forget(); self.connection.pack_forget(); self.update_status.pack_forget(); self.no_spoilers.pack_forget()
        else:
            self.brand_icon.pack(side='left',padx=(3,6),before=self.toggle); self.brand.pack(side='left',before=self.toggle); self.version_label.pack(fill='x',padx=20,pady=(0,10),before=self.nav_frame); self.player_picker.pack(fill='x',padx=16,pady=(0,14),before=self.nav_frame); self.connection.pack(fill='x',pady=(0,8),before=self.reset_button); self.update_status.pack(fill='x',pady=(10,5),before=self.update_button); self.no_spoilers.pack(fill='x',pady=(8,0))
        if save:self.persist_geometry()
    def set_theme(self,name):
        if name not in design.THEMES or self.busy or self.net_busy or getattr(self,'detect_busy',False) or self.update_check_busy:return
        self.appearance['theme']=name; self.persist_geometry(); C.clear(); C.update(design.palette(name)); self.root.configure(bg=C['bg']); self.apply_styles(); page=self.page
        for key in ('scroll_job','wheel_job'):
            job=getattr(self,key,None)
            if job is not None:self.root.after_cancel(job); setattr(self,key,None)
        update_text=self.update_status.cget('text'); update_button=self.update_button.label
        for w in self.root.winfo_children():w.destroy()
        self.buttons={}; self.page=None; self.shell(); self.show(page); self.update_ui(update_text,update_button); self.announce('Design gespeichert.')
    def build_settings(self):
        b=self.section('Erscheinungsbild','Wähle dein Design. Einstellungen werden automatisch auf diesem PC gespeichert.')
        for i,name in enumerate(design.THEMES):
            row=tk.Frame(b,bg=C['card']); row.pack(fill='x',pady=4); p=design.palette(name); sw=tk.Canvas(row,width=100,height=34,bg=C['card'],highlightthickness=0); sw.pack(side='left',padx=(0,12))
            for j,k in enumerate(('side','card','red')):rounded(sw,2+j*32,3,31+j*32,30,7,fill=p[k],outline=p['edge'])
            Button(row,name+('  ·  Aktiv' if name==self.appearance.get('theme','Crimson') else ''),lambda n=name:self.set_theme(n),accent=name==self.appearance.get('theme','Crimson')).pack(side='left',fill='x',expand=True)
        b=self.section('Windows-Integration','Startmenü und Suchleiste · konsolenloser Start · Soul-Ball-Icon')
        self.actionrow(b,[('Startmenü-Verknüpfung reparieren',lambda:self.setup_shortcut(True),True)])
        self.actionrow(b,[('Lokale Daten öffnen',self.open_data,False),('Randomizer-Einrichtung',lambda:self.show('randomizer'),False)])
        label(b,'Programmversion '+VERSION+'  ·  Lokale Einstellungen bleiben bei Updates erhalten.',9,muted=True,wraplength=600).pack(fill='x',pady=(12,0))
    def open_data(self):
        try:
            if os.name=='nt':os.startfile(str(localdata.DATA_DIR))
            else:self.announce(str(localdata.DATA_DIR))
        except OSError as e:self.error('Lokale Daten',e)
    def build_grave(self):
        b=self.section('Friedhof','Dokumentierte Todesfälle aus allen Versuchen, einschließlich des aktuellen Runs.')
        tree=self.tree(b,[('run','Run',65),('area','Gebiet',130),('a','Spieler 1',125),('b','Spieler 2',125),('player','Verursacher',110),('cause','Todesursache',180)],12)
        for h in reversed(self.s['history']+[self.s]):
            for x in h['pairs']:
                if x['status']!='Tot':continue
                idx=x.get('death_player'); tree.insert('','end',values=(h['run'],x['area'],*x['mons'],h['players'][idx] if idx in (0,1) else '–',x.get('cause','')),tags=('Tot',))
    def fingerprint(self):
        self.capture_draft()
        try:
            val=engine.fingerprint(self.cfg); self.root.clipboard_clear(); self.root.clipboard_append(val); DIALOG.showinfo('Einstellungen',f'SHA-256 (kopiert):\n{val}\nVergleicht auch eure Randomizer-Versionen.',parent=self.root)
        except Exception as e:self.error('Einstellungen',e)
    def worker(self,fn,ok,fail):
        def run():
            try: self.q.put((ok,(fn(),)))
            except Exception as e: self.q.put((fail,(e,)))
        threading.Thread(target=run,daemon=True).start()
    def drain(self):
        try:
            while True:
                fn,args=self.q.get_nowait(); fn(*args)
        except queue.Empty: pass
        finally: self.root.after(70,self.drain)
    def error(self,title,e):
        self.announce(str(e)); DIALOG.showerror(title,str(e),parent=self.root)
    def request(self,remote,op=None):
        url,token=remote; data=None if op is None else json.dumps(op).encode(); req=urllib.request.Request(url+'/state',data=data,headers={'Authorization':token,'Content-Type':'application/json'});
        try:
            with urllib.request.urlopen(req,timeout=3) as r: return json.load(r)
        except urllib.error.HTTPError as e: raise ValueError(json.load(e).get('error',str(e)))
    def act(self,kind,**kwargs):
        if self.update_busy: return False
        if self.net_busy: self.announce('Synchronisation läuft. Bitte erneut versuchen.'); return False
        op=dict(kind=kind,player=self.player,rev=self.s['rev'],**kwargs)
        if self.remote:
            remote=self.remote; self.net_busy=True
            if kind=='notes': self.note_pending=True
            def ok(n):
                self.net_busy=False; self.note_pending=False
                if kind=='notes' and self.page=='notes':
                    self.last_notes=n['notes']; self.notes_dirty=self.notes.get('1.0','end-1c')!=self.last_notes
                self.accept(n); self.announce('Synchronisiert.')
            def fail(e):
                self.net_busy=False; self.note_pending=False
                if kind=='notes' and self.page=='notes':
                    self.last_notes=self.s['notes']; self.notes_dirty=True
                self.error('Lobby-Aktion',e)
            self.worker(lambda:self.request(remote,op),ok,fail); return True
        try:
            with core.LOCK:
                if core.STATE['rev']!=self.s['rev']: self.accept(copy.deepcopy(core.STATE)); raise ValueError('Stand geändert. Bitte erneut versuchen.')
                n=core.apply(core.STATE,op); core.persist(n); core.STATE=n
            self.accept(copy.deepcopy(n)); return True
        except Exception as e:self.error('Aktion',e); return False
    def accept(self,n):
        prev=self.s; self.s=n; self.refresh_header()
        if self.page=='notes':
            if not self.notes_dirty:
                self.notes.delete('1.0','end'); self.notes.insert('1.0',n['notes']); self.notes.edit_modified(False); self.last_notes=n['notes']
            elif n['notes']!=self.last_notes: self.announce('Notizkonflikt: Bitte „Jetzt speichern“ wählen.')
        elif self.page=='pairs':
            if n['players']!=prev['players']:
                self.pair_tree.heading('a',text=n['players'][0]);self.pair_tree.heading('b',text=n['players'][1])
            if n['pairs']!=prev['pairs'] or n['run']!=prev['run']:
                for i,x in enumerate(n['pairs']):
                    iid=str(i); values=(x['area'],*x['mons'],x['status'],x['cause'])
                    if not self.pair_tree.exists(iid):self.pair_tree.insert('','end',iid=iid,values=values,tags=(x['status'],))
                    elif i>=len(prev['pairs']) or x!=prev['pairs'][i]:self.pair_tree.item(iid,values=values,tags=(x['status'],))
                for iid in self.pair_tree.get_children():
                    if int(iid)>=len(n['pairs']):self.pair_tree.delete(iid)
        elif self.page in ('overview','stats','grave') and any(n.get(k)!=prev.get(k) for k in ('run','pairs','badges','history','players','ready')):
            old=self.canvas.yview()[0]; sel=self.hist_tree.selection() if self.page=='stats' else (); self.show(self.page); self.root.update_idletasks(); self.canvas.yview_moveto(old)
            if self.page=='stats' and sel and self.hist_tree.exists(sel[0]):self.hist_tree.selection_set(sel[0])
        if n['run']==prev['run']:
            known={x['area'] for x in prev['pairs'] if x['status']=='Tot'}; new=[x['area'] for x in n['pairs'] if x['status']=='Tot' and x['area'] not in known]
            if new: self.root.bell(); self.announce('Soul Link verloren: '+', '.join(new))
    def poll(self):
        if self.remote and not self.net_busy:
            remote=self.remote; self.net_busy=True
            def ok(n):
                self.net_busy=False
                if self.remote!=remote:return
                if n['rev']!=self.s['rev'] or n['run']!=self.s['run']: self.accept(n)
                self.connection.config(text='Lobby verbunden')
            def fail(e): self.net_busy=False; self.connection.config(text='Verbindung unterbrochen')
            self.worker(lambda:self.request(remote),ok,fail)
        elif not self.remote:
            with core.LOCK: n=copy.deepcopy(core.STATE)
            if n['rev']!=self.s['rev']: self.accept(n)
        self.root.after(1400,self.poll)
    def tick_label(self):
        if self.page=='overview' and hasattr(self,'elapsed'): self.elapsed.config(text='Dauer seit Runstart: '+duration(time.time()-self.s['start']))
    def tick(self): self.tick_label(); self.root.after(1000,self.tick)
    def encounter(self):
        a=DIALOG.askstring('Encounter','Gebiet wie beim Partner eingeben:',parent=self.root)
        if a:
            n=DIALOG.askstring('Encounter','Pokémonname oder FEHLGESCHLAGEN:',parent=self.root)
            if n:self.act('encounter',area=a,name=n)
    def status(self,kind):
        sel=self.pair_tree.selection()
        if not sel: return DIALOG.showinfo('Auswahl','Wähle ein Paar.',parent=self.root)
        cause=''
        if kind=='Tot':
            if not DIALOG.askyesno('Tod bestätigen','Beide Pokémon endgültig als tot markieren?',parent=self.root):return
            cause=DIALOG.askstring('Todesursache','Ort / Ursache (optional):',parent=self.root) or ''
        self.act('status',index=int(sel[0]),status=kind,cause=cause)
    def progress(self):
        n=DIALOG.askinteger('Fortschritt','Orden 0–8, Top 4 = 9, Champion = 10',initialvalue=self.s['badges'][self.player],minvalue=0,maxvalue=10,parent=self.root)
        if n is not None:self.act('progress',value=n)
    def reset(self):
        if self.remote:return DIALOG.showinfo('Lobby','Nur der Host kann abschließen.',parent=self.root)
        if self.server and not all(self.s['ready']):return DIALOG.showinfo('Lobby','Beide Spieler müssen bereit sein.',parent=self.root)
        if DIALOG.askyesno('Run abschließen','Tracker archivieren und neuen Tracker starten? ROM und Spielstand bleiben unverändert.',parent=self.root):
            result=DIALOG.askstring('Ergebnis','Gewonnen, verloren oder abgebrochen:',parent=self.root)
            if result:self.act('reset',result=result.strip())
    def name(self):
        n=DIALOG.askstring('Name','Dein Spielername:',initialvalue=self.s['players'][self.player],parent=self.root)
        if n:self.act('name',value=n)
    def host(self):
        if self.update_busy: return
        if self.remote or self.server:return
        try:
            self.server=core.Server(('0.0.0.0',8765),core.Handler); self.server.token=secrets.token_urlsafe(18); threading.Thread(target=self.server.serve_forever,daemon=True).start(); self.player=0; ips=socket.gethostbyname_ex(socket.gethostname())[2]; self.lobby_text='Host-IP: '+', '.join(ips)+'\nPort 8765\nLobby-Code: '+self.server.token; self.copy_code(); self.show('lobby')
        except Exception as e:
            if self.server:self.server.server_close(); self.server=None
            self.error('Lobby',e)
    def copy_code(self):
        if self.server:self.root.clipboard_clear(); self.root.clipboard_append(self.server.token); self.announce('Lobby-Code kopiert.')
    def join(self):
        if self.update_busy: return
        if self.remote or self.server or self.net_busy:return
        addr=DIALOG.askstring('Host','IP des Hosts (LAN / privates VPN):',parent=self.root)
        if not addr:return
        token=DIALOG.askstring('Lobby-Code','Code des Hosts:',parent=self.root)
        if not token:return
        remote=('http://'+addr.strip()+':8765',token.strip()); self.net_busy=True
        def ok(n): self.net_busy=False; self.remote=remote; self.player=1; self.s=n; self.lobby_text='Verbunden mit '+addr; self.show('lobby')
        def fail(e): self.net_busy=False; self.error('Lobby',e)
        self.worker(lambda:self.request(remote),ok,fail)
    def disconnect(self):
        if self.net_busy:return
        if self.server:self.server.shutdown(); self.server.server_close(); self.server=None
        if self.remote:self.remote=None; self.s=copy.deepcopy(core.STATE)
        self.player=0; self.lobby_text='Keine Verbindung eingerichtet.'; self.show('lobby')
    def notes_changed(self,e=None):
        if not self.notes.edit_modified():return
        self.notes.edit_modified(False); self.notes_dirty=self.notes.get('1.0','end-1c')!=self.last_notes
        if self.notes_job:self.root.after_cancel(self.notes_job)
        self.notes_job=self.root.after(900,self.auto_notes)
    def auto_notes(self):
        self.notes_job=None
        if self.page=='notes' and self.notes_dirty and self.s['notes']==self.last_notes:
            if self.net_busy: self.notes_job=self.root.after(500,self.auto_notes)
            else: self.save_notes(auto=True)
    def save_notes(self,auto=False):
        if self.page!='notes' or not self.notes_dirty:return
        if self.s['notes']!=self.last_notes and (auto or not DIALOG.askyesno('Notizkonflikt','Partner hat Notizen geändert. Mit deiner Fassung überschreiben?',parent=self.root)):return
        if self.net_busy:self.announce('Notizen noch nicht gespeichert – bitte erneut versuchen.'); return
        val=self.notes.get('1.0','end-1c'); previous=self.last_notes; self.notes_dirty=False; self.last_notes=val
        if not self.act('notes',value=val): self.notes_dirty=True; self.last_notes=previous
    def details(self):
        sel=self.hist_tree.selection(); h=self.s['history'][int(sel[0])] if sel else self.s; win=tk.Toplevel(self.root); win.title('Friedhof / Run-Details'); win.geometry('680x480'); win.configure(bg=C['bg']); t=tk.Text(win,bg=C['card'],fg=C['text'],font=F(),wrap='word',padx=18,pady=18,relief='flat'); t.pack(fill='both',expand=True,padx=12,pady=12); lines=[]
        for x in h['pairs']:
            if x['status']=='Tot': lines.append(f'{x["area"]}: {" / ".join(x["mons"])} – {x.get("cause","")}')
        t.insert('1.0','\n'.join(lines) or 'Keine toten Paare.'); t.insert('end','\n\nNotizen:\n'+h['notes']); t.configure(state='disabled')
    def export(self):
        p=filedialog.asksaveasfilename(parent=self.root,defaultextension='.json',filetypes=[('JSON','*.json')]);
        if p:
            try: engine.atomic_json(pathlib.Path(p),self.s); self.announce('Statistiken exportiert.')
            except Exception as e:self.error('Export',e)
    def update_ui(self,text,button='Update suchen',enabled=True):
        self.update_status.config(text=text); self.update_button.label=button; self.update_button.set_enabled(enabled)
        if getattr(self,'update_dialog',None) is not None: self.update_dialog_status.config(text=text)
    def check_update(self):
        if self.update_busy or self.update_check_busy: return
        self.update_check_busy=True
        def ok(m):
            self.update_check_busy=False
            self.update_ui('V'+m['version']+' verfügbar' if m else 'V'+VERSION+' · Aktuell','Update installieren' if m else 'Update suchen')
        def fail(e):
            self.update_check_busy=False; self.update_ui('Update-Server nicht erreichbar','Update suchen')
        self.worker(updater.check,ok,fail)
    def install_update(self):
        if self.update_busy or self.update_check_busy: return
        if self.busy or getattr(self,'detect_busy',False): return self.announce('Bitte laufenden Randomizer-Vorgang abschließen.')
        if self.server or self.remote or self.net_busy: return self.announce('Bitte Lobby vor dem Update trennen.')
        if self.page=='notes' and self.notes_dirty:
            self.save_notes()
            if self.notes_dirty or self.net_busy: return
        if self.page=='randomizer': self.capture_draft()
        if self.setup_dirty:
            if self.page!='randomizer': self.show('randomizer')
            if not self.save_setup(): return
        self.update_busy=True; self.busy=True
        self.update_dialog=tk.Toplevel(self.root); self.update_dialog.title('Soul Link Manager · Update'); self.update_dialog.configure(bg=C['card']); self.update_dialog.resizable(False,False); self.update_dialog.transient(self.root); self.update_dialog.protocol('WM_DELETE_WINDOW',lambda:None)
        label(self.update_dialog,'Update',16,bold=True).pack(fill='x',padx=24,pady=(20,8)); self.update_dialog_status=label(self.update_dialog,'',10,muted=True,wraplength=310); self.update_dialog_status.pack(fill='x',padx=24,pady=(0,12)); bar=ttk.Progressbar(self.update_dialog,mode='indeterminate',length=310); bar.pack(padx=24,pady=(0,24)); bar.start(16); self.update_dialog.grab_set()
        self.update_ui('Suche nach neuer Version …','Update läuft …',False)
        def run():
            m=updater.check()
            if not m: return None
            self.q.put((self.update_ui,('Lade V'+m['version']+' herunter …','Update läuft …',False)))
            return updater.stage(m)
        self.worker(run,self.update_downloaded,self.update_failed)
    def dismiss_update_dialog(self):
        if getattr(self,'update_dialog',None) is not None:
            self.update_dialog.grab_release(); self.update_dialog.destroy(); self.update_dialog=None
    def update_failed(self,e):
        self.dismiss_update_dialog(); self.update_busy=False; self.busy=False; self.update_ui('Update fehlgeschlagen','Erneut versuchen'); self.error('Update',e)
    def update_downloaded(self,work):
        if work is None:
            self.dismiss_update_dialog(); self.update_busy=False; self.busy=False; self.update_ui('V'+VERSION+' · Aktuell'); self.announce('Keine neuere Version verfügbar.'); return
        try:
            self.persist_geometry(); updater.start_helper(work)
        except Exception as e:
            self.update_failed(e); return
        self.root.destroy()
    def close(self):
        if self.update_busy: return DIALOG.showinfo('Update','Update läuft.',parent=self.root)
        if self.busy:return DIALOG.showinfo('Randomizer','Die ROM-Erstellung läuft. Schließen ist erst nach Abschluss möglich.',parent=self.root)
        if self.page=='randomizer' and self.setup_dirty and self.confirm.get():self.save_setup(quiet=True)
        if self.page=='notes' and self.notes_dirty:
            self.save_notes();
            if self.notes_dirty or self.net_busy:return
        if self.net_busy:return DIALOG.showinfo('Lobby','Eine Synchronisation läuft gerade.',parent=self.root)
        if self.server:self.server.shutdown(); self.server.server_close()
        self.persist_geometry(); self.root.destroy()

if __name__=='__main__':
    desktop.init_logging()
    if not desktop.acquire_instance():sys.exit(0)
    root=tk.Tk(); root.withdraw()
    def callback_error(exc, value, tb):
        logging.error('UI-Fehler',exc_info=(exc,value,tb)); messagebox.showerror('Soul Link Manager',str(value),parent=root)
    root.report_callback_exception=callback_error
    def choose_old(options):
        if not options: return None
        if not messagebox.askyesno('Bisherige Einrichtung','Mehrere alte Installationen gefunden. Möchtest du deine bisherige Installation auswählen?',parent=root): return None
        p=filedialog.askdirectory(parent=root,title='Bisherigen Soul Link Manager Ordner auswählen')
        return pathlib.Path(p) if p else None
    try:
        localdata.prepare(choose=choose_old)
        core.STATE=core.load()
        root.deiconify(); App(root); root.update_idletasks()
        ready=os.environ.pop('SLM_UPDATE_READY',None)
        if ready: pathlib.Path(ready).write_text('ready',encoding='utf-8')
        root.mainloop()
    except Exception as e:
        logging.exception('Programmstart'); messagebox.showerror('Programmstart',str(e),parent=root); root.destroy(); sys.exit(1)
