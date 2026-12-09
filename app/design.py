"""Theme tokens and anti-aliased outline icons, using only the standard library."""
import math, struct, zlib, base64, tkinter as tk
from functools import lru_cache
THEMES={
 'Crimson': ('#171719','#111215','#252527','#2c2d32','#38383b','#f2eff0','#a6a4aa','#ce3655','#df526e','#39252e','#8fd0a9','#dfba88'),
 'Amethyst': ('#18151e','#131019','#26212f','#30283d','#41364f','#f3eef8','#b4a9c2','#7952ac','#946ac9','#37294c','#8ed0ac','#dfba88'),
 'Midnight': ('#111923','#0e141d','#222d3b','#293749','#394b60','#edf3fb','#a5b5c9','#476fa5','#5f89bd','#243c56','#90cfb2','#dfba88'),
 'Forest': ('#141b17','#101612','#242e28','#2e3b32','#3b5142','#edf4ed','#a5b7aa','#427b59','#518f69','#2d4435','#9cd8ac','#dfba88'),
 'Ivory': ('#f2eee7','#e8e2d9','#fcf9f4','#eae3da','#cfc4b7','#302b28','#6d635b','#926b51','#7c563e','#e6d6c6','#347550','#8a5d19'),
 'Monochrome': ('#171717','#101010','#262626','#303030','#414141','#f2f2f2','#a8a8a8','#666666','#777777','#383838','#b2d7bd','#dfba88'),
}
KEYS=('bg','side','card','raised','edge','text','muted','red','hover','soft','green','warn')

def palette(name):
    p=dict(zip(KEYS,THEMES.get(name,THEMES['Crimson'])))
    p['accent_text']='#ffffff'; p['navbase']=p['raised']; p['navgroup']=p['card']; p['disabled']='#777780' if name=='Crimson' else '#81766f' if name=='Ivory' else p['muted']; p['danger']='#a52e48' if name=='Ivory' else '#eb8091'; p['navhover']=p['raised']; p['secondary_plot']='#79849b' if name!='Ivory' else '#667b95'
    return p

NAV=[('overview','Übersicht','dashboard'),('pairs','Soul Links','link'),('live','Live-Tracker','activity'),('stats','Statistiken','chart'),('grave','Friedhof','skull'),('randomizer','Randomizer','shuffle'),('lobby','Lobby','users'),('settings','Einstellungen','settings')]

# Shared dimensions and semantic icon strokes (24-unit viewbox).
BUTTON_HEIGHT=54
CARD_PADDING=18
CARD_RADIUS=16
ICONS={
 'activity': [('line',[(2,12),(6,12),(9,5),(14,19),(17,12),(22,12)])],
 'dashboard': [('rect',(3,3,10,10)),('rect',(14,3,21,10)),('rect',(3,14,10,21)),('rect',(14,14,21,21))],
 'link': [('path',[(9,7),(12,4),(17,4),(20,7),(20,11),(16,15)]),('path',[(8,9),(4,13),(4,17),(7,20),(11,20),(15,16)]),('line',[(9,15),(15,9)])],
 'chart': [('line',[(4,20),(4,4)]),('line',[(4,20),(21,20)]),('line',[(9,16),(9,11)]),('line',[(14,16),(14,6)]),('line',[(19,16),(19,9)])],
 'shuffle': [('path',[(3,6),(7,6),(11,12),(16,18),(21,18)]),('line',[(18,15),(21,18),(18,21)]),('path',[(3,18),(7,18),(9,15)]),('path',[(14,9),(16,6),(21,6)]),('line',[(18,3),(21,6),(18,9)])],
 'users': [('oval',(5,3,13,11)),('path',[(2,21),(2,17),(5,14),(13,14),(16,17),(16,21)]),('arc',(13,3,21,11, -80,160)),('path',[(18,14),(21,16),(22,21)])],
 'user': [('oval',(8,3,16,11)),('path',[(4,21),(4,17),(7,14),(17,14),(20,17),(20,21)])],
 'bot': [('rect',(4,7,20,20)),('line',[(12,7),(12,3)]),('line',[(9,12),(9,13)]),('line',[(15,12),(15,13)]),('line',[(8,17),(16,17)])],
 'skull': [('path',[(8,21),(8,18),(4,15),(3,10),(5,5),(9,3),(15,3),(19,5),(21,10),(20,15),(16,18),(16,21)]),('line',[(8,21),(16,21)]),('oval',(6,9,10,13)),('oval',(14,9,18,13)),('line',[(12,18),(12,21)])],
 'settings': [('line',[(3,6),(7,6)]),('line',[(11,6),(21,6)]),('line',[(3,12),(14,12)]),('line',[(18,12),(21,12)]),('line',[(3,18),(9,18)]),('line',[(13,18),(21,18)]),('oval',(7,4,11,8)),('oval',(14,10,18,14)),('oval',(9,16,13,20))],
 'play': [('line',[(7,4),(20,12),(7,20),(7,4)])],
 'menu': [('rect',(3,4,21,20)),('line',[(9,4),(9,20)]),('line',[(16,9),(13,12),(16,15)])],
 'refresh': [('arc',(3,3,21,21,30,290)),('line',[(21,3),(21,9),(15,9)])],
 'download': [('line',[(12,3),(12,16)]),('line',[(7,11),(12,16),(17,11)]),('line',[(4,20),(20,20)])],
 'copy': [('rect',(8,8,21,21)),('line',[(16,5),(16,3),(3,3),(3,16),(5,16)])],
 'logout': [('line',[(10,4),(4,4),(4,20),(10,20)]),('line',[(9,12),(21,12)]),('line',[(17,8),(21,12),(17,16)])],
 'plus': [('line',[(12,5),(12,19)]),('line',[(5,12),(19,12)])],
 'check': [('line',[(4,12),(9,17),(20,6)])],
 'wifi': [('arc',(1,5,23,23,45,90)),('arc',(6,10,18,22,45,90)),('oval',(11,18,13,20))],
 'book': [('path',[(12,5),(7,3),(3,4),(3,19),(7,18),(12,20),(17,18),(21,19),(21,4),(17,3),(12,5)]),('line',[(12,5),(12,20)])],
}

