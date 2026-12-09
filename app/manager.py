import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
import pathlib, json, time, threading, copy, queue, socket, secrets, urllib.request, urllib.error, os, sys
import core, engine, startsave, localdata, updater
from version import VERSION

C={'bg':'#151515','side':'#0e0e10','card':'#202022','raised':'#2b2b2f','edge':'#363438','text':'#f3f1f2','muted':'#aaa6aa','red':'#b8354e','hover':'#d44861','soft':'#46242c','green':'#85cbb0','warn':'#dfba88'}
FONT='Segoe UI' if os.name=='nt' else 'DejaVu Sans'
F=lambda n=10,w='normal':(FONT,n,w)

def rounded(canvas,x1,y1,x2,y2,r,**kw):
    r=max(0,min(r,(x2-x1)/2,(y2-y1)/2))
    return canvas.create_polygon(x1+r,y1,x2-r,y1,x2,y1,x2,y1+r,x2,y2-r,x2,y2,x2-r,y2,x1+r,y2,x1,y2,x1,y2-r,x1,y1+r,x1,y1,smooth=True,splinesteps=20,**kw)

class Button(tk.Canvas):
    def __init__(self,parent,text,command,*,accent=False,bg=None,nav=False):
        self.base=C['red'] if accent else C['raised']; self.hover=C['hover'] if accent else '#3a393e'; self.command=command; self.label=text; self.nav=nav; self.active=False; self.enabled=True; self.inside=False; self.parentbg=bg or parent.cget('bg')
        super().__init__(parent,bg=self.parentbg,highlightthickness=0,bd=0,height=42,width=max(110,len(text)*8+28),cursor='hand2',takefocus=True)
        self.bind('<Configure>',self.draw); self.bind('<Enter>',lambda e:self.over(True)); self.bind('<Leave>',lambda e:self.over(False)); self.bind('<Button-1>',lambda e:self.focus_set()); self.bind('<ButtonRelease-1>',lambda e:self.click() if 0<=e.x<self.winfo_width() and 0<=e.y<self.winfo_height() else None); self.bind('<Return>',lambda e:self.click()); self.bind('<space>',lambda e:self.click()); self.bind('<FocusIn>',self.draw); self.bind('<FocusOut>',self.draw)
    def over(self,b): self.inside=b; self.draw()
    def click(self):
        if self.enabled: self.command()
    def draw(self,event=None):
        self.delete('all'); w,h=self.winfo_width(),self.winfo_height(); fill=self.hover if self.inside else self.base
        if self.nav: fill=C['soft'] if self.active else ('#252427' if self.inside else self.parentbg)
        if not self.enabled: fill=C['card']
        rounded(self,1,1,w-1,h-1,12,fill=fill,outline=C['muted'] if self.focus_get()==self else fill)
        self.create_text(15 if self.nav else w/2,h/2,text=self.label,anchor='w' if self.nav else 'center',font=F(10,'bold' if self.active or not self.nav else 'normal'),fill=C['text'] if self.enabled else C['muted'])
    def set_enabled(self,b): self.enabled=b; self.draw()

class Card(tk.Canvas):
    def __init__(self,parent):
        super().__init__(parent,bg=parent.cget('bg'),bd=0,highlightthickness=0,height=60,width=120)
        self.body=tk.Frame(self,bg=C['card']); self.win=self.create_window(17,17,anchor='nw',window=self.body); self.shape=None
        self.bind('<Configure>',self.layout); self.body.bind('<Configure>',lambda e:self.after_idle(self.resize_height))
    def resize_height(self):
        if not self.winfo_exists(): return
        h=self.body.winfo_reqheight()+34
        if int(self.cget('height'))!=h: self.configure(height=h)
    def layout(self,e=None):
        w,h=self.winfo_width(),self.winfo_height(); self.itemconfigure(self.win,width=max(1,w-34))
        if self.shape: self.delete(self.shape)
        self.shape=rounded(self,1,1,w-1,h-1,18,fill=C['card'],outline=C['edge']); self.tag_lower(self.shape); self.resize_height()

def label(parent,text='',size=10,muted=False,bold=False,**kw):
    return tk.Label(parent,text=text,bg=parent.cget('bg'),fg=C['muted'] if muted else C['text'],font=F(size,'bold' if bold else 'normal'),anchor='w',justify='left',**kw)

