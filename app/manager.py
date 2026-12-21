import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
import pathlib, json, time, threading, copy, queue, socket, secrets, urllib.request, urllib.error, os, sys
import core, engine, startsave, localdata, updater, desktop, design, live
import lobbies, game_profiles
from v5_ui import V5LobbyMixin
from v5_simulator import SimulatorMixin
import logging, datetime, re, base64, struct, math
import tkinter.font as tkfont
from version import VERSION

C=design.palette(desktop.prefs().get('theme','Crimson'))
FONT='Segoe UI' if os.name=='nt' else 'Liberation Sans'
F=lambda n=10,w='normal':(FONT,max(1,round(n*1.12)),w)

def rounded(canvas,x1,y1,x2,y2,r,**kw):
    r=max(0,min(r,(x2-x1)/2,(y2-y1)/2))
    points=[]
    for cx,cy,start in ((x2-r,y1+r,-90),(x2-r,y2-r,0),(x1+r,y2-r,90),(x1+r,y1+r,180)):
        for step in range(9):
            theta=math.radians(start+step*90/8);points.extend((cx+r*math.cos(theta),cy+r*math.sin(theta)))
    return canvas.create_polygon(*points,**kw)

def surface(canvas,x1,y1,x2,y2,r,fill,top=None,edge=None,tag=None):
    """Cached antialiased raster edges; flat native widgets remain fully interactive."""
    w,h=round(x2-x1),round(y2-y1)
    if w<2 or h<2:return
    outer=canvas.cget('bg');key=(w,h,int(r),fill,top or fill,edge or fill,outer)
    root=canvas._root();cache=getattr(root,'_slm_surfaces',None)
    if cache is None:cache={};root._slm_surfaces=cache
    if key not in cache:
        cache[key]=tk.PhotoImage(master=root,data=base64.b64encode(design.panel_png(*key)))
        while len(cache)>32 or sum(k[0]*k[1] for k in cache)>6000000:
            if len(cache)<=1:break
            cache.pop(next(iter(cache)))
    image=cache[key];canvas._surface_image=image
    canvas.create_image(x1,y1,anchor='nw',image=image,tags=() if tag is None else (tag,))