def _vector_icon(canvas,name,x,y,color,size=20):
    scale=size/24; stroke=max(1.7,2.1*scale)
    for kind,coords in ICONS.get(name,[]):
        if kind in ('line','path'):
            xy=[v for px,py in coords for v in (x+px*scale,y+py*scale)]
            canvas.create_line(*xy,fill=color,width=stroke,capstyle='round',joinstyle='round',smooth=kind=='path',splinesteps=12)
        else:
            a,b,c,d=coords[:4];xy=(x+a*scale,y+b*scale,x+c*scale,y+d*scale)
            if kind=='oval':canvas.create_oval(*xy,outline=color,width=stroke)
            elif kind=='rect':canvas.create_rectangle(*xy,outline=color,width=stroke)
            else:canvas.create_arc(*xy,start=coords[4],extent=coords[5],style='arc',outline=color,width=stroke)


def _segments(name):
    """Convert each path to short line segments with curved corners."""
    for kind,coords in ICONS.get(name,[]):
        if kind=='rect':
            x,y,a,b=coords;points=[(x,y),(a,y),(a,b),(x,b),(x,y)]
        elif kind in ('oval','arc'):
            x,y,a,b=coords[:4];start,extent=coords[4:] if kind=='arc' else (0,360)
            n=max(6,int(abs(extent)/9));points=[((x+a)/2+(a-x)/2*math.cos(math.radians(start+extent*i/n)),(y+b)/2-(b-y)/2*math.sin(math.radians(start+extent*i/n))) for i in range(n+1)]
        elif kind=='path' and len(coords)>2:
            points=[coords[0]]
            for i in range(1,len(coords)-1):
                a,b,c=coords[i-1:i+2]
                # Quadratic fillet at each interior point, leaving the straight sections intact.
                first=(b[0]+(a[0]-b[0])*.25,b[1]+(a[1]-b[1])*.25);last=(b[0]+(c[0]-b[0])*.25,b[1]+(c[1]-b[1])*.25)
                points.append(first)
                for j in range(1,5):
                    t=j/4;points.append(((1-t)**2*first[0]+2*t*(1-t)*b[0]+t*t*last[0],(1-t)**2*first[1]+2*t*(1-t)*b[1]+t*t*last[1]))
            points.append(coords[-1])
        else:points=coords
        yield from zip(points,points[1:])

@lru_cache(maxsize=256)
def icon_png(name,size,color):
    """Supersampled transparent PNG; no Pillow or other installation needed."""
    size=int(size);aa=4;dim=size*aa;scale=dim/24;radius=1.02*scale
    mask=bytearray(dim*dim)
    for (x,y),(a,b) in _segments(name):
        x,y,a,b=(v*scale for v in (x,y,a,b));dx=a-x;dy=b-y;den=dx*dx+dy*dy
        for iy in range(max(0,int(min(y,b)-radius-1)),min(dim,int(max(y,b)+radius+2))):
            for ix in range(max(0,int(min(x,a)-radius-1)),min(dim,int(max(x,a)+radius+2))):
                px=ix+.5;py=iy+.5;t=max(0,min(1,((px-x)*dx+(py-y)*dy)/den)) if den else 0
                if (px-x-t*dx)**2+(py-y-t*dy)**2<=radius*radius:mask[iy*dim+ix]=1
    rgb=bytes.fromhex(color.lstrip('#'));rows=bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            count=sum(sum(mask[(y*aa+j)*dim+x*aa:(y*aa+j)*dim+x*aa+aa]) for j in range(aa))
            rows.extend(rgb);rows.append(round(255*count/(aa*aa)))
    def chunk(t,data):return struct.pack('>I',len(data))+t+data+struct.pack('>I',zlib.crc32(t+data)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',size,size,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(rows))+chunk(b'IEND',b'')

def draw_icon(canvas,name,x,y,color,size=20):
    if name not in ICONS:return
    try:
        root=canvas._root();cache=getattr(root,'_slm_icon_cache',None)
        if cache is None:cache={};root._slm_icon_cache=cache
        key=(name,int(size),color)
        if key not in cache:cache[key]=tk.PhotoImage(master=root,data=base64.b64encode(icon_png(*key)))
        canvas.create_image(round(x),round(y),anchor='nw',image=cache[key])
    except (tk.TclError,AttributeError):_vector_icon(canvas,name,x,y,color,size)