def entry(parent,var):
    return tk.Entry(parent,textvariable=var,bg=C['raised'],fg=C['text'],insertbackground=C['text'],relief='flat',bd=8,font=F(),highlightthickness=1,highlightbackground=C['edge'],highlightcolor=C['red'])

def card(parent,title='',subtitle=''):
    a=Card(parent); b=a.body
    if title: label(b,title,13,bold=True).pack(fill='x',pady=(0,5))
    if subtitle: label(b,subtitle,10,muted=True,wraplength=620).pack(fill='x',pady=(0,12))
    return a,b

def duration(sec):
    sec=max(0,int(sec)); return f'{sec//3600} h {sec//60%60:02d} min' if sec>=3600 else f'{sec//60} min'

class App:
    def __init__(self,root):
        self.root=root; self.s=copy.deepcopy(core.STATE); self.player=0; self.remote=None; self.server=None; self.busy=False; self.net_busy=False; self.q=queue.Queue(); self.page=None; self.buttons={}; self.last_notes=self.s['notes']; self.notes_job=None; self.notes_dirty=False; self.note_pending=False; self.config_error=''; self.discovery={}; self.setup_dirty=False; self.config_confirmed=False; self.update_busy=False; self.update_check_busy=False
        try: self.cfg=engine.read_config(); self.config_confirmed=bool(self.cfg.get('confirmed_original',False))
        except Exception as e: self.cfg={}; self.config_error=str(e)
        root.title('Soul Link Manager · V'+VERSION); root.geometry('1220x820'); root.minsize(940,680); root.configure(bg=C['bg']); root.protocol('WM_DELETE_WINDOW',self.close)
        style=ttk.Style(root); style.theme_use('clam'); style.configure('Treeview',background=C['card'],fieldbackground=C['card'],foreground=C['text'],rowheight=34,borderwidth=0,font=F()); style.configure('Treeview.Heading',background=C['raised'],foreground=C['text'],relief='flat',font=F(10,'bold')); style.map('Treeview',background=[('selected',C['soft'])],foreground=[('selected',C['text'])]); style.configure('TCombobox',fieldbackground=C['raised'],background=C['raised'],foreground=C['text'],arrowcolor=C['text'],padding=6); style.map('TCombobox',fieldbackground=[('readonly',C['raised'])],foreground=[('readonly',C['text'])]); style.configure('Vertical.TScrollbar',background=C['raised'],troughcolor=C['bg'],bordercolor=C['bg'],arrowcolor=C['muted']); style.configure('Horizontal.TScrollbar',background=C['raised'],troughcolor=C['bg']); style.configure('TProgressbar',background=C['red'],troughcolor=C['raised'],bordercolor=C['card'],lightcolor=C['red'],darkcolor=C['red'])
        self.shell(); self.show('overview'); self.root.after(70,self.drain); self.root.after(1400,self.poll); self.root.after(1000,self.tick)
        if self.config_error: self.root.after(100,lambda:messagebox.showerror('Konfiguration',self.config_error,parent=root))
        if not self.config_confirmed: self.root.after(350,self.autodetect)
        self.root.after(800,self.check_update)
    def shell(self):
        side=tk.Frame(self.root,bg=C['side'],width=238); side.pack(side='left',fill='y'); side.pack_propagate(False); self.side=side
        brand=tk.Frame(side,bg=C['side']); brand.pack(fill='x',padx=20,pady=(26,24)); label(brand,'SOUL LINK',18,bold=True).pack(fill='x'); label(brand,'POKÉMON Y  /  V'+VERSION,9,muted=True).pack(fill='x',pady=(5,0))
        self.player_var=tk.StringVar(value=self.s['players'][0]); self.player_picker=ttk.Combobox(side,textvariable=self.player_var,values=self.s['players'],state='readonly'); self.player_picker.current(0); self.player_picker.pack(fill='x',padx=16,pady=(0,20)); self.player_picker.bind('<<ComboboxSelected>>',self.change_player)
        for k,t in [('overview','Übersicht'),('pairs','Soul Links'),('stats','Statistiken'),('randomizer','Randomizer'),('lobby','Lobby'),('notes','Notizen & Regeln')]:
            b=Button(side,t,lambda k=k:self.show(k),nav=True); b.pack(fill='x',padx=12,pady=3); self.buttons[k]=b
        bottom=tk.Frame(side,bg=C['side']); bottom.pack(side='bottom',fill='x',padx=16,pady=18); self.connection=label(bottom,'Lokal',10,muted=True); self.connection.pack(fill='x',pady=(0,10)); Button(bottom,'Run abschließen',self.reset).pack(fill='x'); self.update_status=label(bottom,'Version '+VERSION,9,muted=True,wraplength=202); self.update_status.pack(fill='x',pady=(12,5)); self.update_button=Button(bottom,'Update suchen',self.install_update); self.update_button.pack(fill='x'); label(bottom,'Nur Organisation · keine Spoiler',9,muted=True,wraplength=202).pack(fill='x',pady=(8,0))
        main=tk.Frame(self.root,bg=C['bg']); main.pack(side='left',fill='both',expand=True)
        head=tk.Frame(main,bg=C['bg']); head.pack(fill='x',padx=28,pady=(20,15)); self.title=label(head,'',23,bold=True); self.title.pack(side='left'); self.head_status=label(head,'',10,muted=True); self.head_status.pack(side='right')
        wrap=tk.Frame(main,bg=C['bg']); wrap.pack(fill='both',expand=True,padx=(24,12),pady=(0,16)); self.canvas=tk.Canvas(wrap,bg=C['bg'],highlightthickness=0,yscrollincrement=12); scroll=ttk.Scrollbar(wrap,orient='vertical',command=self.canvas.yview); self.canvas.configure(yscrollcommand=scroll.set); scroll.pack(side='right',fill='y'); self.canvas.pack(side='left',fill='both',expand=True); self.content=tk.Frame(self.canvas,bg=C['bg']); self.content_id=self.canvas.create_window(0,0,anchor='nw',window=self.content); self.canvas.bind('<Configure>',self.resize_content); self.content.bind('<Configure>',self.queue_scrollregion); self.root.bind_all('<MouseWheel>',self.wheel,add='+'); self.root.bind_all('<Button-4>',self.wheel,add='+'); self.root.bind_all('<Button-5>',self.wheel,add='+')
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
        if self.page=='randomizer' and hasattr(self,'vars'): self.capture_draft()
        self.page=page
        for k,b in self.buttons.items(): b.active=k==page; b.draw()
        for w in self.content.winfo_children(): w.destroy()
        self.title.config(text={'overview':'Übersicht','pairs':'Soul Links','stats':'Statistiken','randomizer':'Randomizer','lobby':'Lobby','notes':'Notizen & Regeln'}[page]); getattr(self,'build_'+page)(); self.canvas.yview_moveto(0); self.refresh_header()
    def refresh_header(self):
        self.head_status.config(text=f'Run {self.s["run"]}  ·  {self.s["players"][self.player]}'); self.player_picker.configure(values=self.s['players'],state='disabled' if self.server or self.remote else 'readonly'); self.player_picker.current(self.player)
        self.connection.config(text='Lobby verbunden' if self.remote else 'Lobby aktiv · Host' if self.server else 'Lokale Sitzung')
    def change_player(self,e=None): self.player=self.player_picker.current(); self.refresh_header()
    def metric(self,parent,title,value,sub='',color=None):
        a,b=card(parent); label(b,title,10,muted=True).pack(fill='x'); v=label(b,value,24,bold=True); v.pack(fill='x',pady=(5,3)); v.config(fg=color or C['text']); label(b,sub,9,muted=True).pack(fill='x'); return a
    def metrics(self,items):
        row=tk.Frame(self.content,bg=C['bg']); row.pack(fill='x',pady=(0,14));
        for i,item in enumerate(items):
            row.columnconfigure(i,weight=1,uniform='m'); self.metric(row,*item).grid(row=0,column=i,sticky='nsew',padx=(0 if i==0 else 6,0 if i==len(items)-1 else 6))
    def section(self,title,sub=''):
        if self.page=='randomizer':
            a=tk.Frame(self.content,bg=C['card'],highlightthickness=1,highlightbackground=C['edge']); a.pack(fill='x',pady=(0,14))
            b=tk.Frame(a,bg=C['card']); b.pack(fill='x',padx=17,pady=17)
            label(b,title,13,bold=True).pack(fill='x',pady=(0,5))
            if sub: label(b,sub,10,muted=True,wraplength=620).pack(fill='x',pady=(0,12))
            return b
        a,b=card(self.content,title,sub); a.pack(fill='x',pady=(0,14)); return b
    def actionrow(self,parent,items):
        f=tk.Frame(parent,bg=parent.cget('bg')); f.pack(fill='x',pady=(8,0));
        for t,fn,accent in items: Button(f,t,fn,accent=accent).pack(side='left',padx=(0,8),pady=2)
    def build_overview(self):
        s=self.s; team=sum(x['status']=='Team' for x in s['pairs']); deaths=sum(x['status']=='Tot' for x in s['pairs']); limit=6 if min(s['badges'])>=8 else 4
        self.metrics([('Versuch',str(s['run']),'Aktueller Run','#f18da0'),('Teampaare',f'{team} / {limit}','Dokumentiert',None),('Verlorene Paare',str(deaths),'Aktueller Run','#f18da0')])
        b=self.section('Euer Fortschritt','Nur manuell dokumentierter Fortschritt – keine Gegner- oder Kampfdaten.')
        for i in range(2):
            f=tk.Frame(b,bg=C['card']); f.pack(fill='x',pady=(5,8)); label(f,s['players'][i],12,bold=True).pack(side='left'); label(f,f'{s["badges"][i]} / 10 Meilensteine  ·  '+('Bereit' if s['ready'][i] else 'Nicht bereit'),10,muted=True).pack(side='right'); bar=ttk.Progressbar(b,maximum=10,value=s['badges'][i]); bar.pack(fill='x',pady=(0,8))
        self.actionrow(b,[('Fortschritt eintragen',self.progress,False),('Bereit umschalten',lambda:self.act('ready'),False)])
        b=self.section('Schnellstart','Randomizer und Tracker bleiben bewusst getrennt, damit ein lokaler ROM-Reset nicht die gemeinsamen Daten löscht.')
        self.actionrow(b,[('Neuen Seed erstellen',lambda:self.show('randomizer'),True),('Encounter eintragen',self.encounter,False)])
        self.elapsed=label(b,'',10,muted=True); self.elapsed.pack(fill='x',pady=(14,0)); self.tick_label()
    def tree(self,parent,columns,height=8):
        f=tk.Frame(parent,bg=C['card']); f.pack(fill='x',pady=(3,8)); tree=ttk.Treeview(f,columns=[x[0] for x in columns],show='headings',selectmode='browse',height=height); vs=ttk.Scrollbar(f,orient='vertical',command=tree.yview); hs=ttk.Scrollbar(f,orient='horizontal',command=tree.xview); tree.configure(yscrollcommand=vs.set,xscrollcommand=hs.set); f.columnconfigure(0,weight=1); tree.grid(row=0,column=0,sticky='nsew'); vs.grid(row=0,column=1,sticky='ns'); hs.grid(row=1,column=0,sticky='ew');
        for k,t,w in columns: tree.heading(k,text=t); tree.column(k,width=w,minwidth=60,anchor='w')
        tree.tag_configure('Tot',foreground='#f18da0'); tree.tag_configure('Team',foreground=C['green']); return tree
    def build_pairs(self):
        b=self.section('Soul Link Paare','Gebiet identisch benennen. Shiny als eigenes Gebiet mit Zusatz „Shiny“ erfassen.')
        self.pair_tree=self.tree(b,[('area','Gebiet',155),('a',self.s['players'][0],145),('b',self.s['players'][1],145),('status','Status',100),('cause','Todesursache',200)],12)
        for i,x in enumerate(self.s['pairs']): self.pair_tree.insert('','end',iid=str(i),values=(x['area'],*x['mons'],x['status'],x['cause']),tags=(x['status'],))
        self.actionrow(b,[('Encounter eintragen',self.encounter,True),('Ins Team',lambda:self.status('Team'),False),('In die Box',lambda:self.status('Box'),False),('Paar gestorben',lambda:self.status('Tot'),False)])
    def build_stats(self):
        hist=self.s['history']; allruns=hist+[self.s]; dead=[x for h in allruns for x in h['pairs'] if x['status']=='Tot']; total=sum(h['duration'] for h in hist); wins=sum(h['result'].casefold()=='gewonnen' for h in hist)
        self.metrics([('Archivierte Runs',str(len(hist)),f'{wins} gewonnen',None),('Tote Paare',str(len(dead)),'Inklusive aktueller Run','#f18da0'),('Archivierte Dauer',duration(total),'Kalenderzeit, nicht aktive Spielzeit',None)])
        b=self.section('Run-Verlauf','Gemeinsamer Fortschritt: Minimum beider Spieler, bis zu zehn Meilensteine.')
        chart=tk.Canvas(b,bg=C['card'],height=190,highlightthickness=0); chart.pack(fill='x'); data=hist[-12:]+[self.s]
        def draw(e=None):
            chart.delete('all'); w=chart.winfo_width(); h=chart.winfo_height(); left=30; base=h-30; span=max(10,w-left-14); top=16
            for n in (0,2,4,6,8,10):
                y=base-(base-top)*n/10; chart.create_line(left,y,w-10,y,fill=C['edge']); chart.create_text(12,y,text=str(n),fill=C['muted'],font=F(8))
            step=span/max(1,len(data))
            for i,r in enumerate(data):
                val=min(r['badges']); x=left+step*(i+.5); height=(base-top)*val/10; bw=min(44,step*.55); rounded(chart,x-bw/2,base-max(2,height),x+bw/2,base,6,fill=C['red'] if r is self.s else '#68535a',outline=''); chart.create_text(x,base+15,text=f'#{r["run"]}',fill=C['muted'],font=F(8))
        chart.bind('<Configure>',draw)
        b=self.section('Weitere Kennzahlen')
        for text in [f'Bester gemeinsamer Fortschritt: {max(min(r["badges"]) for r in allruns)}/10',f'Längster archivierter Run: {duration(max([h["duration"] for h in hist] or [0]))}',f'Erfolgreiche Fangpaare: {sum(all(x["mons"]) and "FEHLGESCHLAGEN" not in x["mons"] for r in allruns for x in r["pairs"])}',*(f'Todesfälle ausgelöst durch {self.s["players"][i]}: {sum(x.get("death_player")==i for x in dead)}' for i in range(2))]: label(b,text,10).pack(fill='x',pady=3)
        b=self.section('Archiv & Friedhof'); self.hist_tree=self.tree(b,[('run','Run',65),('progress','Fortschritt',120),('dead','Tote Paare',100),('time','Dauer',130),('result','Ergebnis',150)],6)
        for i,h in enumerate(hist): self.hist_tree.insert('','end',iid=str(i),values=(h['run'],' / '.join(map(str,h['badges'])),sum(x['status']=='Tot' for x in h['pairs']),duration(h['duration']),h['result']))
        self.actionrow(b,[('Details / Friedhof',self.details,False),('Export JSON',self.export,False)])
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
        if not messagebox.askyesno('Vorlage zurücksetzen','Gespeicherte Startvorlage endgültig entfernen? Der aktuelle Spielstand, deine ROM und Statistiken bleiben unverändert.',parent=self.root): return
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
            if not messagebox.askyesno('Startpunkt bestätigen','Hast du in Pokémon Y unmittelbar vor der Starterwahl normal im Spiel gespeichert, noch keinen Starter gewählt und Azahar geschlossen? Die Vorlage wird außerhalb des Spielstandordners gespeichert.',parent=self.root):return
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
            if old.is_file() and not core.DATA.exists() and not self.s['pairs'] and not self.s['history'] and not self.remote and not self.server and messagebox.askyesno('Tracker übernehmen','Vorhandenen Tracker und Statistiken aus dieser Version ebenfalls übernehmen?',parent=self.root):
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
            c=engine.validate(self.cfg,create_output=True); c['confirmed_original']=True; engine.atomic_json(engine.CONFIG,c); self.cfg=c; self.setup_dirty=False
            self.vars['saveParent'].set(c['saveParent']); self.setup_dirty=False; self.update_fields(); self.announce('Einrichtung gespeichert.'); return True
        except Exception as e: self.error('Einrichtung',e); return False
    def generate(self):
        if self.busy: return
        if not self.save_setup(): return
        c=dict(self.cfg); target=pathlib.Path(c['saveParent'])/engine.TITLE_FOLDER
        mode=(' Danach wird deine Startvorlage' + (' mit 2 × 999 Superbonbons' if c.get('candy_stacks') else '') + ' eingesetzt.') if c.get('use_template') else ''
        if not messagebox.askyesno('Spielstand endgültig löschen?',f'Neue ROM erstellen und anschließend diesen Ordner dauerhaft löschen?\n\n{target}\n\nAzahar muss geschlossen sein. Keine Backups. Cheats bleiben unverändert.{mode}',parent=self.root): return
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
    def fingerprint(self):
        self.capture_draft()
        try:
            val=engine.fingerprint(self.cfg); self.root.clipboard_clear(); self.root.clipboard_append(val); messagebox.showinfo('Einstellungen',f'SHA-256 (kopiert):\n{val}\nVergleicht auch eure Randomizer-Versionen.',parent=self.root)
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
    def error(self,title,e): messagebox.showerror(title,str(e),parent=self.root)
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
        elif self.page in ('overview','pairs','stats'):
            old=self.canvas.yview()[0]; sel=self.pair_tree.selection() if self.page=='pairs' else self.hist_tree.selection() if self.page=='stats' else (); self.show(self.page); self.root.update_idletasks(); self.canvas.yview_moveto(old)
            tree=self.pair_tree if self.page=='pairs' else self.hist_tree if self.page=='stats' else None
            if tree and sel and tree.exists(sel[0]): tree.selection_set(sel[0])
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
        a=simpledialog.askstring('Encounter','Gebiet wie beim Partner eingeben:',parent=self.root)
        if a:
            n=simpledialog.askstring('Encounter','Pokémonname oder FEHLGESCHLAGEN:',parent=self.root)
            if n:self.act('encounter',area=a,name=n)
    def status(self,kind):
        sel=self.pair_tree.selection()
        if not sel: return messagebox.showinfo('Auswahl','Wähle ein Paar.',parent=self.root)
        cause=''
        if kind=='Tot':
            if not messagebox.askyesno('Tod bestätigen','Beide Pokémon endgültig als tot markieren?',parent=self.root):return
            cause=simpledialog.askstring('Todesursache','Ort / Ursache (optional):',parent=self.root) or ''
        self.act('status',index=int(sel[0]),status=kind,cause=cause)
    def progress(self):
        n=simpledialog.askinteger('Fortschritt','Orden 0–8, Top 4 = 9, Champion = 10',initialvalue=self.s['badges'][self.player],minvalue=0,maxvalue=10,parent=self.root)
        if n is not None:self.act('progress',value=n)
    def reset(self):
        if self.remote:return messagebox.showinfo('Lobby','Nur der Host kann abschließen.',parent=self.root)
        if self.server and not all(self.s['ready']):return messagebox.showinfo('Lobby','Beide Spieler müssen bereit sein.',parent=self.root)
        if messagebox.askyesno('Run abschließen','Tracker archivieren und neuen Tracker starten? ROM und Spielstand bleiben unverändert.',parent=self.root):
            result=simpledialog.askstring('Ergebnis','Gewonnen, verloren oder abgebrochen:',parent=self.root)
            if result:self.act('reset',result=result.strip())
    def name(self):
        n=simpledialog.askstring('Name','Dein Spielername:',initialvalue=self.s['players'][self.player],parent=self.root)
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
        addr=simpledialog.askstring('Host','IP des Hosts (LAN / privates VPN):',parent=self.root)
        if not addr:return
        token=simpledialog.askstring('Lobby-Code','Code des Hosts:',parent=self.root)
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
        if self.s['notes']!=self.last_notes and (auto or not messagebox.askyesno('Notizkonflikt','Partner hat Notizen geändert. Mit deiner Fassung überschreiben?',parent=self.root)):return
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
            updater.start_helper(work)
        except Exception as e:
            self.update_failed(e); return
        self.root.destroy()
    def close(self):
        if self.update_busy: return messagebox.showinfo('Update','Update läuft.',parent=self.root)
        if self.busy:return messagebox.showinfo('Randomizer','Die ROM-Erstellung läuft. Schließen ist erst nach Abschluss möglich.',parent=self.root)
        if self.page=='notes' and self.notes_dirty:
            self.save_notes();
            if self.notes_dirty or self.net_busy:return
        if self.net_busy:return messagebox.showinfo('Lobby','Eine Synchronisation läuft gerade.',parent=self.root)
        if self.server:self.server.shutdown(); self.server.server_close()
        self.root.destroy()

if __name__=='__main__':
    root=tk.Tk(); root.withdraw()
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
        messagebox.showerror('Programmstart',str(e),parent=root); root.destroy(); sys.exit(1)