class Ribbon(tk.Canvas):
    """Decorative header; Windows/Tk own the actual non-client frame and movement."""
    def __init__(self,parent,app):
        super().__init__(parent,height=68,bg=C['bg'],bd=0,highlightthickness=0)
        self.app=app;self.image=None;self.pill_image=None;self.drawn=None
        # No native message dispatch, mouse capture or custom move/resize loop.
        self.bind('<Configure>',self.paint)
    def paint(self,e=None):
        w,h=self.winfo_width(),self.winfo_height()
        if w<10 or h<10:return
        signature=(w,h,tuple(C.items()))
        if signature==self.drawn:return
        self.delete('all')
        self.image=tk.PhotoImage(master=self,data=base64.b64encode(design.ribbon_png(((w+63)//64)*64,h,C['bg'],C['red'])))
        self.create_image(0,0,image=self.image,anchor='nw')
        design.draw_icon(self,'pokeball',25,18,C['red'],32)
        self.create_text(70,h/2,text='Soul Link Manager',font=F(16,'bold'),fill=C['text'],anchor='w')
        x=70+tkfont.Font(self,font=F(16,'bold')).measure('Soul Link Manager')+20
        self.pill_image=tk.PhotoImage(master=self,data=base64.b64encode(design.panel_png(95,h-34,17,design.mix(C['side'],C['red'],.13),design.mix(C['side'],C['red'],.19),C['red'],None)));self.create_image(x,17,anchor='nw',image=self.pill_image)
        self.create_text(x+46,h/2,text='V'+VERSION,font=F(12,'bold'),fill=C['danger'])
        self.create_line(0,h-1,w,h-1,fill=C['edge'])
        self.drawn=signature

class Button(tk.Canvas):
    def __init__(self,parent,text,command,*,accent=False,bg=None,nav=False,icon=None):
        self.accent=accent; self.icon=icon; self.compact=False; self.drawn=None; self.hover_amount=0.0; self.hover_job=None; self.base=C['red'] if accent else C['raised']; self.hover=C['hover'] if accent else C['edge']; self.command=command; self.label=text; self.nav=nav; self.active=False; self.enabled=True; self.inside=False; self.parentbg=bg or parent.cget('bg'); self.fg_override=None; self.textfont=tkfont.Font(parent,font=F(13 if nav else 12,'bold')); self.label_width=self.textfont.measure(text)
        super().__init__(parent,bg=self.parentbg,highlightthickness=0,bd=0,height=design.BUTTON_HEIGHT,width=max(110,self.label_width+24+(30 if icon else 0)),cursor='hand2',takefocus=True)
        self.tip=None; self.tip_job=None; self.bind('<Configure>',self.draw); self.bind('<Enter>',lambda e:self.over(True)); self.bind('<Leave>',lambda e:self.over(False)); self.bind('<Button-1>',lambda e:self.focus_set()); self.bind('<ButtonRelease-1>',lambda e:self.click() if 0<=e.x<self.winfo_width() and 0<=e.y<self.winfo_height() else None); self.bind('<Return>',lambda e:self.click()); self.bind('<space>',lambda e:self.click()); self.bind('<FocusIn>',self.draw); self.bind('<FocusOut>',self.draw)
    def over(self,b):
        self.inside=b
        if self.hover_job is not None:self.after_cancel(self.hover_job);self.hover_job=None
        self.animate_hover()
        if self.tip_job is not None:self.after_cancel(self.tip_job);self.tip_job=None
        if self.tip is not None:self.tip.destroy();self.tip=None
        if b and self.compact and self.label:self.tip_job=self.after(550,self.show_tip)
    def show_tip(self):
        self.tip_job=None
        if not self.inside or not self.compact:return
        self.tip=tk.Toplevel(self);self.tip.overrideredirect(True);self.tip.geometry(f'+{self.winfo_rootx()+self.winfo_width()+8}+{self.winfo_rooty()+12}')
        tk.Label(self.tip,text=self.label,bg=C['raised'],fg=C['text'],font=F(10),padx=10,pady=6).pack()
    def animate_hover(self):
        self.hover_job=None; target=1.0 if self.inside else 0.0
        self.hover_amount=min(1.0,self.hover_amount+.25) if target else max(0.0,self.hover_amount-.25)
        self.draw()
        if self.hover_amount!=target:self.hover_job=self.after(18,self.animate_hover)
    def destroy(self):
        if self.tip_job is not None:self.after_cancel(self.tip_job)
        if self.tip is not None:self.tip.destroy();self.tip=None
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
        if self.nav:
            fill=design.mix(C['red'],C['side'],.30) if self.active else self.blend(self.parentbg,design.mix(self.parentbg,C['text'],.075))
        if not self.enabled:fill=design.mix(self.parentbg,C['card'],.65)
        if w<4 or h<4:return
        if not self.nav or self.active or self.hover_amount>0 or self.focus_get()==self:
            top=design.mix(fill,C['text'],.065 if not self.active else .10)
            border=C['muted'] if self.focus_get()==self and not self.active else design.mix(fill,C['red'],.26) if self.active or self.accent and self.enabled else design.mix(fill,C['text'],.045)
            surface(self,1,1,w-1,h-1,16,fill,top,border)
        color=(self.fg_override or (C['accent_text'] if self.accent or self.nav and self.active else C['text'])) if self.enabled else C['disabled']
        size=26 if self.nav else 23
        if self.compact:size=23
        if self.icon:
            x=(w-size)/2 if self.compact else 20 if self.nav else max(8,(w-self.textfont.measure(self.label)-size-10)/2)
            design.draw_icon(self,self.icon,x,(h-size)/2,color,size)
        if not self.compact:
            self.create_text(59 if self.nav and self.icon else 20 if self.nav else w/2+(16 if self.icon else 0),h/2,text=self.label,anchor='w' if self.nav else 'center',font=F(13 if self.nav else 12,'bold' if self.active or not self.nav else 'normal'),fill=color,width=max(1,w-(67 if self.nav and self.icon else 40 if self.icon else 20)))

    def set_enabled(self,b): self.enabled=b; self.configure(cursor='hand2' if b else 'arrow',takefocus=b); self.draw()

class SeedSpinner(tk.Canvas):
    """Real shaded sphere, eased rotation, foreground and background orbital wind."""
    def __init__(self,parent):
        super().__init__(parent,width=164,height=128,bg=parent.cget('bg'),bd=0,highlightthickness=0)
        self.job=None;self.started=0.0;self.frames={};self.image=None
    def start(self):
        if self.job is not None:return
        self.started=time.monotonic();self.frame()
    def stop(self):
        if self.job is not None:self.after_cancel(self.job);self.job=None
        self.delete('all');self.image=None
    def destroy(self):
        self.stop();super().destroy()
    def frame(self):
        self.job=None
        t=time.monotonic()-self.started;phase=t*math.tau/2.1
        angle=phase-.74*math.sin(phase);speed=(1-.74*math.cos(phase))/1.74
        x=82+2.5*math.sin(phase);y=56+3*math.cos(phase)
        self.delete('all')
        for j in range(8,0,-1):
            self.create_oval(x-35-j*2,111-j*.7,x+35+j*2,119+j*.7,fill=design.mix(C['card'],'#08090c',.06+(8-j)*.055),outline='')
        def wind(front):
            for k in range(3):
                rx=63-4*k;ry=21+5*k;tilt=-.31+.14*k
                start=phase*1.1+k*2.2;length=.8+1.5*speed
                for i in range(22):
                    a=start-length+length*i/22;b=start-length+length*(i+1)/22
                    if (math.sin((a+b)/2)>0)!=front:continue
                    def pos(v):
                        u=rx*math.cos(v);q=ry*math.sin(v)
                        return x+u*math.cos(tilt)-q*math.sin(tilt),y+u*math.sin(tilt)+q*math.cos(tilt)+(k-1)*11
                    strength=(i+1)/22*(.28+.72*speed)
                    ink='#f5eaf0' if k==1 else '#fa4165'
                    self.create_line(*pos(a),*pos(b),fill=design.mix(C['card'],ink,strength*.34),width=5,capstyle='round')
                    self.create_line(*pos(a),*pos(b),fill=design.mix(C['card'],ink,strength),width=1.8,capstyle='round')
        wind(False)
        idx=int((angle%math.tau)/math.tau*48)%48
        if idx not in self.frames:self.frames[idx]=tk.PhotoImage(master=self,data=base64.b64encode(design.ball_png(idx)))
        self.image=self.frames[idx];self.create_image(x,y,image=self.image)
        wind(True)
        self.job=self.after(33,self.frame)


class Card(tk.Canvas):
    def __init__(self,parent,*,fill=None,padding=None,radius=None,minheight=0):
        super().__init__(parent,bg=parent.cget('bg'),bd=0,highlightthickness=0,height=max(60,minheight),width=120)
        self.fill=fill or C['card'];self.padding=design.CARD_PADDING if padding is None else padding;self.radius=radius or design.CARD_RADIUS;self.minheight=minheight;self.selected=False
        self.body=tk.Frame(self,bg=self.fill); self.win=self.create_window(self.padding,self.padding,anchor='nw',window=self.body); self.last_size=None; self.height_job=None
        self.bind('<Configure>',self.layout); self.body.bind('<Configure>',self.queue_height)
    def queue_height(self,e=None):
        if self.height_job is None:self.height_job=self.after_idle(self.resize_height)
    def resize_height(self):
        self.height_job=None
        if not self.winfo_exists(): return
        h=max(self.minheight,self.body.winfo_reqheight()+2*self.padding)
        if int(self.cget('height'))!=h: self.configure(height=h)
        self.coords(self.win,self.padding,max(self.padding,(self.winfo_height()-self.body.winfo_reqheight())/2))
    def destroy(self):
        if self.height_job is not None:
            try:self.after_cancel(self.height_job)
            except tk.TclError:pass
        super().destroy()
    def layout(self,e=None):
        w,h=self.winfo_width(),self.winfo_height()
        if (w,h)==self.last_size:return
        self.last_size=(w,h)
        if int(float(self.itemcget(self.win,'width')))!=max(1,w-2*self.padding):self.itemconfigure(self.win,width=max(1,w-2*self.padding))
        self.delete('surface');surface(self,1,1,w-1,h-1,self.radius,self.fill,design.mix(self.fill,C['text'],.045),C['red'] if self.selected else C['edge'],'surface');self.tag_lower('surface');self.coords(self.win,self.padding,max(self.padding,(h-self.body.winfo_reqheight())/2));self.queue_height()
    def set_selected(self,selected):
        if self.selected!=selected:self.selected=selected;self.last_size=None;self.layout()


def outline_point(w,h,r,f):
    """Arc-length parameterization of a rounded rectangle, clockwise."""
    x0=y0=5.; x1=max(x0+2,w-5.); y1=max(y0+2,h-5.)
    r=min(r,(x1-x0)/2,(y1-y0)/2); a=x1-x0-2*r;b=y1-y0-2*r;q=math.pi*r/2
    d=(f%1)*(2*(a+b)+4*q)
    for length,fn in ((a,lambda t:(x0+r+t*a,y0)),(q,lambda t:(x1-r+r*math.sin(t*math.pi/2),y0+r-r*math.cos(t*math.pi/2))),(b,lambda t:(x1,y0+r+t*b)),(q,lambda t:(x1-r+r*math.cos(t*math.pi/2),y1-r+r*math.sin(t*math.pi/2))),(a,lambda t:(x1-r-t*a,y1)),(q,lambda t:(x0+r-r*math.sin(t*math.pi/2),y1-r+r*math.cos(t*math.pi/2))),(b,lambda t:(x0,y1-r-t*b)),(q,lambda t:(x0+r-r*math.cos(t*math.pi/2),y0+r-r*math.sin(t*math.pi/2)))):
        if length>0 and d<=length:return fn(d/length)
        d-=length
    return x0+r,y0

class NeonToast(Card):
    """Two equal-speed light trails, half a perimeter apart; only animate when shown."""
    def __init__(self,parent):
        super().__init__(parent);self.neon_job=None;self.neon_start=0.;self.trails=[]
    def start(self):
        self.stop();self.neon_start=time.monotonic();self.animate()
    def stop(self):
        if self.neon_job is not None:self.after_cancel(self.neon_job);self.neon_job=None
        self.delete('neon');self.trails=[]
    def destroy(self):
        self.stop();super().destroy()
    @staticmethod
    def mix(a,b,t):
        return '#'+''.join(f'{round(int(a[i:i+2],16)*(1-t)+int(b[i:i+2],16)*t):02x}' for i in (1,3,5))
    def animate(self):
        self.neon_job=None; w,h=self.winfo_width(),self.winfo_height()
        if w>20 and h>20:
            if not self.trails:
                accent=C['red']; bright=self.mix(accent,'#ffffff',.68)
                # Wide dim halo, saturated middle and narrow luminous core.
                for width,ink,strength in ((7,accent,.35),(4,accent,.95),(1.6,bright,1.)):
                    for trail in range(2):
                        for i in range(14):
                            fade=((i+1)/14)**1.55; color=self.mix(C['card'],ink,fade*strength)
                            ident=self.create_line(0,0,0,0,fill=color,width=width,capstyle='round',joinstyle='round',tags='neon')
                            self.trails.append((ident,trail,i))
            phase=(time.monotonic()-self.neon_start)/2.15
            for ident,trail,i in self.trails:
                a=phase+trail*.5-.24+.24*i/14;b=a+.24/14
                points=[v for j in range(5) for v in outline_point(w,h,12,a+(b-a)*j/4)]
                self.coords(ident,*points)
        self.neon_job=self.after(40,self.animate)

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
    if title:
        head=tk.Frame(b,bg=C['card']);head.pack(fill='x',pady=(0,22))
        tile=tk.Canvas(head,width=62,height=62,bg=C['card'],highlightthickness=0,bd=0);tile.pack(side='left',padx=(0,20))
        surface(tile,1,1,61,61,15,C['soft'],design.mix(C['soft'],C['red'],.23));design.draw_icon(tile,design.section_icon(title),14,14,C['danger'],34)
        words=tk.Frame(head,bg=C['card']);words.pack(side='left',fill='x',expand=True)
        label(words,title,22,bold=True).pack(fill='x')
        if subtitle:label(words,subtitle,12,muted=True,wraplength=1300).pack(fill='x',pady=(4,0))
    elif subtitle:label(b,subtitle,10,muted=True,wraplength=850).pack(fill='x',pady=(0,12))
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
        win.geometry(f'494x{250 if field is None else 310}');win.update_idletasks();height=max(190,body.winfo_reqheight()+60);win.geometry(f'494x{height}+{max(0,parent.winfo_rootx()+(parent.winfo_width()-494)//2)}+{max(0,parent.winfo_rooty()+(parent.winfo_height()-height)//2)}');win.deiconify();desktop.dark_caption(win,C['side'],C['text']);win.grab_set()
        if field:field.focus_set();field.select_range(0,'end')
        win.wait_window();return result[0]
    def askyesno(self,title,msg,*,parent):return self.ask(title,msg,parent,'yesno')
    def showinfo(self,title,msg,*,parent):return self.ask(title,msg,parent)
    def showerror(self,title,msg,*,parent):logging.error('%s: %s',title,msg);return self.ask(title,msg,parent)
    def askstring(self,title,msg,*,parent,initialvalue=''):return self.ask(title,msg,parent,'string',initialvalue)
    def askinteger(self,title,msg,*,parent,initialvalue=0,minvalue=None,maxvalue=None):return self.ask(title,msg,parent,'integer',initialvalue,minvalue,maxvalue)
DIALOG=Dialogs()

class PairList(tk.Frame):
    """Two independent sprite cells per row; retain selection and unchanged widgets."""
    def __init__(self,parent,app,grave=False):
        super().__init__(parent,bg=C['card']);self.app=app;self.grave=grave;self.rows={};self.selected=None;self.token=None
        self.header_shell=Card(self,fill=C['raised'],padding=10,radius=16,minheight=56);self.header_shell.pack(fill='x',pady=(0,9));self.header=self.header_shell.body;self.headers=[]
        for i,title in enumerate(('Gebiet','','','Status')):
            cell=label(self.header,title,14,bold=True);cell.grid(row=0,column=i,sticky='ew',padx=10,pady=3);self.headers.append(cell)
        self.columns(self.header)
        self.empty=label(self,'Noch keine verstorbenen Paare.' if grave else 'Noch keine vollständigen Soul Links.',12,muted=True);self.sprite_mode=None;self.bind('<Configure>',self.resize_sprites)
    def resize_sprites(self,e=None):
        mode='large' if self.winfo_width()>=1050 else True if self.winfo_width()<650 else False
        if mode==self.sprite_mode:return
        self.sprite_mode=mode
        for frame,signature,sprites in self.rows.values():
            for species,sprite in zip(signature[4],sprites):
                if species:self.app.load_sprite(species,sprite,small=mode)
    @staticmethod
    def columns(row):
        for i,w in enumerate((2,3,3,2)):row.columnconfigure(i,weight=w,uniform='paircol')
    def selection(self):return (str(self.selected),) if self.selected in self.rows else ()
    def select(self,i):
        old=self.selected;self.selected=i
        for key in (old,i):
            if key in self.rows:
                row=self.rows[key][0];row.set_selected(key==i)
    def sync(self,s):
        if self.token!=s['run_token']:
            self.selected=None;self.token=s['run_token']
            for row,_,_ in self.rows.values():row.destroy()
            self.rows={}
        for i in range(2):self.headers[i+1].config(text=s['players'][i])
        selected_area=self.rows[self.selected][1][0] if self.selected in self.rows else None
        visible={i:p for i,p in enumerate(s['pairs']) if core.visible_pair(p,self.grave) and (not (getattr(self.app,'v5_id',None) or getattr(self.app,'v5_sim',None)) or lobbies.current_pair(s,p))}
        self.selected=next((i for i,p in visible.items() if p['area']==selected_area),None)
        for i,row in list(self.rows.items()):
            if i not in visible:row[0].destroy();del self.rows[i]
        if not visible:self.empty.pack(fill='x',pady=16)
        else:self.empty.pack_forget()
        for i,pair in visible.items():
            ids=pair.get('ids',[None,None]);species=tuple((s['observations'][j].get(ids[j]) or {}).get('species') for j in range(2))
            killer=pair.get('death_player');cause=pair.get('cause','')
            if self.grave and killer in (0,1):cause=(cause+' · ' if cause else '')+s['players'][killer]
            signature=(pair['area'],tuple(pair['mons']),pair['status'],cause,species)
            existing=self.rows.get(i)
            if existing and existing[1]==signature:
                existing[0].set_selected(self.selected==i)
                for j,widget in enumerate(existing[2]):
                    if species[j] and not widget.cget('image'):self.app.load_sprite(species[j],widget,small=self.sprite_mode or False)
                continue
            frame=Card(self,fill=C['row'],padding=14,radius=20,minheight=138);frame.selected=self.selected==i;body=frame.body;self.columns(body)
            if existing:frame.pack(fill='x',pady=5,before=existing[0]);existing[0].destroy()
            else:
                later=next((self.rows[k][0] for k in sorted(self.rows) if k>i),None)
                frame.pack(fill='x',pady=5,**({'before':later} if later else {}))
            label(body,pair['area'],16,bold=True,wraplength=170).grid(row=0,column=0,sticky='ew',padx=10,pady=6)
            sprites=[]
            for j in range(2):
                cell=tk.Frame(body,bg=C['row']);cell.grid(row=0,column=j+1,sticky='ew',padx=6,pady=3)
                if j==1:
                    separator=tk.Frame(cell,bg=C['edge'],width=1,height=56);separator.pack(side='left',padx=(0,12))
                sprite=label(cell,'◉' if pair['mons'][j] else '–',13,muted=True);sprite.pack(side='left',padx=(0,12));sprites.append(sprite)
                if species[j]:self.app.load_sprite(species[j],sprite,small=self.sprite_mode or False)
                label(cell,pair['mons'][j] or 'Offen',15,wraplength=170).pack(side='left',fill='x',expand=True)
            cell=tk.Frame(body,bg=C['row']);cell.grid(row=0,column=3,sticky='ew',padx=6,pady=5)
            color=C['danger'] if pair['status'] in ('Tot','Verloren') else C['green'] if pair['status']=='Team' else C['muted']
            status=tk.Canvas(cell,height=42,width=1,bg=C['row'],bd=0,highlightthickness=0);status.pack(fill='x')
            def draw_status(e,canvas=status,ink=color,text=pair['status']):
                w=min(112,e.width);canvas.delete('all')
                if w<20:return
                surface(canvas,1,1,w-1,41,20,design.mix(C['row'],ink,.10),design.mix(C['row'],ink,.14),ink);canvas.create_text(w/2,21,text=text,font=F(13 if w>=88 else 10,'bold'),fill=ink)
            status.bind('<Configure>',draw_status)
            if cause:label(cell,cause,8,muted=True,wraplength=95).pack(fill='x')
            def bind(w):
                w.bind('<Button-1>',lambda e,n=i:self.select(n));w.configure(cursor='hand2')
                for child in w.winfo_children():bind(child)
            bind(frame);self.rows[i]=(frame,signature,sprites)
        if self.selected not in self.rows:self.selected=None

class App(V5LobbyMixin,SimulatorMixin):
    _v5_dialog=DIALOG
    _v5_button=Button
    _v5_label=staticmethod(label)
    def __init__(self,root):
        self.root=root; self.s=copy.deepcopy(core.STATE); self.player=0; self.remote=None; self.server=None; self.busy=False; self.net_busy=False; self.q=queue.Queue(); self.page=None; self.buttons={}; self.config_error=''; self.discovery={}; self.setup_dirty=False; self.config_confirmed=False; self.update_busy=False; self.update_check_busy=False; self.update_available=None; self.update_timer=None; self.toast_job=None
        try: self.cfg=engine.read_config(); self.config_confirmed=bool(self.cfg.get('confirmed_original',False))
        except Exception as e: self.cfg={}; self.config_error=str(e)
        self.appearance=desktop.prefs(); self.collapsed=bool(self.appearance.get('collapsed',False)); self.geometry_job=None; self.stats_player='Beide'; self.settings_tab='general'; self.reader=live.Reader(); self.pending_seed=None; self.seed_receipt=localdata.DATA_DIR/'pending_seed.json'; self.live_status='Warte auf Pokémon Y'; self.live_busy=False; self.live_signature=None; self.live_sample=None; self.sprite_images={}; self.sprite_pending={}; self.normal_geometry=None
        self.launch_busy=False;self.seed_generating=False;self.seed_failed=False;self.bot_game_active=False;self.bot_generating=False;self.bot_seed_job=None;self.bot_auto_seed_token=None;self.bot_saved=None;self.game_active=False;self.remote_connected=False; self.simulation=False; self.bot_connected=False; self.bot_busy=False; self.sim_pause_live=False; self.bot_message='Noch kein Ereignis'; self.sprite_retry={}; self.small_sprites={}; self.large_sprites={}
        self.v5_init();self.v5_sim=None
        self.local_name=str(self.appearance.get('player_name') or self.s['players'][0]).strip()[:40] or 'Spieler 1'
        self.appearance['player_name']=self.local_name; self.sync_local_identity()
        root.title(desktop.TITLE); root.geometry('1220x820'); root.minsize(850,650); root.configure(bg=C['bg']); root.protocol('WM_DELETE_WINDOW',self.close); desktop.set_icon(root)
        self.restore_geometry(); root.bind('<Configure>',self.queue_geometry,add='+');root.bind('<Map>',lambda e:self.root.after_idle(self.refresh_chrome) if e.widget==self.root and hasattr(self,'ribbon') else None,add='+')
        self.apply_styles()
        self.shell(); self.show('lobby'); self.root.after(70,self.drain); self.root.after(1400,self.poll); self.root.after(1000,self.tick)
        if self.config_error: self.root.after(100,lambda:DIALOG.showerror('Konfiguration',self.config_error,parent=root))
        if not self.config_confirmed: self.root.after(350,self.autodetect)
        if not localdata.PREVIEW:
            self.update_timer=self.root.after(800,self.update_tick);self.root.after(1000,self.setup_shortcut)
        else:self.update_ui('Isolierter V4.4-Test','Testversion',False)
        self.root.after(1200,self.live_tick)
        if not localdata.PREVIEW:
            self.root.after(500,self.v5_resume_update)
            self.root.after(2000,self.v51_retry_deleted)
    def apply_styles(self):
        style=ttk.Style(self.root); style.theme_use('clam'); style.configure('Treeview',background=C['card'],fieldbackground=C['card'],foreground=C['text'],rowheight=34,borderwidth=0,font=F()); style.configure('Treeview.Heading',background=C['raised'],foreground=C['text'],relief='flat',font=F(10,'bold')); style.map('Treeview',background=[('selected',C['soft'])],foreground=[('selected',C['text'])]); style.configure('TCombobox',fieldbackground=C['raised'],background=C['raised'],foreground=C['text'],arrowcolor=C['text'],padding=6); style.map('TCombobox',fieldbackground=[('readonly',C['raised'])],foreground=[('readonly',C['text'])]); style.configure('Vertical.TScrollbar',background=C['raised'],troughcolor=C['bg'],bordercolor=C['bg'],arrowcolor=C['muted']); style.configure('Horizontal.TScrollbar',background=C['raised'],troughcolor=C['bg']); style.configure('TProgressbar',background=C['red'],troughcolor=C['raised'],bordercolor=C['card'],lightcolor=C['red'],darkcolor=C['red'])

        style.configure('TCombobox',bordercolor=C['edge'],lightcolor=C['edge'],darkcolor=C['edge'],selectbackground=C['raised'],selectforeground=C['text']); style.configure('Vertical.TScrollbar',width=9,relief='flat',lightcolor=C['bg'],darkcolor=C['bg'],bordercolor=C['bg']); style.layout('Vertical.TScrollbar',[('Vertical.Scrollbar.trough',{'sticky':'ns','children':[('Vertical.Scrollbar.thumb',{'expand':'1','sticky':'nswe'})]})]); style.map('Vertical.TScrollbar',background=[('active',C['muted'])]); style.configure('Horizontal.TScrollbar',lightcolor=C['bg'],darkcolor=C['bg'],bordercolor=C['bg'])

    def shell(self):
        self.ribbon=Ribbon(self.root,self);self.ribbon.pack(side='top',fill='x');self.root.after_idle(self.refresh_chrome)
        side=tk.Frame(self.root,bg=C['side'],width=268); side.pack(side='left',fill='y');side.pack_propagate(False);self.side=side
        brand=tk.Frame(side,bg=C['side']);brand.pack(fill='x',padx=14,pady=(10,8));self.brand=brand
        self.identity=label(brand,self.local_name,12,bold=True,wraplength=190);self.identity.pack(side='left',fill='x',expand=True)
        self.toggle=Button(brand,'Navigation ein-/ausklappen',self.toggle_sidebar,nav=True,icon='menu');self.toggle.configure(width=38,height=38);self.toggle.compact=True;self.toggle.pack(side='right')
        self.play_button=Button(side,'Spiel starten',self.quick_launch,accent=True,icon='play');self.play_button.base='#ce2854';self.play_button.hover='#ed4c75';self.play_button.pack(fill='x',padx=13,pady=(0,8))
        bottom=tk.Frame(side,bg=C['side']); bottom.pack(side='bottom',fill='x',padx=14,pady=10);self.bottom=bottom
        tk.Frame(bottom,bg=C['edge'],height=1).pack(fill='x',pady=(0,8))
        self.connection=label(bottom,'Keine aktive Lobby',9,muted=True);self.connection.pack(fill='x',pady=(0,4))
        self.update_status=label(bottom,'V'+VERSION+' · Prüfe …',9,muted=True,wraplength=202);self.update_status.pack(fill='x',pady=(0,6))
        self.update_button=Button(bottom,'Updaten',self.install_update,accent=True,icon='download');self.update_button.pack(fill='x');self.update_button.set_enabled(False)
        # Only the navigation scrolls; the primary action and updater stay accessible.
        nav_wrap=tk.Frame(side,bg=C['side']);nav_wrap.pack(fill='both',expand=True,padx=7);self.nav_canvas=tk.Canvas(nav_wrap,bg=C['side'],highlightthickness=0,bd=0,yscrollincrement=0);self.nav_scroll=ttk.Scrollbar(nav_wrap,orient='vertical',command=self.nav_canvas.yview);self.nav_canvas.configure(yscrollcommand=self.nav_scroll.set);self.nav_canvas.pack(side='left',fill='both',expand=True,padx=(0,6))
        self.nav_frame=tk.Frame(self.nav_canvas,bg=C['side']);self.nav_window=self.nav_canvas.create_window(0,0,anchor='nw',window=self.nav_frame)
        self.nav_canvas.bind('<Configure>',lambda e:(self.nav_canvas.itemconfigure(self.nav_window,width=e.width),self.resize_nav()))
        self.nav_frame.bind('<Configure>',self.resize_nav)
        nav={k:(t,ic) for k,t,ic in design.NAV}
        def nav_button(parent,k):
            t,ic=nav[k];b=Button(parent,t,lambda k=k:self.show(k),nav=True,icon=ic);b.pack(fill='x',padx=6,pady=1);self.buttons[k]=b;b.bind('<FocusIn>',lambda e,b=b:self.reveal_nav(b),add='+')
        for k in ('randomizer','settings'):nav_button(self.nav_frame,k)
        tk.Frame(self.nav_frame,bg=C['side'],height=9).pack(fill='x')
        nav_button(self.nav_frame,'lobby')
        self.lobby_group=tk.Frame(self.nav_frame,bg=C['navgroup']);self.lobby_group_label=label(self.lobby_group,'AKTIVE LOBBY',9,muted=True,bold=True);self.lobby_group_label.pack(fill='x',padx=12,pady=(4,2))
        for k in ('overview','pairs','live','stats','grave'):nav_button(self.lobby_group,k)
        self.refresh_navigation();self.set_sidebar(self.collapsed,save=False)
        main=tk.Frame(self.root,bg=C['bg']); main.pack(side='left',fill='both',expand=True)
        head=tk.Frame(main,bg=C['bg']); head.pack(fill='x',padx=36,pady=(25,22)); self.title=label(head,'',30,bold=True); self.title.pack(side='left'); self.head_status=label(head,'',10,muted=True); self.head_status.pack(side='right')
        wrap=tk.Frame(main,bg=C['bg']); wrap.pack(fill='both',expand=True,padx=(28,20),pady=(0,20)); self.canvas=tk.Canvas(wrap,bg=C['bg'],highlightthickness=0,yscrollincrement=0); self.main_scroll=ttk.Scrollbar(wrap,orient='vertical',command=self.canvas.yview); self.canvas.configure(yscrollcommand=self.main_scroll.set); self.canvas.pack(side='left',fill='both',expand=True,padx=(0,9)); self.content=tk.Frame(self.canvas,bg=C['bg']); self.content_id=self.canvas.create_window(0,0,anchor='nw',window=self.content); self.canvas.bind('<Configure>',self.resize_content); self.content.bind('<Configure>',self.queue_scrollregion); self.root.bind_all('<MouseWheel>',self.wheel); self.root.bind_all('<Button-4>',self.wheel); self.root.bind_all('<Button-5>',self.wheel)
        self.toast_frame=NeonToast(main);self.toast_frame.configure(width=390); self.toast=label(self.toast_frame.body,'',10,wraplength=350);self.toast.pack(fill='x')
    def refresh_chrome(self):
        if not self.root.winfo_exists() or not self.root.winfo_ismapped():return
        desktop.dark_caption(self.root,C['side'],C['text'])
    def resize_content(self,e):
        if int(float(self.canvas.itemcget(self.content_id,'width')))!=e.width:
            self.canvas.itemconfigure(self.content_id,width=e.width)
        self.queue_scrollregion()
    def queue_scrollregion(self,e=None):
        if getattr(self,'scroll_job',None) is None: self.scroll_job=self.root.after_idle(self.update_scrollregion)
    @staticmethod
    def fit_scroll(canvas,window,scrollbar):
        box=canvas.bbox(window)
        if not box:return False
        height=max(1,canvas.winfo_height()); width=max(1,canvas.winfo_width())
        extent=max(0,box[3]-box[1]); overflow=extent>height
        # A fitting page has exactly the viewport's scrollregion, never a smaller one.
        # Preserve a valid pixel offset on resize, clamp it at both ends.
        top=max(0,min(round(canvas.canvasy(0)),max(0,extent-height))) if overflow else 0
        canvas.configure(scrollregion=(0,0,width,max(height,extent)))
        canvas.xview_moveto(0);canvas.yview_moveto(top/max(height,extent))
        if overflow:
            if not scrollbar.winfo_manager():scrollbar.place(relx=1,rely=0,relheight=1,width=9,anchor='ne')
        elif scrollbar.winfo_manager():scrollbar.place_forget()
        return overflow
    @staticmethod
    def scroll_pixels(canvas,window,pixels):
        box=canvas.bbox(window)
        if not box:return
        height=max(1,canvas.winfo_height());extent=max(0,box[3]-box[1]);limit=max(0,extent-height)
        if not limit:canvas.yview_moveto(0);return
        top=max(0,min(round(canvas.canvasy(0))+pixels,limit))
        canvas.yview_moveto(top/extent)
    def update_scrollregion(self):
        self.scroll_job=None
        if not self.fit_scroll(self.canvas,self.content_id,self.main_scroll):self.cancel_wheel()
    def cancel_wheel(self):
        job=getattr(self,'wheel_job',None)
        if job is not None:self.root.after_cancel(job)
        self.wheel_job=None;self.wheel_delta=0
    def wheel(self,e):
        if isinstance(e.widget,(tk.Text,ttk.Treeview,ttk.Combobox)): return
        delta=-e.delta/120 if getattr(e,'delta',0) else (-1 if getattr(e,'num',0)==4 else 1)
        if str(e.widget).startswith(str(self.nav_canvas)) or e.widget==self.nav_scroll:
            self.scroll_pixels(self.nav_canvas,self.nav_window,round(delta*36));return 'break'
        if str(e.widget).startswith(str(self.content)) or e.widget in (self.canvas,self.main_scroll):
            box=self.canvas.bbox(self.content_id)
            if not box or box[3]-box[1]<=self.canvas.winfo_height():self.cancel_wheel();self.canvas.yview_moveto(0);return 'break'
            self.wheel_delta=getattr(self,'wheel_delta',0)+delta*36
            if getattr(self,'wheel_job',None) is None:self.wheel_job=self.root.after(16,self.flush_wheel)
            return 'break'
    def flush_wheel(self):
        self.wheel_job=None; steps=int(self.wheel_delta); self.wheel_delta-=steps
        if steps:self.scroll_pixels(self.canvas,self.content_id,steps)
    def announce(self,text):
        self.toast.config(text=str(text));self.toast_frame.place(relx=1,rely=1,x=-24,y=-18,anchor='se',width=min(390,max(220,self.content.winfo_width()-24)));tk.Misc.tkraise(self.toast_frame)
        if self.toast_job is not None:self.root.after_cancel(self.toast_job)
        self.toast_frame.start();self.toast_job=self.root.after(4200,self.hide_toast)
    def hide_toast(self):
        self.toast_job=None
        if self.toast_frame.winfo_exists():self.toast_frame.stop();self.toast_frame.place_forget()
    LOBBY_PAGES=('overview','pairs','live','stats','grave')
    def lobby_active(self):return bool(self.server or self.remote)
    def lobby_ready(self):
        if getattr(self,'v5_sim',None):return self.lobby_active() and not self.v5_sim.session.pending() and core.lobby_ready(self.s) and all(self.s['live'])
        if getattr(self,'v5_id',None):
            session=self.v5_runtime.session
            return self.lobby_active() and not (session and session.deleted) and (not self.remote or self.remote_connected) and not self.v5_runtime.pending(self.v5_env) and core.lobby_ready(self.s) and all(self.s['live'])
        return self.lobby_active() and (not self.remote or self.remote_connected) and core.lobby_ready(self.s)
    def reveal_nav(self,button):
        if not button.winfo_ismapped():return
        height=self.nav_canvas.winfo_height();y=button.winfo_rooty()-self.nav_frame.winfo_rooty();top=self.nav_canvas.canvasy(0)
        if y<top:self.scroll_pixels(self.nav_canvas,self.nav_window,round(y-top))
        elif y+button.winfo_height()>top+height:self.scroll_pixels(self.nav_canvas,self.nav_window,round(y+button.winfo_height()-top-height))
    def resize_nav(self,e=None):
        overflow=self.fit_scroll(self.nav_canvas,self.nav_window,self.nav_scroll)
        c=self.nav_canvas;w,h=c.winfo_width(),c.winfo_height();box=c.bbox(self.nav_window)
        space=h-box[3] if box else 0;size=(w,min(224,(max(0,space)//16)*16),C['side'],C['red']) if not overflow and not self.collapsed and space>=85 and w>100 else None
        if getattr(c,'landscape_size',None)==size:return
        c.landscape_size=size;c.delete('watermark')
        if size:
            c.landscape_image=tk.PhotoImage(master=c,data=base64.b64encode(design.landscape_png(*size)))
            c.create_image(0,h-size[1],image=c.landscape_image,anchor='nw',tags='watermark');c.tag_lower('watermark')
        else:c.landscape_image=None
    def refresh_navigation(self):
        if self.lobby_active():
            if not self.lobby_group.winfo_manager():self.lobby_group.pack(fill='x',padx=0,pady=(2,4),after=self.buttons['lobby'])
        else:self.lobby_group.pack_forget()
    def build_waiting(self):
        b=self.section('Warte auf beide Spieler','Beide Spieler müssen verbunden sein, ihre Seeds bereithaben und Pokémon Y gestartet haben. Aktuelle Spieldaten werden neu eingelesen.')
        for i in range(2):
            status='Nicht verbunden' if (self.remote and not self.remote_connected) or not self.s['connected'][i] else 'Seed ausstehend' if not self.s['seeded'][i] else 'Spiel nicht gestartet' if not self.s['game'][i] else ('Warte auf aktuelle Daten' if (getattr(self,'v5_id',None) or getattr(self,'v5_sim',None)) and not self.s['live'][i] else 'Spiel aktiv')
            label(b,f'{self.s["players"][i]} · {status}',11,muted=True).pack(fill='x',pady=6)
        self.actionrow(b,[('Zur Lobby',lambda:self.show('lobby'),False)])
    def show(self,page):
        if self.update_busy:return
        if page in self.LOBBY_PAGES and not self.lobby_active():page='lobby'
        self.refresh_navigation()
        if self.page in ('randomizer','settings'):
            self.capture_draft()
            if self.setup_dirty and self.config_confirmed and not self.busy:self.save_setup(quiet=True)
            if getattr(self,'field_job',None):self.root.after_cancel(self.field_job); self.field_job=None
        self.vars={}; self.setup_status=None
        self.cancel_wheel(); self.page=page
        for k,b in self.buttons.items(): b.active=k==page; b.draw()
        for w in self.content.winfo_children(): w.destroy()
        self.title.config(text={'overview':'Übersicht','pairs':'Soul Links','stats':'Statistiken','randomizer':'Randomizer','lobby':'Lobby','live':'Live-Tracker','grave':'Friedhof','settings':'Einstellungen'}[page]); (self.build_waiting if page in self.LOBBY_PAGES and not self.lobby_ready() else getattr(self,'build_'+page))(); self.canvas.yview_moveto(0); self.queue_scrollregion(); self.refresh_header()
    def refresh_header(self):
        self.head_status.config(text=f'{"TEST · " if self.simulation else ""}Run {self.s["run"]}  ·  {self.local_name}' if self.lobby_active() else self.local_name)
        self.identity.config(text=f'{self.local_name} · Spieler {self.player+1}')
        pending=(getattr(self,'v5_id',None) and self.v5_runtime.pending(self.v5_env)) or (getattr(self,'v5_sim',None) and self.v5_sim.session.pending())
        self.play_button.set_enabled(not self.busy and not self.launch_busy and not pending)
        self.connection.config(text='TESTLOBBY · '+('Bot verbunden' if self.bot_connected else 'Bot getrennt') if self.simulation else ('Lobby verbunden' if self.remote_connected else 'Verbindung unterbrochen') if self.remote else 'Lobby aktiv · Host' if self.server else 'Keine aktive Lobby')
    def sync_local_identity(self):
        with core.LOCK:
            if core.STATE['players'][0]!=self.local_name:
                n=core.apply(core.STATE,dict(kind='name',player=0,value=self.local_name));core.persist(n);core.STATE=n
            self.s=copy.deepcopy(core.STATE)
    def get_host_state(self):
        return self.server.get_state() if self.simulation else core.STATE
    def commit_host_state(self,n):
        if self.simulation:self.server.commit_state(n)
        else:core.persist(n);core.STATE=n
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
        a,b=card(self.content,title,sub); a.pack(fill='x',pady=(0,22)); return b
    def actionrow(self,parent,items):
        f=tk.Frame(parent,bg=parent.cget('bg')); f.pack(fill='x',pady=(18,0)); buttons=[]; previous=[None]
        for t,fn,accent in items: buttons.append(Button(f,t,fn,accent=accent,icon='play' if 'starten' in t.lower() else 'shuffle' if 'seed' in t.lower() else 'copy' if 'kopieren' in t.lower() else 'logout' if 'trennen' in t.lower() or 'beenden' in t.lower() else 'plus' if 'eintragen' in t.lower() else 'check' if 'speichern' in t.lower() else None))
        f.pack_propagate(False);f.configure(height=design.BUTTON_HEIGHT+6)
        def layout(e=None):
            width=max(1,f.winfo_width());positions=[];x=0;y=0
            for button in buttons:
                w=min(width,max(1,int(button.cget('width'))))
                if x and x+w>width:x=0;y+=design.BUTTON_HEIGHT+8
                positions.append((x,y,w));x+=w+8
            if len(buttons)>=5 and y==0 and x-8<width:
                extra=(width-(x-8))//len(buttons);x=0
                positions=[(0,0,0)]*len(buttons)
                for i,button in enumerate(buttons):
                    w=int(button.cget('width'))+extra;positions[i]=(x,0,w);x+=w+8
            if positions==previous[0]:return
            previous[0]=positions
            for button,(x,y,w) in zip(buttons,positions):button.place(x=x,y=y,width=w,height=design.BUTTON_HEIGHT)
            f.configure(height=y+design.BUTTON_HEIGHT+4)
        f.bind('<Configure>',layout);layout()
    def build_overview(self):
        s=lobbies.fresh_view(self.s) if (getattr(self,'v5_id',None) or getattr(self,'v5_sim',None)) else self.s; team=sum(x['status']=='Team' for x in s['pairs']); deaths=sum(core.visible_pair(x,True) for x in s['pairs']); limit=6 if min(s['badges'])>=8 else 4
        badge_known=[True,True] if not (getattr(self,'v5_id',None) or getattr(self,'v5_sim',None)) else [type((info or {}).get('badges')) is int for info in s['live']]
        label(self.content,'DEINE CHALLENGE',9,muted=True,bold=True).pack(fill='x',pady=(0,4)); label(self.content,f'Run #{s["run"]:02d}',26,bold=True).pack(fill='x',pady=(0,14))
        self.metrics([('Orden',f'{min(8,min(s["badges"]))} / 8' if all(badge_known) else '– / 8','Gemeinsam',None),('Level-Cap',str(core.CAPS[min(9,min(s["badges"]))]) if all(badge_known) and min(s['badges'])<10 else '–','Vereinbarte Regel',None),('Teampaare',f'{team} / {limit}','Limit überschritten · in die Box' if team>limit else 'Dokumentiert',C['danger'] if team>limit else None),('Verlorene Paare',str(deaths),'Aktueller Run',C['danger'])])
        self.build_overview_teams(s)
        b=self.section('Euer Fortschritt','Automatisch erkannt · bei Bedarf manuell ergänzen.')
        for i in range(2):
            f=tk.Frame(b,bg=C['card']); f.pack(fill='x',pady=(5,8)); label(f,s['players'][i],12,bold=True).pack(side='left'); label(f,(f'{s["badges"][i]} / 10 Meilensteine' if badge_known[i] else 'Orden noch nicht eingelesen')+'  ·  '+('Bereit' if s['ready'][i] else 'Nicht bereit'),10,muted=True).pack(side='right'); bar=tk.Canvas(b,bg=C['card'],height=12,highlightthickness=0); bar.pack(fill='x',pady=(0,8)); bar.bind('<Configure>',lambda e,n=s['badges'][i] if badge_known[i] else 0:self.progress_segments(e.widget,n))
        self.actionrow(b,[('Fortschritt eintragen',self.progress,False),('Bereit umschalten',lambda:self.act('ready'),False)])
        self.elapsed=label(b,'',10,muted=True); self.elapsed.pack(fill='x',pady=(14,0)); self.tick_label()
    def build_overview_teams(self,s):
        b=self.section('Pokémon-Team','Je sechs Teamplätze · KP und getragenes Item aus dem Spiel.')
        board=tk.Frame(b,bg=C['card']);board.pack(fill='x')
        self.overview_team_slots=[];self.overview_team_sources=[]
        for p in range(2):
            board.columnconfigure(p,weight=1,uniform='overview-player')
            panel=tk.Frame(board,bg=C['card']);panel.grid(row=0,column=p,sticky='nsew',padx=(0,8) if p==0 else (8,0))
            heading=label(panel,s['players'][p],13,bold=True,wraplength=300);heading.configure(anchor='center',justify='center');heading.pack(fill='x')
            source=label(panel,'',9,muted=True);source.configure(anchor='center');source.pack(fill='x',pady=(2,6));self.overview_team_sources.append(source)
            grid=tk.Frame(panel,bg=C['card']);grid.pack(fill='x')
            for col in range(2):grid.columnconfigure(col,weight=1,uniform='overview-slot')
            slots=[]
            for j in range(6):
                cell=Card(grid,fill=C['row'],padding=7,radius=13,minheight=146);cell.grid(row=j//2,column=j%2,sticky='nsew',padx=3,pady=3)
                body=cell.body
                art=tk.Frame(body,bg=C['row'],height=48);art.pack(fill='x');art.pack_propagate(False)
                sprite=label(art,'–',16,muted=True);sprite.configure(anchor='center');sprite.pack(fill='both',expand=True)
                name=label(body,'',10,bold=True,wraplength=150);name.configure(anchor='center',justify='center');name.pack(fill='x')
                hp=label(body,'',9,muted=True);hp.configure(anchor='center');hp.pack(fill='x',pady=(2,0))
                bar=ttk.Progressbar(body,maximum=1,value=0);bar.pack(fill='x',pady=(3,3))
                itemrow=tk.Frame(body,bg=C['row']);itemrow.pack(fill='x')
                itembox=tk.Frame(itemrow,bg=C['row'],width=30,height=30);itembox.pack(side='left');itembox.pack_propagate(False)
                itemicon=label(itembox,'',9,muted=True);itemicon.configure(anchor='center');itemicon.pack(fill='both',expand=True)
                itemtext=label(itemrow,'',9,muted=True,wraplength=130);itemtext.pack(side='left',fill='x',expand=True,padx=(2,0))
                slots.append(dict(cell=cell,sprite=sprite,name=name,hp=hp,bar=bar,itemicon=itemicon,itemtext=itemtext,sprite_key=None,item_key=None))
            self.overview_team_slots.append(slots)
        self.sync_overview_teams(s)

    def sync_overview_teams(self,s):
        # Keep widgets and images alive when only HP/level/item changes. A
        # party reorder never reuses a stale asynchronous sprite response.
        for p,slots in enumerate(self.overview_team_slots):
            info=s['live'][p] or {}
            party=[m for m in info.get('mons',[]) if m.get('party')][:6]
            self.overview_team_sources[p].configure(text=f'{len(party)} / 6 · '+('Live' if info.get('source')=='live' else 'Gespeichert' if info.get('source')=='save' else 'Keine Daten'))
            for j,slot in enumerate(slots):
                mon=party[j] if j<len(party) else None
                species=mon['species'] if mon else None
                if slot['sprite_key']!=species:
                    slot['sprite_key']=species;target=slot['sprite'];target._slm_sprite_key=species;target.configure(image='',text='–')
                    if species:self.load_sprite(species,target,small=True)
                slot['name'].configure(text=f"{mon['name']} · Lv. {mon['level']}" if mon else 'Freier Platz')
                hp,maxhp=(mon['hp'],mon['maxhp']) if mon else (0,1)
                slot['hp'].configure(text=f'{hp} / {maxhp} KP' if mon else '– KP',fg=C['danger'] if mon and hp==0 else C['muted'])
                slot['bar'].configure(maximum=max(1,maxhp),value=hp)
                held=mon.get('held_item') if mon else None
                title,slug=live.item_info(held)
                key=('item',held) if mon and slug else None
                if slot['item_key']!=key:
                    slot['item_key']=key;target=slot['itemicon'];target._slm_sprite_key=key;target.configure(image='',text='')
                    if key:self.load_sprite(key,target)
                slot['itemtext'].configure(text=title if mon else '–')
    def progress_segments(self,canvas,value):
        canvas.delete('all'); w=canvas.winfo_width(); step=w/10
        for i in range(10):rounded(canvas,i*step+1,2,(i+1)*step-4,10,4,fill=C['red'] if i<value else C['edge'],outline='')
    def tree(self,parent,columns,height=8):
        f=tk.Frame(parent,bg=C['card']); f.pack(fill='x',pady=(3,8)); tree=ttk.Treeview(f,columns=[x[0] for x in columns],show='headings',selectmode='browse',height=height); vs=ttk.Scrollbar(f,orient='vertical',command=tree.yview); hs=ttk.Scrollbar(f,orient='horizontal',command=tree.xview); tree.configure(yscrollcommand=vs.set,xscrollcommand=hs.set); f.columnconfigure(0,weight=1); tree.grid(row=0,column=0,sticky='nsew'); vs.grid(row=0,column=1,sticky='ns'); hs.grid(row=1,column=0,sticky='ew');
        for k,t,w in columns: tree.heading(k,text=t); tree.column(k,width=w,minwidth=60,anchor='w')
        tree.tag_configure('Tot',foreground=C['danger']); tree.tag_configure('Team',foreground=C['green']); return tree
    def build_pairs(self):
        b=self.section('Soul Link Paare','Nur vollständige lebende Paare. Starter und Geschenke zählen getrennt. Unklare Fänge unter Herkunft / Zuordnung bestätigen.')
        self.pair_tree=PairList(b,self);self.pair_tree.pack(fill='x',pady=5);self.pair_tree.sync(self.s)
        self.actionrow(b,[('Encounter eintragen',self.encounter,True),('Ins Team',lambda:self.status('Team'),False),('In die Box',lambda:self.status('Box'),False),('Paar gestorben',lambda:self.status('Tot'),False),('Eintrag korrigieren',self.correct_pair,False),('Herkunft / Zuordnung',self.assign_pair,False)])
    def build_stats(self):
        persistent=bool(getattr(self,'v5_id',None) or getattr(self,'v5_sim',None))
        s=lobbies.fresh_view(self.s) if persistent else self.s
        totals,counts=core.death_statistics(s)
        if not persistent:totals=counts[:]
        self.metrics([('Versuche',str(s['run']),'Insgesamt',None),('Fangpaare',str(sum(all(x['mons']) and x['status']!='Verloren' for x in s['pairs'])),'Aktueller Run',None),('Verlorene Paare',str(sum(totals)),'Gesamte Lobby' if persistent else 'Aktueller Run',C['danger'])])
        b=self.section('Gesamte Lobby' if persistent else 'Aktueller Run','Todesfälle pro Spieler · alle erfassten Runs' if persistent else 'Todesfälle pro Spieler')
        if persistent and s.get('death_stats_from',s['run'])>1:
            label(b,f"Historie ab Run {s.get('death_stats_from',s['run'])}; frühere Runs wurden nicht gespeichert.",10,muted=True,wraplength=620).pack(fill='x',pady=(0,5))
        for i in range(2 if not totals[2] else 3):
            info=(s['live'][i] or {}) if i<2 else {}; played=info.get('playtime');n=totals[i]
            panel=Card(b,fill=C['row'],padding=13,radius=14,minheight=86);panel.pack(fill='x',pady=4);row=panel.body
            top=tk.Frame(row,bg=C['row']);top.pack(fill='x');label(top,s['players'][i] if i<2 else 'Nicht zugeordnet',13,bold=True).pack(side='left')
            if i<2:label(top,duration(played)+' Spielzeit (gespeichert)' if played is not None else 'Keine Spielzeit verfügbar',10,muted=True,wraplength=220).pack(side='right')
            line=tk.Frame(row,bg=C['row']);line.pack(fill='x',pady=(7,0))
            if persistent:label(line,f'Dieser Run: {counts[i]}',10,muted=True).pack(side='right',padx=(12,0))
            label(line,f'{n} '+('Tod' if n==1 else 'Tode'),12,bold=True).pack(side='right')
            marks=tk.Canvas(line,height=28,bg=C['row'],highlightthickness=0,bd=0);marks.pack(side='left',fill='x',expand=True,padx=(0,14));marks.bind('<Configure>',lambda e,n=n:self.draw_tally(e.widget,n))
    @staticmethod
    def draw_tally(c,n):
        c.delete('all');w=c.winfo_width();groups,rest,compressed=design.tally_layout(n,w);x=5;ink=C['danger']
        if not n:c.create_text(x,14,text='Keine Todesfälle',anchor='w',font=F(10),fill=C['muted']);return
        for k in range(groups+(1 if rest else 0)):
            count=5 if k<groups else rest
            for j in range(min(count,4)):c.create_line(x+j*6,5,x+j*6-1,23,fill=ink,width=2.2,capstyle='round')
            if count==5:c.create_line(x-3,21,x+22,7,fill=ink,width=2.2,capstyle='round')
            x+=34
            if k==0 and compressed:
                c.create_text(x,14,text='× '+str(compressed),font=F(11,'bold'),fill=C['text'],anchor='w');x+=max(35,12+len(str(compressed))*9)

    def build_live(self):
        b=self.section('Spielverbindung','Automatisch · ausschließlich eigene Pokémon und sichtbare Spieldaten.')
        self.live_label=label(b,self.live_status,11,bold=True);self.live_label.pack(fill='x')
        label(b,'Azahar → Konfiguration → Debug → RPC Server aktivieren und Azahar neu starten. UDP 45987 nicht für andere Geräte freigeben. Boxen und weitere Daten werden nach Speichern aktualisiert.',9,muted=True,wraplength=690).pack(fill='x',pady=(6,0))
        self.live_cards=[]
        for i in range(2):
            info=self.s['live'][i] or {}; mons=info.get('mons',[]); team=[m for m in mons if m['party']]; boxes=[m for m in mons if not m['party']]
            b=self.section(self.s['players'][i],('Zuletzt erkanntes Live-Team' if info.get('source')=='live' else 'Letzter gespeicherter Stand')+f' · {len(team)} im Team · {len(boxes)} in der Box (gespeichert)')
            for m in team:
                row=tk.Frame(b,bg=C['card']);row.pack(fill='x',pady=4); sprite=label(row,'◉',16,muted=True);sprite.pack(side='left',padx=(0,12)); self.load_sprite(m['species'],sprite)
                content=tk.Frame(row,bg=C['card']);content.pack(side='left',fill='x',expand=True)
                label(content,m['name']+f'  ·  Lv. {m["level"]}',11,bold=True).pack(fill='x'); hp=m['hp'];maximum=m['maxhp'];label(content,f'{hp} / {maximum} KP'+('  ·  K. o.' if hp==0 else ''),9,muted=True).pack(fill='x')
                bar=ttk.Progressbar(content,maximum=maximum,value=hp);bar.pack(fill='x',pady=(4,0))
            if not team:label(b,'Noch kein Team erkannt.',10,muted=True).pack(fill='x')
            if boxes:
                tree=self.tree(b,[('name','Pokémon',160),('area','Fangort',200)],min(5,len(boxes)))
                for m in boxes:tree.insert('','end',values=(m['name'],live.area_name(m['location']) or 'Unbekannt'))
            if info.get('candies') is not None:label(b,f'{info["candies"]} Superbonbons · zuletzt gespeichert',9,muted=True).pack(fill='x',pady=(8,0))
        self.actionrow(b,[('Soul Links öffnen',lambda:self.show('pairs'),False)])

    def load_sprite(self,species,widget,small=False):
        widget._slm_sprite_key=species
        def apply_sprite(target,image,small):
            if not target.winfo_exists() or getattr(target,'_slm_sprite_key',None)!=species:return
            if small=='large':
                if species not in self.large_sprites:self.large_sprites[species]=image.zoom(3,3).subsample(2,2)
                image=self.large_sprites[species]
            elif small:
                if species not in self.small_sprites:self.small_sprites[species]=image.subsample(2,2)
                image=self.small_sprites[species]
            target.config(image=image,text='')
        if species in self.sprite_images:
            apply_sprite(widget,self.sprite_images[species],small);return
        if time.monotonic()<self.sprite_retry.get(species,0):return
        if species in self.sprite_pending:
            self.sprite_pending[species]=[(w,mode) for w,mode in self.sprite_pending[species] if w is not widget];self.sprite_pending[species].append((widget,small))
            return
        self.sprite_pending[species]=[(widget,small)]
        def done(data):
            widgets=self.sprite_pending.pop(species,[])
            try:
                image=tk.PhotoImage(data=base64.b64encode(data));self.sprite_images[species]=image
                for target,small in widgets:apply_sprite(target,image,small)
            except tk.TclError:self.sprite_retry[species]=time.monotonic()+60
        def fail(e):
            self.sprite_pending.pop(species,None);self.sprite_retry[species]=time.monotonic()+60
        self.worker(lambda:live.item_sprite(species[1]) if isinstance(species,tuple) and species[0]=='item' else live.sprite(species),done,fail)

    def live_tick(self):
        self.root.after(1200,self.live_tick)
        # Never gate the game status on network activity, seed readiness, or save configuration.
        if getattr(self,'v5_sim',None) or not self.lobby_active() or self.live_busy or getattr(self,'update_busy',False):return
        self.live_busy=True; token=self.s['run_token']; player=self.player; cfg=dict(self.cfg); reader=self.reader
        v5=bool(getattr(self,'v5_id',None));profile_ok=True
        if v5:
            try:cfg=self.v5_runtime.profiles.config(self.v5_id,cfg);profile_ok=self.local_seed_exists()
            except (OSError,ValueError,KeyError,TypeError):profile_ok=False
        track=profile_ok and not (self.busy or self.pending_seed or not self.config_confirmed or not self.s['seeded'][player] or (self.simulation and self.sim_pause_live) or (v5 and self.v5_runtime.pending(self.v5_env)))
        def current():return self.lobby_active() and reader is self.reader and token==self.s['run_token'] and player==self.player
        def fail(e):
            self.live_busy=False
            if not current():return
            self.live_sample=None;self.live_signature=None;self.live_status='Spiel nicht gestartet / RPC';self.game_active=False
            if v5:self.v5_fresh=False
            self.publish_presence();self.update_live_label()
        def done(snap):
            self.live_busy=False
            if not current():return
            active=bool(snap.pop('active',snap['source']!='waiting'))
            self.game_active=active
            if v5:self.v5_fresh=bool(active and track and snap['source']!='waiting')
            self.live_status={'live':'Azahar verbunden · Live-Team','save':'Spielstand verbunden · nach Speichern aktualisiert','waiting':snap.get('detail','Warte auf Pokémon Y / RPC')}[snap['source']]
            self.publish_presence();self.update_live_label()
            # Presence can invalidate this reader/session synchronously.
            if not current() or getattr(self,'update_busy',False):return
            if snap['source']=='waiting' or not active:
                self.live_sample=None;self.live_signature=None;return
            if not track or self.busy or self.net_busy or self.pending_seed or self.simulation and self.sim_pause_live:return
            signature=json.dumps(snap,sort_keys=True,ensure_ascii=False)
            if self.live_sample!=(token,player,signature):self.live_sample=(token,player,signature);return
            # After a host timeout/reconnect the authoritative snapshot may
            # be empty although the local game and its signature never changed.
            # Resubmit it rather than permanently leaving the lobby unready.
            if self.s['live'][player]==snap or (self.live_signature==(token,player,signature) and (not v5 or self.s['live'][player] is not None)):return
            if self.act('snapshot',snapshot=snap,run_token=token):self.live_signature=(token,player,signature)
        def read():
            if track:return reader.read(cfg)
            active=live.game_running()
            return dict(source='waiting',mons=[],active=active,detail='Pokémon Y gestartet' if active else 'Spiel nicht gestartet / RPC nicht erreichbar')
        self.worker(read,done,fail)

    def update_live_label(self):
        if self.page=='live' and hasattr(self,'live_label') and self.live_label.winfo_exists():self.live_label.config(text=self.live_status)

    def build_lobby(self):
        if not self.lobby_active():
            return self.v5_build_list()
        header=tk.Frame(self.content,bg=C['bg']);header.pack(fill='x',pady=(0,12));label(header,self.v5_env['name'] if getattr(self,'v5_id',None) and self.v5_env else 'Deine Lobby',13,bold=True).pack(side='left');status=label(header,'● Aktiv' if not self.remote or self.remote_connected else '● Verbindung unterbrochen',11,bold=True);status.config(fg=C['green'] if not self.remote or self.remote_connected else C['warn']);status.pack(side='right')
        area=tk.Frame(self.content,bg=C['bg']);area.pack(fill='x');players=tk.Frame(area,bg=C['bg']);details=tk.Frame(area,bg=C['bg']);last=[None];player_cards=[]
        for i in range(2):
            a,b=card(players);player_cards.append(a);icon=tk.Canvas(b,width=34,height=34,bg=C['card'],highlightthickness=0);icon.pack(anchor='w',pady=(0,8));design.draw_icon(icon,'bot' if self.simulation and i==1 else 'user',2,2,C['muted'],30)
            label(b,self.s['players'][i],14,bold=True,wraplength=260).pack(fill='x',pady=(0,4));label(b,f'Spieler {i+1} · '+('Host' if i==0 else 'Gast'),10,muted=True).pack(fill='x',pady=(0,10))
            connected=self.s['connected'][i] and (not self.remote or self.remote_connected);game=connected and self.s['game'][i]
            seed_text,seed_on=core.seed_label(self.s,i) if not self.remote or self.remote_connected else ('Seed ausstehend',False)
            for text,on in [('Verbunden' if connected else 'Nicht verbunden',connected),('Spiel gestartet' if game else 'Spiel nicht gestartet',game),(seed_text,seed_on)]:
                t=label(b,'●  '+text,10);t.config(fg=C['green'] if on else C['muted']);t.pack(fill='x',pady=3)
        a,b=card(details,'Verbindungsdaten');a.pack(fill='x',pady=(0,10))
        from urllib.parse import urlsplit
        relay=getattr(getattr(self,'v5_runtime',None),'online_relay',None)
        online_guest=bool(self.remote and self.remote[0].startswith('SLM51-'))
        if relay:
            ips=[];port='';code=relay.code
        elif online_guest:
            ips=[];port='';code='Gespeicherte Online-Mitgliedschaft'
        elif self.server:
            ips=['127.0.0.1'] if self.simulation else getattr(self,'host_ips',[]) or ['127.0.0.1'];port=str(self.server.server_port);code=self.server.token
        else:
            url,code=self.remote;parsed=urlsplit(url);ips=[parsed.hostname or ''];port=str(parsed.port or 8765)
        fields=[('Online-Lobby-Code (privat teilen)',[code])] if relay else [] if online_guest else [('Host-IP',ips),('Port',[port]),('Lobby-Code',[code])]
        if relay or online_guest:label(b,'Online · Kein VPN oder Portfreigabe erforderlich',10,muted=True,wraplength=260).pack(fill='x',pady=6)
        for title,values in fields:
            row=tk.Frame(b,bg=C['raised']);row.pack(fill='x',pady=(7,4));left=tk.Frame(row,bg=C['raised']);left.pack(side='left',fill='x',expand=True,padx=(12,8),pady=8);label(left,title,9,muted=True).pack(fill='x');var=tk.StringVar(value=getattr(self,'selected_host_ip','') if title=='Host-IP' and getattr(self,'selected_host_ip','') in values else values[0])
            if len(values)>1:
                combo=ttk.Combobox(left,textvariable=var,values=values,state='readonly',width=12);combo.pack(fill='x',pady=(4,0));combo.bind('<<ComboboxSelected>>',lambda e,v=var:setattr(self,'selected_host_ip',v.get()))
            else:label(left,values[0],11,bold=True,wraplength=210).pack(fill='x',pady=(4,0))
            copy_button=Button(row,'Kopieren',lambda v=var,t=title:self.copy_value(v.get(),t),icon='copy');copy_button.base=C['card'];copy_button.pack(side='right',padx=8,pady=8)
        if getattr(self,'v5_id',None):self.v5_lobby_controls(b)
        if self.simulation:Button(b,'Simulator öffnen',lambda:self.switch_settings('developer'),accent=True,icon='bot').pack(fill='x',pady=(12,0))
        leave=Button(b,'Lobby trennen · bleibt gespeichert' if getattr(self,'v5_id',None) else ('Lobby schließen' if self.server else 'Lobby verlassen'),self.disconnect,icon='logout');leave.base=C['soft'];leave.fg_override=C['danger'];leave.pack(fill='x',pady=(12,0))
        def layout(e=None):
            wide=area.winfo_width()>=780; side_by_side=area.winfo_width()>=960
            if last[0]==(wide,side_by_side):return
            last[0]=(wide,side_by_side);players.grid_forget();details.grid_forget();area.columnconfigure(0,weight=1);area.columnconfigure(1,weight=1 if wide else 0)
            for i,a in enumerate(player_cards):
                a.grid_forget();a.grid(row=0 if side_by_side else i,column=i if side_by_side else 0,sticky='nsew',padx=(0,8 if side_by_side and i==0 else 0),pady=(0,10))
            players.columnconfigure(0,weight=1);players.columnconfigure(1,weight=1 if side_by_side else 0)
            players.grid(row=0,column=0,sticky='nsew',padx=(0,12 if wide else 0));details.grid(row=0 if wide else 1,column=1 if wide else 0,sticky='nsew')
        area.bind('<Configure>',layout);layout()
    def copy_value(self,value,title):
        self.root.clipboard_clear();self.root.clipboard_append(value);self.announce(title+' kopiert.')
    def build_randomizer(self):
        if getattr(self,'v5_sim',None):
            b=self.section('Test-Randomizer','Nur synthetische Seed-Aufträge. Keine echten ROMs oder Spielstände werden geändert.')
            self.actionrow(b,[('Gemeinsamen Seed simulieren',self.v5_sim_seed,True),('Zum Simulator',lambda:self.switch_settings('developer'),False)])
            return
        b=self.section('Gemeinsamen Seed erstellen' if getattr(self,'v5_id',None) else 'Neuen Seed generieren')
        self.seed_activity=tk.Frame(b,bg=C['card']);self.seed_activity.pack(fill='x',pady=(3,6))
        self.seed_spinner=SeedSpinner(self.seed_activity)
        self.seed_details=tk.Frame(self.seed_activity,bg=C['card']);self.seed_details.pack(side='left',fill='x',expand=True)
        self.job_status=label(self.seed_details,getattr(self,'job_text','Bereit.'),10,muted=True,wraplength=650);self.job_status.pack(fill='x',pady=(3,6))
        self.job_bar=ttk.Progressbar(self.seed_details,maximum=100,value=getattr(self,'job_pct',0));self.job_bar.pack(fill='x')
        self.gen_button=Button(b,'Neuen Seed erstellen',self.generate,accent=True);self.gen_button.pack(fill='x',pady=(12,5));self.gen_button.set_enabled(not self.busy and not self.launch_busy);self.sync_seed_spinner()
        b=self.section('Level-Cap')
        self.level_cap_enabled=tk.BooleanVar(value=self.cfg.get('level_cap') is True)
        self.level_cap_check=tk.Checkbutton(b,text='Kampf-EP-Limit in neuen Seed einbauen (Beta)',variable=self.level_cap_enabled,bg=C['card'],fg=C['text'],activebackground=C['card'],activeforeground=C['text'],selectcolor=C['raised'],disabledforeground=C['muted'],font=F(),command=self.mark_draft)
        self.level_cap_check.pack(anchor='w',pady=2)
        label(b,'Nur lokal · Pokémon Y 1.0, kompatible ROM · bis 8. Orden bzw. Level 65. Superbonbons und Pension noch nicht begrenzt. Beide Spieler können die Option separat aktivieren.',9,muted=True,wraplength=650).pack(fill='x',pady=(4,0))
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
        self.auto_launch=tk.BooleanVar(value=self.cfg.get('auto_launch',True));tk.Checkbutton(b,text='Azahar nach erfolgreicher Generierung automatisch starten',variable=self.auto_launch,bg=C['card'],fg=C['text'],activebackground=C['card'],activeforeground=C['text'],selectcolor=C['raised'],font=F(),command=self.mark_draft).pack(anchor='w',pady=(8,0))
        self.actionrow(b,[('Pfade bearbeiten',self.open_paths,False)])

    def open_paths(self):
        self.switch_settings('paths')

    def build_paths(self):
        b=self.section('Pfade','V3/V4/V2-Pfade können übernommen werden. Auto-Erkennung schlägt nur eindeutige Treffer vor; nicht erkennbare Pfade einfach einfügen.')
        self.vars={}; self.field_labels={}; self.setup_status=None; fields=[('jar','Randomizer ZX','PokeRandoZX.jar'),('rom','Originales Pokémon Y','Unrandomisierte, entschlüsselte .3ds / .cci / .cxi'),('settings','Einstellungen','Gespeicherte .rnqs aus dem Randomizer'),('output','ROM-Ausgabeordner','RandomizedSeed.cxi wird hier erstellt'),('saveParent','Azahar-Spielstandpfad','Explorer-Pfad aus „Spielstand-Speicherort öffnen“ einfügen'),('java','Java','java.exe'),('azahar','Azahar','azahar.exe')]
        self.actionrow(b,[('Automatisch suchen',self.autodetect,True),('Alte Einrichtung importieren',self.import_config,False)])
        self.detect_info=label(b,getattr(self,'detect_text',''),9,muted=True,wraplength=650); self.detect_info.pack(fill='x',pady=(8,2))
        for k,t,sub in fields:
            row=tk.Frame(b,bg=C['card']); row.pack(fill='x',pady=(9,1)); label(row,t,10,bold=True).pack(side='left'); l=label(row,'',9,muted=True); l.pack(side='right'); self.field_labels[k]=l
            label(b,sub,9,muted=True).pack(fill='x'); line=tk.Frame(b,bg=C['card']); line.pack(fill='x',pady=(3,0)); v=tk.StringVar(value=self.cfg.get(k,'')); self.vars[k]=v; entry(line,v).pack(side='left',fill='x',expand=True,padx=(0,8)); Button(line,'Auswählen',lambda k=k:self.browse(k)).pack(side='right'); v.trace_add('write',lambda *_, k=k:self.field_changed(k))
        self.confirm=tk.BooleanVar(value=self.config_confirmed); tk.Checkbutton(b,text='Ich bestätige: Die gewählte ROM ist mein unrandomisiertes Original.',variable=self.confirm,bg=C['card'],fg=C['text'],activebackground=C['card'],activeforeground=C['text'],selectcolor=C['raised'],font=F(),command=self.mark_draft).pack(anchor='w',pady=(12,4))
        self.actionrow(b,[('Einrichtung speichern',self.save_setup,True),('Einstellungen vergleichen',self.fingerprint,False)])
        self.setup_status=label(b,'',10,muted=True,wraplength=650); self.setup_status.pack(fill='x',pady=(8,0))
        self.update_fields()
    def refresh_template_controls(self):
        available=engine.TEMPLATE.is_file()
        active=available and self.template_enabled.get()
        if not available: self.template_enabled.set(False)
        if not active: self.candy_enabled.set(False)
        if hasattr(self,'level_cap_check'):
            self.level_cap_check.configure(state='disabled' if self.busy or self.launch_busy else 'normal')
        self.template_check.configure(state='normal' if available and not self.busy else 'disabled')
        self.candy_check.configure(state='normal' if active and not self.busy else 'disabled')
        self.template_reset.set_enabled(available and not self.busy)
        if available and not engine.template_metadata().is_file():
            self.template_status.configure(text='Ältere Vorlage · Azahar-Metadaten werden beim Reset geprüft',fg=C['warn']); return
        self.template_status.configure(text=('Startvorlage gespeichert' if active else 'Startvorlage vorhanden · deaktiviert' if available else 'Keine Startvorlage gespeichert'),fg=C['green'] if active else C['muted'])
    def template_changed(self):
        self.refresh_template_controls(); self.mark_draft()
    def remove_template(self):
        if localdata.PREVIEW or self.simulation:return self.announce('Testmodus: Startvorlage bleibt unverändert.')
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
        if localdata.PREVIEW or self.simulation:return self.announce('Testmodus: Startvorlage bleibt unverändert.')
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
        self.setup_dirty=True; self.capture_draft()
        if getattr(self,'field_job',None):self.root.after_cancel(self.field_job)
        self.field_job=self.root.after(250,self.refresh_field_status)
    def refresh_field_status(self):
        self.field_job=None;self.update_fields()
        if self.setup_dirty and self.config_confirmed and not self.busy:self.save_setup(quiet=True)
    def capture_draft(self):
        if getattr(self,'v5_sim',None) and self.page=='randomizer':return
        if self.page=='settings' and self.settings_tab=='paths' and getattr(self,'vars',{}):
            self.cfg.update({k:v.get().strip() for k,v in self.vars.items()});self.config_confirmed=self.confirm.get()
        if self.page=='randomizer' and hasattr(self,'level_cap_enabled'):
            self.cfg['level_cap']=bool(self.level_cap_enabled.get())
        if self.page=='randomizer' and hasattr(self,'template_enabled'):
            self.cfg.update(auto_launch=self.auto_launch.get() if hasattr(self,'auto_launch') else self.cfg.get('auto_launch',True),use_template=self.template_enabled.get(),candy_stacks=2 if self.template_enabled.get() and self.candy_enabled.get() else 0)
    def update_fields(self):
        if self.page!='settings' or self.settings_tab!='paths' or getattr(self,'setup_status',None) is None:return
        for k,v in self.vars.items():
            value=v.get().strip();status='Fehlt'
            if value:
                try:
                    p=engine.clean_path(value);status='Gefunden' if p.exists() else ('Wird erstellt' if k=='output' else 'Pfad prüfen')
                    if k=='saveParent':engine.save_parent(value);status='Erkannt'
                except Exception:status='Pfad prüfen'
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
        if self.simulation:return self.announce('Testmodus: keine Einrichtung importieren.')
        if self.busy: return
        p=filedialog.askopenfilename(parent=self.root,title='config.json aus V4, V1 oder V2 auswählen (ggf. internal öffnen)',filetypes=[('JSON','*.json')]);
        if not p: return
        try:
            folder=pathlib.Path(p).parent; folder=folder.parent if folder.name=='internal' else folder; imported=engine.read_config(folder)
            for k,v in self.vars.items(): v.set(imported.get(k,''))
            self.confirm.set(False); self.cfg['auto_launch']=imported.get('auto_launch',True); self.detect_text='Alte Pfade übernommen. Bitte Original-ROM und Spielstandpfad prüfen.'; self.detect_info.config(text=self.detect_text); self.mark_draft()
            old=folder/'tracker.json'
            if old.is_file() and not core.DATA.exists() and not self.s['pairs'] and not self.s['history'] and not self.remote and not self.server and DIALOG.askyesno('Tracker übernehmen','Vorhandenen Tracker und Statistiken aus dieser Version ebenfalls übernehmen?',parent=self.root):
                s=core.migrate(json.loads(old.read_text(encoding='utf-8-sig'))); core.persist(s); core.STATE=s; self.s=copy.deepcopy(s); self.refresh_header()
        except Exception as e: self.error('Import',e)
    def autodetect(self):
        if getattr(self,'detect_busy',False) or self.busy: return
        if self.page=='settings' and self.settings_tab=='paths': self.capture_draft()
        snapshot=dict(self.cfg); self.detect_busy=True; self.detect_text='Suche in üblichen Installations- und Downloadordnern …'; self.announce(self.detect_text)
        if self.page=='settings' and self.settings_tab=='paths': self.detect_info.config(text=self.detect_text)
        self.worker(lambda:engine.discover(snapshot),self.detect_done,lambda e:self.detect_done((snapshot,{}),str(e)))
    def detect_done(self,result,error=None):
        self.detect_busy=False; found,candidates=result; self.discovery=candidates
        if self.page=='settings' and self.settings_tab=='paths': self.capture_draft()
        for k,v in found.items():
            if not self.cfg.get(k) or (k in engine.KEYS and not engine.clean_path(self.cfg[k]).exists()):
                if v: self.cfg[k]=v
        if self.page=='settings' and self.settings_tab=='paths':
            for k,v in self.vars.items():
                if self.cfg.get(k) and v.get()!=self.cfg[k]: v.set(self.cfg[k]); self.confirm.set(False) if k=='rom' else None
        amb=[k for k,vals in candidates.items() if len(vals)>1 and not self.cfg.get(k)]; self.detect_text=error or ('Mehrere Treffer für '+', '.join(amb)+'. Bitte dort selbst auswählen.' if amb else 'Suche abgeschlossen. Fehlende Pfade bitte ergänzen; Treffer vor dem Speichern prüfen.')
        self.announce(self.detect_text)
        if self.page=='settings' and self.settings_tab=='paths': self.detect_info.config(text=self.detect_text); self.update_fields()
    def save_setup(self,quiet=False):
        if self.busy: return False
        self.capture_draft()
        try:
            if not self.config_confirmed: raise ValueError('Bitte bestätige zuerst, dass die ROM dein Original ist.')
            c=engine.validate(self.cfg,create_output=not quiet and not localdata.PREVIEW); c['confirmed_original']=True; engine.atomic_json(engine.CONFIG,c); self.cfg=c; self.setup_dirty=False
            if self.page=='settings' and self.settings_tab=='paths' and self.vars['saveParent'].get()!=c['saveParent']: self.vars['saveParent'].set(c['saveParent'])
            self.setup_dirty=False; self.update_fields(); self.announce('Einrichtung gespeichert.'); return True
        except Exception as e:
            if not quiet:self.error('Einrichtung',e)
            return False
    def generate(self):
        if getattr(self,'v5_sim',None):return self.v5_sim_seed()
        if getattr(self,'v5_id',None):return self.v5_begin_seed()
        if localdata.PREVIEW:return self.announce('Testversion: ROM und Spielstand bleiben unverändert.')
        if self.busy or self.net_busy or self.launch_busy:return
        if self.simulation and (self.bot_busy or self.bot_generating):return self.announce('Bitte laufende Bot-Aktion abschließen.')
        if getattr(self,'pending_seed',None):return self.retry_seed()
        if not self.remote and self.player!=0:return self.announce('Lokale ROM-Generierung gehört zu Spieler 1.')
        if self.remote and self.s['seeded'][1]:return self.announce('Der Host muss zuerst den nächsten gemeinsamen Run starten.')
        if not self.config_confirmed:self.open_paths();return self.announce('Bitte Einrichtung prüfen.')
        if not self.save_setup():return
        c=dict(self.cfg)
        confirmation='Echten neuen Seed erstellen? Der bisherige Spielstand wird zurückgesetzt.' if self.simulation else 'Neuen Seed erstellen?'
        if not DIALOG.askyesno('Neuen Seed erstellen',confirmation,parent=self.root):return
        if self.busy or self.net_busy or self.launch_busy or self.simulation and (self.bot_busy or self.bot_generating):return self.announce('Bitte laufende Aktion abschließen.')
        if hasattr(self,'v5_runtime'):
            try:c=self.v5_runtime.profiles.activate(game_profiles.LOCAL,c)
            except Exception as e:return self.error('Spielstand-Profil',e)
        self.generation_cfg=c;self.game_active=False;self.reader=live.Reader();self.live_signature=None;self.live_sample=None
        self.busy=True;self.seed_generating=True;self.seed_failed=False;self.publish_presence();self.play_button.set_enabled(False); self.set_job(3,'Prüfe Voraussetzungen …'); self.gen_button.set_enabled(False);self.refresh_template_controls();self.generation_token=self.s['run_token']
        def run():return str(engine.generate(c,lambda n,m:self.q.put((self.set_job,(n,m)))))
        self.worker(run,self.generated,self.job_error)
    def sync_seed_spinner(self):
        if self.page!='randomizer' or not hasattr(self,'seed_spinner') or not self.seed_spinner.winfo_exists():return
        if self.seed_generating:
            if not self.seed_spinner.winfo_manager():self.seed_spinner.pack(side='left',before=self.seed_details,padx=(0,8))
            self.seed_spinner.start()
        else:
            self.seed_spinner.stop();self.seed_spinner.pack_forget()
    def set_job(self,pct,text):
        self.job_pct=pct; self.job_text=text; self.announce(text)
        if self.page=='randomizer':
            self.job_bar.configure(value=pct); self.job_status.config(text=text);self.sync_seed_spinner()
            if hasattr(self,'level_cap_check'):
                self.level_cap_check.configure(state='disabled' if self.busy or self.launch_busy else 'normal')
    def generated(self,data):
        if self.net_busy:self.root.after(100,lambda:self.generated(data));return
        self.busy=False;self.seed_generating=False;self.sync_seed_spinner();self.play_button.set_enabled(not self.launch_busy); self.reader=live.Reader();self.live_signature=None;self.live_sample=None;self.game_active=False
        if self.page=='randomizer':self.gen_button.set_enabled(True);self.refresh_template_controls()
        if self.s['run_token']!=self.generation_token:
            self.seed_failed=True;self.publish_presence()
            return self.error('Run gewechselt','ROM erstellt, aber der gemeinsame Run wurde inzwischen geändert. Bitte mit dem Host abgleichen; Azahar wurde nicht gestartet.')
        if self.remote:
            self.pending_seed=(self.remote,self.generation_token)
            try:engine.atomic_json(self.seed_receipt,{'host':self.remote[0],'run_token':self.generation_token})
            except OSError:logging.exception('Seed-Beleg konnte nicht gespeichert werden')
            self.retry_seed()
        elif self.simulation:self.complete_test_seed()
        elif self.act('seed',run_token=self.generation_token):self.after_seed()
    def complete_test_seed(self):
        # Only called after the real Randomizer and save reset succeeded. The
        # test lobby remains in memory; persist only the genuine local run reset.
        try:
            with core.LOCK:
                state=self.get_host_state()
                if state['run_token']!=self.generation_token:raise ValueError('Test-Run hat gewechselt.')
                test=core.apply(state,dict(kind='seed',player=0,run_token=self.generation_token))
                real=core.apply(core.STATE,dict(kind='seed',player=0,run_token=core.STATE['run_token']))
                real=core.new_lobby(real,self.local_name);real['seeded']=[True,False];real['seed_exists']=[True,False]
                core.persist(real);core.STATE=real
                self.commit_host_state(test)
            self.sim_pause_live=False;self.seed_failed=False
            self.accept(copy.deepcopy(test))
            self.bot_auto_seed_token=self.s['run_token']
            self.publish_presence()
        except Exception as e:
            self.seed_failed=True;self.publish_presence()
            return self.error('Run-Wechsel',f'ROM erstellt, aber der Run konnte nicht gespeichert werden. Azahar wurde nicht gestartet. {e}')
        self.after_seed()
        if self.bot_connected:self.begin_bot_seed()
        else:self.bot_feedback('Neuer Test-Run. Bot erhält beim Verbinden seinen neuen Seed.')
    def after_seed(self):
        self.set_job(100,'Neue ROM bereit · neuer Test-Run gestartet.' if self.simulation else 'Neue ROM und Run bereit.')
        c=dict(getattr(self,'generation_cfg',self.cfg))
        if self.setup_dirty and self.config_confirmed:self.save_setup(quiet=True)
        if c.get('auto_launch'):self.start_seed(c,'ROM fertig – Start fehlgeschlagen')
    def retry_seed(self):
        if self.net_busy or self.busy or not self.pending_seed:return
        remote,token=self.pending_seed
        if self.remote!=remote or self.s['run_token']!=token:
            self.pending_seed=None;return self.announce('Alter Run gewechselt. Bitte neuen Seed erstellen.')
        self.net_busy=True
        op=dict(kind='seed',player=1,rev=self.s['rev'],run_token=token,protocol=44)
        def ok(n):
            self.net_busy=False;self.pending_seed=None;self.seed_receipt.unlink(missing_ok=True);self.accept(n)
            if n['run_token']==token and n['seeded'][1]:self.after_seed()
            else:self.announce('Der Host hat bereits den nächsten Run gestartet. Bitte neuen Seed erstellen.')
        def fail(e):
            self.net_busy=False;self.announce('ROM fertig · Warte auf Host-Bestätigung. Kein neuer Seed nötig.');logging.warning('Seed-Synchronisation: %s',e)
        def send():
            try:return self.request(remote,op)
            except ValueError:
                current=self.request(remote)
                if current['run_token']!=token or current['seeded'][1]:return current
                raise
        self.worker(send,ok,fail)
    def job_error(self,e):
        self.busy=False;self.seed_generating=False;self.seed_failed=True;self.publish_presence();self.play_button.set_enabled(not self.launch_busy); self.set_job(0,str(e));
        if self.page=='randomizer': self.gen_button.set_enabled(True); self.refresh_template_controls()
        if self.setup_dirty and self.config_confirmed:self.save_setup(quiet=True)
        self.error('Randomizer',e)
    def launch(self):
        self.quick_launch()
    def quick_launch(self):
        if getattr(self,'v5_sim',None):return self.v5_sim_game(0,True)
        if getattr(self,'v5_id',None):return self.v5_launch()
        if localdata.PREVIEW:return self.announce('Isolierte Testinstallation: Spielstart deaktiviert.')
        if self.busy or self.launch_busy:return
        self.capture_draft()
        # Start is independent of Randomizer configuration and allowed in the local bot lobby.
        c=dict(self.cfg)
        if hasattr(self,'v5_runtime') and str(c.get('saveParent','')).strip() and str(c.get('output','')).strip():
            try:c=self.v5_runtime.profiles.activate(game_profiles.LOCAL,c)
            except Exception as e:return self.error('Spielstand-Profil',e)
        if not str(c.get('output','')).strip() or not (engine.clean_path(c['output'])/engine.DEST).is_file():
            return self.announce(engine.NO_SEED)
        if self.pending_seed or (self.remote and not self.s['seeded'][1]):return self.announce('Bitte zuerst den neuen Run synchronisieren bzw. Seed erstellen.')
        self.start_seed(c)
    def start_seed(self,c,title='Azahar'):
        if self.launch_busy or self.busy:return
        self.launch_busy=True;self.play_button.set_enabled(False)
        if self.page=='randomizer':self.gen_button.set_enabled(False)
        def finish():
            self.launch_busy=False;self.play_button.set_enabled(not self.busy)
            if self.page=='randomizer':self.gen_button.set_enabled(not self.busy)
        def ok(_):finish();self.announce('Azahar gestartet.')
        def fail(e):finish();self.error(title,e)
        self.worker(lambda:engine.launch(c),ok,fail)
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
        self.collapsed=collapsed;self.side.configure(width=72 if collapsed else 268)
        for b in [*self.buttons.values(),self.play_button,self.update_button]:b.compact=collapsed;b.draw()
        if collapsed:
            self.lobby_group_label.pack_forget();self.identity.pack_forget();self.connection.pack_forget();self.update_status.pack_forget()
        else:
            self.lobby_group_label.pack(fill='x',padx=12,pady=(4,2),before=self.buttons['overview']);self.identity.pack(side='left',fill='x',expand=True,before=self.toggle);self.connection.pack(fill='x',pady=(0,3),before=self.update_button);self.update_status.pack(fill='x',pady=(3,5),before=self.update_button)
        if save:self.persist_geometry()
    def set_theme(self,name):
        if name not in design.THEMES or self.busy or self.net_busy or getattr(self,'detect_busy',False):return
        self.appearance['theme']=name; self.persist_geometry(); C.clear(); C.update(design.palette(name)); self.root.configure(bg=C['bg']); self.apply_styles(); page=self.page
        for key in ('scroll_job','wheel_job','toast_job'):
            job=getattr(self,key,None)
            if job is not None:self.root.after_cancel(job); setattr(self,key,None)
        update_text=self.update_status.cget('text'); update_button=self.update_button.label; update_enabled=self.update_button.enabled
        for w in self.root.winfo_children():w.destroy()
        self.wheel_delta=0;self.buttons={}; self.page=None; self.shell(); self.show(page); self.update_ui(update_text,update_button,update_enabled); self.announce('Design gespeichert.')
    def build_settings(self):
        tabs=tk.Frame(self.content,bg=C['bg']);tabs.pack(fill='x',pady=(0,12))
        keys=[('general','Allgemein'),('appearance','Design'),('paths','Pfade'),('windows','Windows'),('developer','Entwickler')];buttons=[Button(tabs,title,lambda k=key:self.switch_settings(k),accent=self.settings_tab==key) for key,title in keys];old=[0]
        def layout(e=None):
            cols=min(5,max(1,tabs.winfo_width()//125))
            if cols==old[0]:return
            old[0]=cols
            for j in range(5):tabs.columnconfigure(j,weight=int(j<cols),uniform='tabs' if j<cols else '')
            for j,button in enumerate(buttons):button.grid(row=j//cols,column=j%cols,sticky='ew',padx=3,pady=3)
        tabs.bind('<Configure>',layout);layout()
        if self.settings_tab=='general':self.build_general();return
        if self.settings_tab=='developer':self.build_developer();return
        if self.settings_tab=='paths':self.build_paths();return
        if self.settings_tab=='windows':
            self.build_windows();return
        b=self.section('Erscheinungsbild','Wähle dein Design. Einstellungen werden automatisch auf diesem PC gespeichert.')
        for i,name in enumerate(design.THEMES):
            row=tk.Frame(b,bg=C['card']); row.pack(fill='x',pady=4); p=design.palette(name); sw=tk.Canvas(row,width=100,height=34,bg=C['card'],highlightthickness=0); sw.pack(side='left',padx=(0,12))
            for j,k in enumerate(('side','card','red')):rounded(sw,2+j*32,3,31+j*32,30,7,fill=p[k],outline=p['edge'])
            Button(row,name+('  ·  Aktiv' if name==self.appearance.get('theme','Crimson') else ''),lambda n=name:self.set_theme(n),accent=name==self.appearance.get('theme','Crimson')).pack(side='left',fill='x',expand=True)
    def build_windows(self):
        b=self.section('Windows-Integration','Startmenü und Suchleiste · konsolenloser Start · Soul-Ball-Icon')
        self.actionrow(b,[('Startmenü-Verknüpfung reparieren',lambda:self.setup_shortcut(True),True)])
        self.actionrow(b,[('Lokale Daten öffnen',self.open_data,False),('Pfade',self.open_paths,False)])
        label(b,'Programmversion '+VERSION+'  ·  Lokale Einstellungen bleiben bei Updates erhalten.',9,muted=True,wraplength=600).pack(fill='x',pady=(12,0))
    def switch_settings(self,key):
        self.capture_draft()
        if self.setup_dirty and self.config_confirmed:self.save_setup(quiet=True)
        if getattr(self,'field_job',None):self.root.after_cancel(self.field_job);self.field_job=None
        self.page=None;self.settings_tab=key;self.show('settings')
    def open_data(self):
        try:
            if os.name=='nt':os.startfile(str(localdata.DATA_DIR))
            else:self.announce(str(localdata.DATA_DIR))
        except OSError as e:self.error('Lokale Daten',e)
    def build_grave(self):
        b=self.section('Friedhof','Verstorbene vollständige Soul Links des aktuellen Runs.')
        self.pair_tree=PairList(b,self,grave=True);self.pair_tree.pack(fill='x',pady=5);self.pair_tree.sync(self.s)
        self.actionrow(b,[('Fehlerkennung korrigieren',self.correct_grave,False)])
    def correct_grave(self):
        sel=self.pair_tree.selection()
        if not sel:return self.announce('Wähle ein verstorbenes Paar.')
        self.correct_pair()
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
            with urllib.request.urlopen(req,timeout=3) as r:
                n=json.load(r)
                if n.get('protocol')!=44:raise ValueError('Beide Manager müssen V4.4 verwenden.')
                return n
        except urllib.error.HTTPError as e: raise ValueError(json.load(e).get('error',str(e)))
    def act(self,kind,**kwargs):
        if getattr(self,'v5_sim',None):return self.v5_sim_action(kind,**kwargs)
        if getattr(self,'v5_id',None):return self.v5_action(kind,**kwargs)
        if self.update_busy: return False
        if self.net_busy: self.announce('Synchronisation läuft. Bitte erneut versuchen.'); return False
        op=dict(kind=kind,player=self.player,rev=self.s['rev'],protocol=44,run_token=self.s['run_token']);op.update(kwargs)
        if self.remote:
            remote=self.remote; self.net_busy=True
            def ok(n):
                self.net_busy=False
                self.accept(n); self.announce('Synchronisiert.')
            def fail(e):
                self.net_busy=False
                self.announce(str(e)) if kind=='snapshot' else self.error('Lobby-Aktion',e);self.live_signature=None
            self.worker(lambda:self.request(remote,op),ok,fail); return True
        try:
            with core.LOCK:
                state=self.get_host_state()
                if kind not in ('seed','name') and state['rev']!=self.s['rev']: self.accept(copy.deepcopy(state)); raise ValueError('Stand geändert. Bitte erneut versuchen.')
                n=core.apply(state,op); self.commit_host_state(n)
            self.accept(copy.deepcopy(n)); return True
        except Exception as e:
            if kind=='snapshot':self.announce(str(e))
            else:self.error('Aktion',e)
            return False
    def local_seed_exists(self):
        if getattr(self,'v5_sim',None):return bool(self.s['seeded'][self.player])
        if getattr(self,'v5_id',None):return self.v5_runtime.profiles.seed_exists(self.v5_id,self.cfg,self.s['run_token'])
        if self.seed_failed:return False
        if self.simulation and self.sim_pause_live:return True
        try:return bool(str(self.cfg.get('output','')).strip() and (engine.clean_path(self.cfg['output'])/engine.DEST).is_file())
        except (OSError,ValueError):return False
    def presence_payload(self):
        return dict(kind='presence',protocol=44,run_token=self.s['run_token'],connected=True,game=self.game_active,generating=self.seed_generating,seed_exists=self.local_seed_exists())
    def publish_presence(self):
        if getattr(self,'v5_sim',None):return
        if getattr(self,'v5_id',None):return self.v5_publish()
        if not self.server:return
        with core.LOCK:
            state=self.get_host_state();n=core.presence(state,0,True,self.game_active,self.seed_generating,self.local_seed_exists())
            if self.simulation:n=core.presence(n,1,self.bot_connected,self.bot_connected and self.bot_game_active and n['seeded'][1] and not self.bot_generating,self.bot_generating,n['seeded'][1])
            if n is not state:self.commit_host_state(n)
        if n!=self.s:self.accept(copy.deepcopy(n))
    def accept(self,n):
        prev=self.s; was_ready=self.lobby_ready(); self.s=core.migrate(n); n=self.s; self.refresh_header()
        ready=self.lobby_ready()
        if n['run_token']!=prev['run_token']:
            if self.simulation:self.cancel_bot_seed();self.bot_game_active=False;self.bot_saved=None;self.bot_auto_seed_token=None
            self.reader=live.Reader();self.live_sample=None;self.live_signature=None;self.game_active=False
        if self.page in self.LOBBY_PAGES and (was_ready!=ready or not ready):
            if was_ready!=ready or n.get('connected')!=prev.get('connected') or n.get('game')!=prev.get('game') or n.get('seeded')!=prev.get('seeded') or n.get('generating')!=prev.get('generating') or n.get('seed_exists')!=prev.get('seed_exists') or n.get('players')!=prev.get('players'):self.show(self.page)
        elif self.page in ('pairs','grave'):
            self.pair_tree.sync(n)
        elif self.page=='lobby' and (n['seeded']!=prev['seeded'] or n['run_token']!=prev['run_token'] or n['players']!=prev['players'] or n['connected']!=prev['connected'] or n['game']!=prev['game'] or n.get('generating')!=prev.get('generating') or n.get('seed_exists')!=prev.get('seed_exists')):self.show('lobby')
        elif self.page in ('overview','stats','grave','live') and (any(n.get(k)!=prev.get(k) for k in ('run','pairs','badges','players','ready','live','archived_deaths','death_stats_from') if self.page in ('stats','live') or k!='live') or (self.page=='overview' and [(x or {}).get('badges') is not None for x in n['live']]!=[(x or {}).get('badges') is not None for x in prev['live']])):
            old=self.canvas.yview()[0]; self.show(self.page); self.root.update_idletasks(); self.canvas.yview_moveto(old)
        elif self.page=='overview' and n.get('live')!=prev.get('live'):
            self.sync_overview_teams(n)
        if self.simulation:self.refresh_bot_controls()
        if ready and n['run_token']==prev['run_token']:
            known={x['area'] for x in prev['pairs'] if core.visible_pair(x,True)}; new=[x['area'] for x in n['pairs'] if core.visible_pair(x,True) and x['area'] not in known]
            if new: self.root.bell(); self.announce('Soul Link verloren: '+', '.join(new))
            else:
                old_links={x['area'] for x in prev['pairs'] if core.visible_pair(x,False)}
                new_links=[x['area'] for x in n['pairs'] if core.visible_pair(x,False) and x['area'] not in old_links]
                if new_links:self.announce('Neuer Soul Link: '+', '.join(new_links))
    def poll(self):
        if getattr(self,'v5_sim',None):
            self.root.after(1400,self.poll);self.v5_sim_poll();return
        if getattr(self,'v5_id',None):
            self.root.after(1400,self.poll);self.v5_poll();return
        if self.pending_seed and self.remote and not self.net_busy and not self.busy:
            self.retry_seed()
        elif self.remote and not self.net_busy:
            remote=self.remote; self.net_busy=True
            def ok(n):
                self.net_busy=False
                if self.remote!=remote:return
                recovered=not self.remote_connected;self.remote_connected=True
                if n!=self.s:self.accept(n)
                if recovered and self.page in (*self.LOBBY_PAGES,'lobby'):self.show(self.page)
                self.connection.config(text='Lobby verbunden')
                if self.s['players'][1]!=self.local_name:self.act('name',value=self.local_name)
            def fail(e):
                self.net_busy=False;was_connected=self.remote_connected;self.remote_connected=False;self.live_signature=None;self.live_sample=None
                self.connection.config(text='Verbindung unterbrochen')
                if was_connected and self.page in (*self.LOBBY_PAGES,'lobby'):self.show(self.page)
            op=self.presence_payload()
            self.worker(lambda:self.request(remote,op),ok,fail)
        elif not self.remote and (self.server or not self.busy):
            if self.server:
                if not self.simulation:self.server.expire_guest()
                self.publish_presence()
            with core.LOCK: n=copy.deepcopy(self.get_host_state())
            if n['rev']!=self.s['rev']: self.accept(n)
        self.root.after(1400,self.poll)
    def tick_label(self):
        if self.page=='overview' and hasattr(self,'elapsed') and self.elapsed.winfo_exists(): self.elapsed.config(text='Dauer seit Runstart: '+duration(time.time()-self.s['start']))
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
    def correct_pair(self):
        sel=self.pair_tree.selection()
        if not sel:return self.announce('Wähle ein Paar.')
        row=self.s['pairs'][int(sel[0])]
        if row.get('status')=='Tot' and row.get('cause')=='K. o. automatisch erkannt' and row.get('death_player')==self.player:
            if DIALOG.askyesno('Fehlerkennung korrigieren','Nur zurücksetzen, wenn tatsächlich kein K. o. stattgefunden hat. Beide Pokémon sind danach wieder als Box eingetragen.',parent=self.root):self.act('correct_death',index=int(sel[0]))
            return
        player=self.player;token=self.s['run_token'];area=row['area'];original=row['mons'][player];ident=row.get('ids',[None,None])[player]
        name=DIALOG.askstring('Pokémonname korrigieren','Anzeigename des eigenen Pokémon:',initialvalue=original,parent=self.root)
        if name is None:return
        name=name.strip()[:40]
        if not name or name==original:return
        if name.upper()=='FEHLGESCHLAGEN':return self.announce('Bitte einen Pokémonnamen eingeben.')
        if self.player!=player or self.s['run_token']!=token:return self.announce('Der Run hat sich geändert. Bitte erneut auswählen.')
        index=next((i for i,x in enumerate(self.s['pairs']) if x['area']==area and x['mons'][player]==original and x.get('ids',[None,None])[player]==ident and core.visible_pair(x)),None)
        if index is None:return self.announce('Das Paar hat sich geändert. Bitte erneut auswählen.')
        self.act('correct',index=index,name=name)
    def assign_pair(self):
        # Also works without a selected complete pair; unresolved or one-sided entries are hidden.
        sel=self.pair_tree.selection();p=self.player;token=self.s['run_token']
        mons=list(self.s['observations'][p].values())
        if getattr(self,'v5_id',None) or getattr(self,'v5_sim',None):
            current={m['id'] for m in (self.s['live'][p] or {}).get('mons',[])};mons=[m for m in mons if m['id'] in current]
        if not mons:return self.announce('Noch keine eigenen Pokémon erkannt.')
        assigned={x.get('ids',[None,None])[p]:x for x in self.s['pairs']}
        win=tk.Toplevel(self.root);win.title('Herkunft / Zuordnung');win.configure(bg=C['bg']);win.transient(self.root);desktop.set_icon(win)
        wrap,body=card(win,'Pokémon zuordnen','Geschenke und Starter haben eigene Einträge. Bei unklarer Herkunft mit deinem Partner dasselbe Gebiet wählen.');wrap.pack(fill='both',expand=True,padx=12,pady=12);win.geometry('680x530')
        tree=self.tree(body,[('name','Pokémon',145),('area','Erhaltungsort',150),('assigned','Zuordnung',210)],7)
        for i,m in enumerate(mons):
            row=assigned.get(m['id']);tree.insert('','end',iid=str(i),values=(m['name'],live.area_name(m['location']) or 'Unbekannt',row['area'] if row else live.pair_area(m) or 'Unklar'))
        options=list(dict.fromkeys([*live.GIFT_AREAS,*live.LOCATIONS.values(),*[x['area'] for x in self.s['pairs']]]))
        var=tk.StringVar(value=self.s['pairs'][int(sel[0])]['area'] if sel else '')
        label(body,'Soul-Link-Gebiet (oder eindeutigen Geschenknamen eingeben)',10,muted=True).pack(fill='x',pady=(4,2));ttk.Combobox(body,textvariable=var,values=options).pack(fill='x')
        def choose(e=None):
            chosen=tree.selection()
            if chosen:
                m=mons[int(chosen[0])];row=assigned.get(m['id'])
                if not sel:var.set(row['area'] if row else live.pair_area(m) or '')
        tree.bind('<<TreeviewSelect>>',choose)
        def apply():
            chosen=tree.selection()
            if not chosen or not var.get().strip():return self.announce('Pokémon und Gebiet wählen.')
            if token!=self.s['run_token'] or p!=self.player:return win.destroy()
            if self.act('classify',id=mons[int(chosen[0])]['id'],area=var.get()):win.destroy()
        Button(body,'Zuordnen',apply,accent=True).pack(fill='x',pady=8);win.grab_set()
    def progress(self):
        n=DIALOG.askinteger('Fortschritt','Orden 0–8, Top 4 = 9, Champion = 10',initialvalue=self.s['badges'][self.player],minvalue=0,maxvalue=10,parent=self.root)
        if n is not None:self.act('progress',value=n)
    def reset(self):
        self.show('randomizer')
    def start_simulation(self):
        if hasattr(self,'v5_runtime'):return self.v5_sim_start()
        if self.server or self.remote or self.busy or self.net_busy or self.pending_seed:return self.announce('Bitte echte Lobby und laufende Vorgänge zuerst beenden.')
        try:
            server=core.Server(('127.0.0.1',0),core.Handler); server.token=secrets.token_urlsafe(18)
            n=core.fresh();n['players']=[self.local_name,'Bot'];n['seeded'][0]=True;n['connected'][0]=True
            server.memory_state=n
            self.server=server;self.bot_saved=None;self.bot_auto_seed_token=None;self.game_active=False;self.bot_game_active=False;self.bot_generating=False;self.simulation=True;self.bot_connected=False;self.sim_pause_live=False;self.bot_message='Testlobby gestartet. Bot verbinden.';self.player=0
            threading.Thread(target=server.serve_forever,daemon=True).start()
            self.reader=live.Reader();self.live_signature=None;self.live_sample=None;self.s=copy.deepcopy(n);self.lobby_text='Lokale Testlobby · keine echten Run-Daten';self.root.title(desktop.TITLE+' · TEST')
            self.show('settings');self.announce('Testlobby gestartet. Bot verbinden.')
        except Exception as e:self.error('Testlobby',e)
    def stop_simulation(self):
        if getattr(self,'v5_sim',None):return self.v5_sim_stop()
        if not self.simulation or self.bot_busy or self.net_busy or self.busy:return
        self.cancel_bot_seed();self.bot_auto_seed_token=None;self.server.shutdown();self.server.server_close();self.server=None;self.game_active=False;self.simulation=False;self.bot_connected=False;self.sim_pause_live=False;self.player=0
        self.reader=live.Reader();self.live_sample=None;self.live_signature=None;self.sync_local_identity();self.lobby_text='Keine Verbindung eingerichtet.';self.root.title(desktop.TITLE);self.show(self.page or 'overview');self.announce('Testlobby beendet. Echte Seed-Erstellungen bleiben erhalten.')
    def build_developer(self):
        if hasattr(self,'v5_runtime'):return self.v5_build_simulator()
        b=self.section('Lobby-Simulator','Bot-Ereignisse bleiben im Arbeitsspeicher. Ein echter neuer Seed im Randomizer setzt deinen Spielstand zurück und startet einen neuen Run.')
        if not self.simulation:
            Button(b,'Testlobby starten',self.start_simulation,accent=True).pack(fill='x');return
        self.bot_label=label(b,'Bot · '+('Verbunden' if self.bot_connected else 'Getrennt')+f'  /  Test-Run {self.s["run"]}',12,bold=True);self.bot_label.pack(fill='x',pady=4)
        self.actionrow(b,[('Bot trennen' if self.bot_connected else 'Bot verbinden',self.toggle_bot,True),('Testlobby beenden',self.stop_simulation,False),('Host-Runwechsel simulieren',self.simulate_host_seed,False)])
        Button(b,'Echten neuen Seed erstellen',self.reset,accent=True,icon='shuffle').pack(fill='x',pady=(4,4))
        self.actionrow(b,[('Bot-Spiel schließen' if self.bot_game_active else 'Bot-Spiel starten',self.toggle_bot_game,False),('Bot-Seed abschließen' if self.bot_generating else 'Bot-Seed-Erstellung simulieren',self.finish_bot_seed if self.bot_generating else self.begin_bot_seed,False)])
        b=self.section('Bot-Spielereignisse','Ereignisse werden als echte Lobby-HTTP-Anfragen gesendet. Fanggebiet, Pokémon-ID und Name gelten für neue Fänge. Für eine Entwicklung ein vorhandenes Pokémon auswählen; die neue Entwicklungsstufe wird separat abgefragt.')
        if not hasattr(self,'bot_area'):self.bot_area=tk.StringVar(value='Route 2');self.bot_species=tk.StringVar(value='448');self.bot_name=tk.StringVar(value='Lucario');self.bot_choice=tk.StringVar()
        for title,var,options in [('Fanggebiet',self.bot_area,list(dict.fromkeys([*live.GIFT_AREAS,*live.LOCATIONS.values()]))),('Pokémon-ID (1–721)',self.bot_species,None),('Pokémonname',self.bot_name,None)]:
            label(b,title,10,muted=True).pack(fill='x',pady=(5,2))
            if options:ttk.Combobox(b,textvariable=var,values=options,state='readonly').pack(fill='x')
            else:entry(b,var).pack(fill='x')
        label(b,'Vorhandenes Pokémon für Aktionen',10,muted=True).pack(fill='x',pady=(8,2));self.bot_picker=ttk.Combobox(b,textvariable=self.bot_choice,state='readonly');self.bot_picker.pack(fill='x');self.refresh_bot_controls()
        self.actionrow(b,[(t,lambda k=k:self.bot_event(k),k=='catch') for t,k in [('Pokémon fangen','catch'),('Level +1','level'),('Entwicklung','evolve'),('Team / Box','move'),('K. o.','ko'),('Orden +1','badge')]])
        self.bot_event_label=label(b,self.bot_message,10,muted=True,wraplength=620);self.bot_event_label.pack(fill='x',pady=(12,0))
        if self.sim_pause_live:label(b,'Host-Runwechsel simuliert: das alte echte Spiel wird in diesem Test nicht erneut importiert. Erstelle einen echten neuen Seed, um das Live-Lesen fortzusetzen.',9,muted=True,wraplength=620).pack(fill='x',pady=6)
    def refresh_bot_controls(self):
        if self.page!='settings' or self.settings_tab!='developer' or not self.simulation:return
        mons=(self.s['live'][1] or {}).get('mons',[])
        selected_id=getattr(self,'bot_options',{}).get(self.bot_choice.get()) if hasattr(self,'bot_choice') else None
        self.bot_options={f'{m["name"]} · {live.pair_area(m) or live.area_name(m["location"]) or "?"} · {m["id"][:6]}':m['id'] for m in mons}
        if hasattr(self,'bot_picker') and self.bot_picker.winfo_exists():
            self.bot_picker.configure(values=list(self.bot_options))
            selected=next((key for key,ident in self.bot_options.items() if ident==selected_id),next(iter(self.bot_options),''))
            if self.bot_choice.get()!=selected:self.bot_choice.set(selected)
        if hasattr(self,'bot_label') and self.bot_label.winfo_exists():self.bot_label.config(text='Bot · '+('Verbunden' if self.bot_connected else 'Getrennt')+f'  /  Test-Run {self.s["run"]}')
        if hasattr(self,'bot_event_label') and self.bot_event_label.winfo_exists():self.bot_event_label.config(text=self.bot_message)
    def bot_feedback(self,message):
        self.bot_message=message
        if self.page=='settings' and self.settings_tab=='developer':
            pos=self.canvas.yview()[0];self.show('settings');self.root.update_idletasks();self.canvas.yview_moveto(pos)
        self.announce(message)
    def cancel_bot_seed(self):
        if self.bot_seed_job is not None:self.root.after_cancel(self.bot_seed_job);self.bot_seed_job=None
        self.bot_generating=False
    def toggle_bot(self):
        if getattr(self,'seed_generating',False):return self.announce('Host-Seed wird erstellt.')
        if not self.simulation:return
        if self.bot_busy:return self.announce('Bot-Aktion läuft bereits.')
        if self.bot_connected:
            if self.s['live'][1] is not None:self.bot_saved=(self.s['run_token'],copy.deepcopy(self.s['live'][1]))
            self.cancel_bot_seed();self.bot_connected=False;self.bot_game_active=False;self.publish_presence();self.bot_feedback('Bot-Verbindung getrennt.');return
        self.bot_event('connect')
    def toggle_bot_game(self):
        if getattr(self,'seed_generating',False):return self.announce('Host-Seed wird erstellt.')
        if not self.simulation or not self.bot_connected:return self.announce('Bot zuerst verbinden.')
        if self.bot_busy:return self.announce('Bot-Aktion läuft bereits.')
        if self.bot_generating:return self.announce('Bot-Seed wird noch erstellt.')
        if not self.s['seeded'][1]:return self.announce('Zuerst einen Bot-Seed erstellen.')
        if self.bot_game_active:
            if self.s['live'][1] is not None:self.bot_saved=(self.s['run_token'],copy.deepcopy(self.s['live'][1]))
            self.bot_game_active=False;self.publish_presence();self.bot_feedback('Bot-Spiel geschlossen.')
        else:
            self.bot_game_active=True;self.publish_presence();self.bot_feedback('Bot-Spiel gestartet.')
            if self.bot_saved and self.bot_saved[0]==self.s['run_token'] and self.bot_saved[1]:self.bot_event('resume')
    def begin_bot_seed(self):
        if getattr(self,'seed_generating',False):return self.announce('Host-Seed wird erstellt.')
        if not self.simulation or not self.bot_connected:return self.announce('Bot zuerst verbinden.')
        if self.bot_busy or self.bot_generating:return self.announce('Bot-Aktion läuft bereits.')
        if self.s['live'][1] is not None:self.bot_saved=(self.s['run_token'],copy.deepcopy(self.s['live'][1]))
        self.bot_generating=True;self.bot_game_active=False;self.publish_presence()
        token=self.s['run_token'];server=self.server
        def complete():
            self.bot_seed_job=None
            if self.simulation and self.server is server and self.s['run_token']==token and self.bot_connected and self.bot_generating:self.finish_bot_seed()
        self.bot_seed_job=self.root.after(3500,complete);self.bot_feedback('Bot-Seed wird erstellt …')
    def finish_bot_seed(self):
        if not self.simulation or not self.bot_connected or not self.bot_generating:return
        if self.bot_busy:
            self.bot_seed_job=self.root.after(200,self.finish_bot_seed);return
        if self.bot_seed_job is not None:self.root.after_cancel(self.bot_seed_job);self.bot_seed_job=None
        self.bot_event('seed')
    def simulate_host_seed(self):
        if getattr(self,'seed_generating',False):return self.announce('Host-Seed wird erstellt.')
        if not self.simulation or self.bot_busy or self.net_busy or self.busy:return self.announce('Bitte laufende Synchronisation abwarten.')
        if self.act('seed'):
            self.cancel_bot_seed();self.bot_saved=None;self.bot_game_active=False;self.sim_pause_live=True;self.game_active=False;self.publish_presence();self.live_status='Test: Host-Runwechsel simuliert';self.bot_feedback('Neuer Test-Run. Bot muss seinen Seed erstellen.')
    def bot_event(self,kind):
        if getattr(self,'seed_generating',False):return self.announce('Host-Seed wird erstellt.')
        if not self.simulation:return
        if self.bot_busy:return self.announce('Bot-Aktion läuft bereits.')
        if kind!='connect' and not self.bot_connected:return self.announce('Bot zuerst verbinden.')
        if kind not in ('connect','seed') and (self.bot_generating or not self.bot_game_active):return self.announce('Bot-Spiel starten und Seed bestätigen.')
        remote=(f'http://127.0.0.1:{self.server.server_port}',self.server.token);token=self.s['run_token']
        species=self.bot_species.get() if hasattr(self,'bot_species') else ''; name=self.bot_name.get() if hasattr(self,'bot_name') else ''; area=self.bot_area.get() if hasattr(self,'bot_area') else ''; ident=getattr(self,'bot_options',{}).get(self.bot_choice.get()) if hasattr(self,'bot_choice') else None
        if kind=='evolve':
            mon=next((m for m in (self.s['live'][1] or {}).get('mons',[]) if m['id']==ident),None)
            if mon is None:return self.announce('Bot-Pokémon für die Entwicklung auswählen.')
            species=DIALOG.askinteger('Entwicklung',f'{mon["name"]} · aktuelle ID {mon["species"]}\nNeue Pokémon-ID der Entwicklungsstufe (1–721):',parent=self.root,initialvalue=mon['species'],minvalue=1,maxvalue=721)
            if species is None:return
            if species==mon['species']:return self.announce('Bitte eine andere Pokémon-ID für die Entwicklung eingeben.')
            name=DIALOG.askstring('Entwicklung',f'Neuer Pokémonname für ID {species} (oder beibehaltener Spitzname):',parent=self.root)
            if name is None:return
            name=name.strip()[:32]
            if not name:return self.announce('Bitte einen Pokémonnamen eingeben.')
            if not self.simulation or token!=self.s['run_token'] or not self.bot_game_active or self.bot_busy or self.bot_generating or getattr(self,'seed_generating',False):return self.announce('Test-Run oder Bot-Status hat sich geändert.')
        self.bot_busy=True
        def run():
            # Keep event tied to its original run, retry only explicit revision conflicts.
            for attempt in range(4):
                n=self.request(remote)
                if n['run_token']!=token:raise ValueError('Test-Run hat gewechselt.')
                op=dict(kind='snapshot',protocol=44,rev=n['rev'],run_token=token,snapshot=self.bot_saved[1]) if kind=='resume' else core.bot_operation(n,kind,species=species,name=name,area=area,ident=ident)
                try:
                    result=self.request(remote,op)
                    if kind=='evolve':
                        updated=next((m for m in (result['live'][1] or {}).get('mons',[]) if m['id']==ident),None)
                        if not updated or updated['species']!=species or updated['name']!=name:raise ValueError('Entwicklung wurde nicht übernommen.')
                    return result
                except ValueError as e:
                    if 'Stand geändert' not in str(e):raise
            raise ValueError('Test-Ereignis: zu viele Revisionskonflikte.')
        def done(n):
            self.bot_busy=False
            if not self.simulation:return
            if kind=='connect':self.bot_connected=True
            if kind=='seed':self.cancel_bot_seed();self.bot_game_active=False;self.bot_auto_seed_token=None
            self.bot_message={'connect':'Bot verbunden','catch':'Fang übertragen','level':'Level übertragen','evolve':'Entwicklung übertragen','move':'Teamwechsel übertragen','ko':'K. o. übertragen','badge':'Orden übertragen','seed':'Bot-Seed fertig. Bot-Spiel starten.','resume':'Bot-Spiel gestartet. Team wiederhergestellt.'}[kind]
            with core.LOCK:n=copy.deepcopy(self.get_host_state())
            self.accept(n);self.publish_presence();self.bot_feedback(self.bot_message)
            if kind=='connect' and self.bot_auto_seed_token==self.s['run_token'] and not self.s['seeded'][1]:self.begin_bot_seed()
        def fail(e):
            self.bot_busy=False
            if kind=='seed':self.cancel_bot_seed();self.bot_game_active=False;self.publish_presence()
            self.bot_feedback(str(e))
        self.worker(run,done,fail)
    def build_general(self):
        b=self.section('Spielerprofil','Dein Name bleibt auf diesem PC gespeichert. Host = Spieler 1, Beitritt = Spieler 2.')
        self.name_var=tk.StringVar(value=self.local_name);entry(b,self.name_var).pack(fill='x',pady=(4,8))
        Button(b,'Spielername speichern',self.save_name,accent=True).pack(fill='x')
    def save_name(self):
        if self.net_busy or self.busy or self.bot_busy:return self.announce('Bitte laufende Synchronisation abwarten.')
        name=self.name_var.get().strip()[:40]
        if not name:return self.announce('Bitte einen Namen eingeben.')
        self.local_name=name;self.appearance['player_name']=name;desktop.save_prefs(self.appearance);self.refresh_header()
        if not self.remote and not self.simulation and not getattr(self,'v5_id',None):
            self.sync_local_identity();self.refresh_header();self.announce('Spielername gespeichert.')
        else:self.act('name',value=name)
    def register_remote_name(self,remote):
        for attempt in range(4):
            n=self.request(remote)
            try:return self.request(remote,dict(kind='name',player=1,protocol=44,rev=n['rev'],run_token=n['run_token'],value=self.local_name))
            except ValueError as e:
                if 'Stand geändert' not in str(e):raise
        raise ValueError('Spielername konnte nicht synchronisiert werden. Bitte erneut verbinden.')
    def host(self):
        if hasattr(self,'v5_runtime'):return self.v5_create()
        if localdata.PREVIEW:return self.announce('Lobby im isolierten Einzelspieler-Test nicht verfügbar.')
        if self.update_busy: return
        if self.remote or self.server or self.busy or self.net_busy:return
        try:
            self.player=0;self.sync_local_identity()
            self.server=core.Server(('0.0.0.0',8765),core.Handler); self.server.token=secrets.token_urlsafe(18);self.game_active=False;self.reader=live.Reader();self.live_sample=None;self.live_signature=None
            with core.LOCK:
                n=core.new_lobby(core.STATE,self.local_name);n['connected'][0]=True;self.commit_host_state(n);self.s=copy.deepcopy(n)
            threading.Thread(target=self.server.serve_forever,daemon=True).start(); self.player=0; ips=socket.gethostbyname_ex(socket.gethostname())[2]; self.host_ips=list(dict.fromkeys(ip for ip in ips if not ip.startswith('127.'))); self.lobby_text='Host-IP: '+', '.join(ips)+'\nPort 8765\nLobby-Code: '+self.server.token; self.show('lobby')
        except Exception as e:
            if self.server:self.server.server_close(); self.server=None
            self.error('Lobby',e)
    def copy_code(self):
        if self.server:self.root.clipboard_clear(); self.root.clipboard_append(self.server.token); self.announce('Lobby-Code kopiert.')
    def join(self):
        if hasattr(self,'v5_runtime'):return self.v5_join_new()
        if localdata.PREVIEW:return self.announce('Lobby im isolierten Einzelspieler-Test nicht verfügbar.')
        if self.update_busy: return
        if self.remote or self.server or self.net_busy or self.busy:return
        addr=DIALOG.askstring('Host','IP des Hosts (LAN / privates VPN):',parent=self.root)
        if not addr:return
        token=DIALOG.askstring('Lobby-Code','Code des Hosts:',parent=self.root)
        if not token:return
        remote=('http://'+addr.strip()+':8765',token.strip()); self.net_busy=True
        def ok(n):
            self.net_busy=False; self.remote=remote; self.remote_connected=True;self.game_active=False;self.player=1; self.s=core.migrate(n); self.reader=live.Reader();self.live_signature=None;self.live_sample=None;self.lobby_text='Verbunden mit '+addr; self.show('lobby')
            try:
                receipt=json.loads(self.seed_receipt.read_text(encoding='utf-8'))
                if receipt=={'host':remote[0],'run_token':self.s['run_token']}:self.pending_seed=(remote,self.s['run_token']);self.retry_seed()
            except (OSError,ValueError):pass
        def fail(e): self.net_busy=False; self.error('Lobby',e)
        self.worker(lambda:self.register_remote_name(remote),ok,fail)
    def disconnect(self):
        if getattr(self,'v5_id',None):return self.v5_disconnect()
        if self.simulation:return self.stop_simulation()
        if self.net_busy or self.busy:return
        self.pending_seed=None
        if self.server:
            self.server.shutdown();self.server.server_close();self.server=None
            with core.LOCK:self.commit_host_state(core.new_lobby(core.STATE,self.local_name))
        if self.remote:
            remote=self.remote;token=self.s['run_token']
            self.worker(lambda:self.request(remote,dict(kind='presence',protocol=44,run_token=token,connected=False,game=False)),lambda _:None,lambda _:None)
            self.remote=None; self.s=copy.deepcopy(core.STATE)
        self.remote_connected=False;self.game_active=False
        self.player=0;self.sync_local_identity();self.reader=live.Reader();self.live_signature=None;self.live_sample=None; self.lobby_text='Keine Verbindung eingerichtet.'; self.show('lobby')
    def update_ui(self,text,button='Updaten',enabled=False):
        self.update_status.config(text=text,fg=C['green'] if text.endswith('Aktuell') else C['text'] if enabled else C['muted']);self.update_button.label=button;self.update_button.set_enabled(enabled)
        if getattr(self,'update_dialog',None) is not None:self.update_dialog_status.config(text=text)
    def update_tick(self):
        self.update_timer=self.root.after(10000,self.update_tick)
        self.check_update()
    def check_update(self):
        if localdata.PREVIEW or self.update_busy or self.update_check_busy:return
        self.update_check_busy=True
        def ok(m):
            self.update_check_busy=False;self.update_available=m
            self.update_ui('V'+m['version']+' · Update verfügbar' if m else 'V'+VERSION+' · Aktuell','Jetzt updaten' if m else 'Updaten',bool(m))
        def fail(e):
            self.update_check_busy=False
            self.update_ui('Update-Server nicht erreichbar','Jetzt updaten' if self.update_available else 'Updaten',bool(self.update_available))
        self.worker(updater.check,ok,fail)
    def install_update(self):
        if localdata.PREVIEW:return
        if self.update_busy or not self.update_available:return
        if self.update_check_busy:return self.announce('Update-Prüfung läuft gerade.')
        if self.busy or self.launch_busy or getattr(self,'detect_busy',False): return self.announce('Bitte laufenden Vorgang abschließen.')
        if self.net_busy or getattr(self,'bot_busy',False):return self.announce('Bitte Synchronisation abschließen.')
        if getattr(self,'v5_sim',None):
            if self.v5_sim.session.pending():return self.announce('Test-Seed-Auftrag zuerst abschließen.')
        elif getattr(self,'v5_id',None):
            if self.v5_runtime.pending(self.v5_env) or self.v5_report or self.v5_runtime.profiles._pending():return self.announce('Gemeinsamen Seed-Auftrag zuerst abschließen.')
        elif self.server or self.remote:return self.announce('Bitte Testlobby vor dem Update trennen.')
        self.capture_draft()
        if self.setup_dirty and not self.save_setup():return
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
        if getattr(self,'v5_sim',None):self.v5_sim.clear_resume()
        if getattr(self,'v5_id',None):self.v5_runtime.clear_resume(self.v5_id)
        self.dismiss_update_dialog(); self.update_busy=False; self.busy=False; self.update_ui('Update fehlgeschlagen','Jetzt updaten',bool(self.update_available)); self.error('Update',e)
    def update_downloaded(self,work):
        if work is None:
            self.dismiss_update_dialog(); self.update_busy=False; self.busy=False; self.update_available=None;self.update_ui('V'+VERSION+' · Aktuell'); self.announce('Keine neuere Version verfügbar.'); return
        try:
            self.persist_geometry()
            if getattr(self,'v5_id',None):self.v5_runtime.remember_resume(self.v5_id)
            if getattr(self,'v5_sim',None):self.v5_sim.remember_resume()
            updater.start_helper(work)
        except Exception as e:
            self.update_failed(e); return
        self.root.destroy()
    def close(self):
        if self.update_busy: return DIALOG.showinfo('Update','Update läuft.',parent=self.root)
        if self.busy or self.launch_busy:return DIALOG.showinfo('Soul Link Manager','Ein Vorgang läuft. Schließen ist erst nach Abschluss möglich.',parent=self.root)
        self.capture_draft()
        if self.setup_dirty and self.config_confirmed:self.save_setup(quiet=True)
        if self.net_busy:return DIALOG.showinfo('Lobby','Eine Synchronisation läuft gerade.',parent=self.root)
        if self.bot_busy:return self.announce('Bitte Bot-Ereignis abwarten.')
        if getattr(self,'v5_sim',None):
            try:self.v5_sim.close()
            except Exception as e:return self.error('Testlobby speichern',e)
            self.persist_geometry();self.root.destroy();return
        if getattr(self,'v5_id',None):
            try:self.v5_runtime.close()
            except Exception as e:return self.error('Lobby speichern',e)
            self.persist_geometry();self.root.destroy();return
        if self.server:
            if self.simulation:self.cancel_bot_seed()
            self.server.shutdown();self.server.server_close()
            if not self.simulation:
                with core.LOCK:self.commit_host_state(core.new_lobby(core.STATE,self.local_name))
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
        # V5 must never erase the old tracker on startup. Lobby records are independent.
        if localdata.PREVIEW and not core.STATE['seeded'][0]:
            core.STATE['seeded'][0]=True;core.persist(core.STATE)
        root.deiconify(); App(root); root.update_idletasks()
        ready=os.environ.pop('SLM_UPDATE_READY',None)
        if ready: pathlib.Path(ready).write_text('ready',encoding='utf-8')
        root.mainloop()
    except Exception as e:
        logging.exception('Programmstart'); messagebox.showerror('Programmstart',str(e),parent=root); root.destroy(); sys.exit(1)
