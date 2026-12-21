"""Local Windows ROM/reset service. Never reads or edits cheat files."""
from pathlib import Path
import csv, hashlib, json, os, re, shutil, stat, struct, subprocess, tempfile, time
import startsave
from localdata import DATA_DIR, PREVIEW

ROOT = Path(__file__).resolve().parent.parent
CONFIG = DATA_DIR / 'config.json'
TEMPLATE = DATA_DIR / 'start_template.bin'
TITLE = 0x0004000000055E00
TITLE_FOLDER = '00055e00'
DEST = 'RandomizedSeed.cxi'
KEYS = ('jar','rom','settings','output','saveParent','java','azahar')
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def atomic_json(path, data):
    path = Path(path)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush(); os.fsync(f.fileno())
        except BaseException:
            f.close(); tmp.unlink(missing_ok=True); raise
    try: os.replace(tmp, path)
    finally: tmp.unlink(missing_ok=True)


def read_config(folder=DATA_DIR):
    folder = Path(folder)
    for p in (folder/'config.json', folder/'internal'/'config.json'):
        if p.is_file():
            c = json.loads(p.read_text(encoding='utf-8-sig'))
            if not isinstance(c, dict): raise ValueError('config.json ist ungültig.')
            break
    else: c = {}
    for p in (folder/'azahar_path.txt', folder/'internal'/'azahar_path.txt'):
        if not c.get('azahar') and p.is_file():
            c['azahar'] = p.read_text(encoding='utf-8-sig').strip()
    return {**{k:'' for k in KEYS}, 'auto_launch':True, 'use_template':False, 'candy_stacks':2, 'level_cap':False, **c}


def clean_path(value):
    return Path(os.path.expandvars(str(value).strip().strip('"'))).expanduser().absolute()


def is_link(p):
    try:
        s = p.lstat()
        return stat.S_ISLNK(s.st_mode) or bool(getattr(s,'st_file_attributes',0) & 0x400)
    except FileNotFoundError: return False


def no_links(p):
    for x in (p, *p.parents):
        if is_link(x): raise ValueError(f'Verknüpfung/Junction nicht erlaubt: {x}')


def save_parent(value):
    if not str(value).strip(): raise ValueError('Spielstandpfad fehlt.')
    p = clean_path(value)
    no_links(p)
    for x in (p,*p.parents):
        if x.name.lower()==TITLE_FOLDER:
            p=x.parent; break
        if x.name.lower()=='00040000' and x.parent.name.lower()=='title':
            if x!=p: raise ValueError('Dieser Pfad gehört nicht zum Pokémon-Y-Ordner 00055e00.')
            p=x; break
    if p.name.lower()!='00040000' or p.parent.name.lower()!='title' or not p.is_dir():
        raise ValueError('Spielstand: Pfad aus Azahar einfügen (…/title/00040000/00055e00/…). Der Elternordner muss existieren.')
    no_links(p)
    return p


def program_id(path):
    with Path(path).open('rb') as f:
        header=f.read(0x200)
        if header[0x100:0x104]==b'NCSD':
            offset=int.from_bytes(header[0x120:0x124],'little')*0x200
            if not offset: return None
            f.seek(offset); header=f.read(0x200)
        if header[0x100:0x104]!=b'NCCH': return None
        return int.from_bytes(header[0x118:0x120],'little')


def validate(c, *, create_output=False, require_azahar=True):
    v = dict(c)
    for k,label in [('jar','Randomizer-JAR'),('rom','Original-ROM'),('settings','Einstellungen'),('java','Java')]+([('azahar','Azahar')] if require_azahar else []):
        if not str(c.get(k,'')).strip(): raise ValueError(f'{label} fehlt.')
        p=clean_path(c[k])
        if not p.is_file(): raise ValueError(f'{label} nicht gefunden: {p}')
        v[k]=str(p)
    if Path(v['jar']).suffix.lower()!='.jar': raise ValueError('Bitte PokeRandoZX.jar wählen.')
    if Path(v['settings']).suffix.lower()!='.rnqs': raise ValueError('Bitte eine .rnqs-Einstellungsdatei wählen.')
    if Path(v['rom']).suffix.lower() not in ('.3ds','.cci','.cxi') or program_id(v['rom'])!=TITLE:
        raise ValueError('Die Original-ROM wurde nicht als Pokémon Y erkannt (Title ID).')
    if 'randomized' in Path(v['rom']).stem.lower(): raise ValueError('Bitte keine bereits randomisierte ROM als Original auswählen.')
    if os.name=='nt':
        if Path(v['java']).name.lower()!='java.exe': raise ValueError('Bitte java.exe auswählen.')
        if require_azahar and Path(v['azahar']).suffix.lower()!='.exe': raise ValueError('Bitte azahar.exe auswählen.')
    if not str(c.get('output','')).strip(): raise ValueError('ROM-Ausgabeordner fehlt.')
    out=clean_path(c['output']); no_links(out)
    parent=save_parent(c['saveParent']); target=parent/TITLE_FOLDER; dest=out/DEST
    if dest.exists() and not dest.is_file(): raise ValueError('Die Ausgabe ist keine Datei.')
    if is_link(dest): raise ValueError('Ausgabe-ROM ist eine Verknüpfung.')
    if dest.resolve()==Path(v['rom']).resolve() or (dest.exists() and os.path.samefile(dest,v['rom'])): raise ValueError('Original-ROM und Ausgabe-ROM dürfen nicht identisch sein.')
    for p in [out,ROOT,DATA_DIR,*[Path(v[k]) for k in ('jar','rom','settings','java','azahar') if v.get(k)]]:
        if p.resolve().is_relative_to(target.resolve()): raise ValueError('Programmdateien liegen im zu löschenden Spielstandordner.')
    if create_output: out.mkdir(parents=True,exist_ok=True)
    if not out.is_dir(): raise ValueError(f'Ausgabeordner fehlt: {out}')
    v.update(output=str(out),saveParent=str(parent))
    return v


def assert_save_safe(target):
    if target.name.lower()!=TITLE_FOLDER or target.parent.name.lower()!='00040000' or target.parent.parent.name.lower()!='title':
        raise ValueError('Falscher Zielordner. Löschung verweigert.')
    no_links(target)
    if not target.exists(): return
    if not target.is_dir(): raise ValueError('Spielstandziel ist kein Ordner.')
    def fail(e): raise e
    for root,dirs,files in os.walk(target, followlinks=False,onerror=fail):
        for name in dirs+files:
            p=Path(root)/name
            if is_link(p): raise ValueError(f'Spielstand enthält eine Verknüpfung: {p}')


def running_emulators(c):
    if os.name!='nt': return []  # Windows is the supported release platform.
    raw=subprocess.check_output(['tasklist.exe','/FO','CSV','/NH'],creationflags=NO_WINDOW,timeout=15).decode('oem',errors='replace')
    names=[row[0].lower() for row in csv.reader(raw.splitlines()) if len(row)>=5]
    if not names: raise RuntimeError('Prozessliste konnte nicht geprüft werden.')
    explicit=Path(c.get('azahar','')).name.lower()
    return [n for n in names if n==explicit or n.startswith(('azahar','citra','lime3ds'))]


def assert_closed(c):
    if running_emulators(c): raise RuntimeError('Azahar ist noch geöffnet. Schließe den Emulator vollständig und versuche es erneut.')


def template_metadata():
    return TEMPLATE.with_suffix('.metadata')


def read_save_metadata(path):
    no_links(path)
    if not path.is_file() or path.stat().st_size != 16:
        raise ValueError('Azahar-Spielstand-Metadaten fehlen oder sind ungültig. Bitte vor der Starterwahl normal im Spiel speichern und die Vorlage erneut übernehmen.')
    data=path.read_bytes()
    if not int.from_bytes(data[:4],'little') or data[12] not in (0,1):
        raise ValueError('Ungültige Azahar-Spielstand-Metadaten.')
    return data


def import_start_template(c, source):
    closed_c=assert_closed(c)
    source=clean_path(source); no_links(source); no_links(TEMPLATE)
    if not source.is_file() or source.stat().st_size!=startsave.SIZE:
        raise ValueError('Wähle die normale, im Spiel gespeicherte main-Datei vor der Starterwahl.')
    data=source.read_bytes(); startsave.validate(data)
    metadata=read_save_metadata(source.parent.parent/'00000001.metadata')
    no_links(template_metadata())
    startsave.atomic_bytes(template_metadata(),metadata)
    startsave.atomic_bytes(TEMPLATE,data)


def remove_start_template():
    """Remove only the manager-owned template, never the active game save."""
    no_links(TEMPLATE); no_links(CONFIG); no_links(template_metadata())
    if template_metadata().exists() and not template_metadata().is_file(): raise ValueError('Vorlagen-Metadaten sind keine normale Datei.')
    if TEMPLATE.exists() and not TEMPLATE.is_file():
        raise ValueError('Startvorlage ist keine normale Datei.')
    if CONFIG.is_file():
        c=json.loads(CONFIG.read_text(encoding='utf-8-sig'))
        if not isinstance(c,dict): raise ValueError('config.json ist ungültig.')
        c.update(use_template=False,candy_stacks=0)
        atomic_json(CONFIG,c)
    TEMPLATE.unlink(missing_ok=True)
    template_metadata().unlink(missing_ok=True)


def generate(c, progress=lambda *args:None, runner=subprocess.run, closed=assert_closed):
    """Produce valid-looking CXI before replacing output/deleting only the Y save directory."""
    if PREVIEW:raise RuntimeError('Testversion: ROM und Spielstand bleiben unverändert.')
    c=validate(c)
    out=Path(c['output']); dest=out/DEST; target=Path(c['saveParent'])/TITLE_FOLDER
    closed(c); assert_save_safe(target)
    prepared=None; metadata=None
    if c.get('use_template'):
        no_links(TEMPLATE)
        if not TEMPLATE.is_file() or TEMPLATE.stat().st_size!=startsave.SIZE: raise ValueError('Startvorlage fehlt oder ist ungültig. Bitte neu importieren. Alter Spielstand unverändert.')
        prepared=startsave.prepare(TEMPLATE.read_bytes(),c.get('candy_stacks',2))
        # Old versions only stored main. Recover format info from the existing Y archive if available.
        meta=template_metadata()
        metadata=read_save_metadata(meta if meta.exists() else target/'data'/'00000001.metadata')
        if not meta.exists(): startsave.atomic_bytes(meta,metadata)
    if shutil.disk_usage(out).free < Path(c['rom']).stat().st_size: raise RuntimeError('Zu wenig freier Speicher für eine neue ROM.')
    progress(15,'Randomizer erstellt die neue ROM …')
    committed=False
    try:
        with tempfile.TemporaryDirectory(prefix='.soul-link-',dir=out) as folder:
            tmp=Path(folder)/DEST
            cmd=[c['java'],'-Xmx4608M','-jar',c['jar'],'cli','-s',c['settings'],'-i',c['rom'],'-o',str(tmp)]
            result=runner(cmd,cwd=str(Path(c['jar']).parent),capture_output=True,encoding='utf-8',errors='replace',creationflags=NO_WINDOW,timeout=1800)
            if result.returncode or not tmp.is_file() or tmp.stat().st_size<1048576 or program_id(tmp)!=TITLE:
                # Avoid exposing randomizer spoiler output; only include a bounded technical diagnostic.
                raise RuntimeError(f'Randomizer fehlgeschlagen (Exit-Code {result.returncode}) oder Ausgabe ungültig. Prüfe Java, ROM und .rnqs-Kompatibilität. Alter Spielstand unverändert.')
            if c.get('level_cap') is True:
                # The patcher sees only the private temporary ROM. A refusal
                # or interruption must happen before any live seed/save swap.
                progress(65,'Level-Cap · prüfe und patche neue ROM …')
                from levelcap import build_experimental_copy
                capped=Path(folder)/'LevelCap.cxi'
                try:
                    build_experimental_copy(tmp,capped)
                    if not capped.is_file() or program_id(capped)!=TITLE:
                        raise ValueError('Level-Cap-Ausgabe ungültig')
                except Exception as exc:
                    raise RuntimeError(f'Level-Cap konnte nicht sicher eingebaut werden: {exc}. Alter Seed und Spielstand unverändert. Für einen Seed ohne Level-Cap die Option im Randomizer deaktivieren.') from exc
                tmp=capped
            progress(75,'ROM geprüft. Prüfe Spielstand und Emulator erneut …')
            closed(c); assert_save_safe(target); no_links(out)
            if is_link(dest) or (dest.exists() and (not dest.is_file() or os.path.samefile(dest,c['rom']))): raise ValueError('Unsichere Ausgabe-ROM.')
            os.replace(tmp,dest); committed=True
            progress(90,'Alter Pokémon-Y-Spielstand wird gelöscht …')
            closed(c); assert_save_safe(target)
            if target.exists(): shutil.rmtree(target)
            if target.exists(): raise RuntimeError('Spielstandordner existiert weiterhin.')
            if prepared is not None:
                progress(95,'Startvorlage'+(' und Superbonbons' if c.get('candy_stacks',2) else '')+' werden eingesetzt …')
                closed(c); assert_save_safe(target)
                folder=target/'data'/'00000001'; folder.mkdir(parents=True,exist_ok=False)
                no_links(folder); startsave.atomic_bytes(folder/'main',prepared)
                startsave.atomic_bytes(folder.parent/'00000001.metadata',metadata)
                if (folder.parent/'00000001.metadata').read_bytes()!=metadata: raise RuntimeError('Metadaten konnten nicht vollständig geschrieben werden.')
                if (folder/'main').read_bytes()!=prepared: raise RuntimeError('Startvorlage konnte nicht vollständig geschrieben werden.')
    except Exception as e:
        if committed: raise RuntimeError(f'Neue ROM wurde bereits ersetzt; Reset nicht vollständig abgeschlossen. Azahar NICHT starten. {e}') from e
        raise
    progress(100,'Neue ROM bereit. '+('Startvorlage eingesetzt.' if prepared is not None else 'Spielstand zurückgesetzt.')+' Cheats unverändert.')
    return dest


NO_SEED = 'Kein Seed vorhanden. Erstelle einen neuen im Randomizer.'


def launch(c):
    # Starting an existing seed does not require the Randomizer, Java, original ROM
    # or a save-reset configuration. This path never modifies ROMs or saves.
    if PREVIEW: raise RuntimeError('Isolierte Testinstallation: Spielstart deaktiviert.')
    if not str(c.get('output','')).strip(): raise ValueError(NO_SEED)
    rom=clean_path(c['output'])/DEST
    if not rom.is_file(): raise ValueError(NO_SEED)
    no_links(rom)
    if program_id(rom)!=TITLE: raise ValueError('Der vorhandene Seed ist keine gültige Pokémon-Y-ROM. Erstelle einen neuen im Randomizer.')
    if c.get('rom') and Path(clean_path(c['rom'])).is_file() and os.path.samefile(rom,clean_path(c['rom'])):
        raise ValueError('Die Ausgabe-ROM entspricht der Original-ROM. Erstelle einen neuen Seed im Randomizer.')
    if not str(c.get('azahar','')).strip(): raise ValueError('Azahar-Pfad fehlt. Bitte unter Einstellungen → Pfade eintragen.')
    exe=clean_path(c['azahar'])
    if not exe.is_file() or (os.name=='nt' and exe.suffix.lower()!='.exe'):
        raise ValueError('Azahar nicht gefunden. Bitte unter Einstellungen → Pfade prüfen.')
    assert_closed({**c,'azahar':str(exe)})
    return subprocess.Popen([str(exe),str(rom)],cwd=str(exe.parent),creationflags=NO_WINDOW)


def fingerprint(c):
    return hashlib.sha256(Path(c['settings']).read_bytes()).hexdigest()


def discover(existing, *, roots=None):
    """Bounded local scan; candidates are suggestions, never authorize reset."""
    home=Path.home(); data=dict(existing)
    # The V2 PowerShell helper wrote its config inside internal/, whereas the GUI
    # looked at the parent. Recover either location from a uniquely found adjacent install.
    if roots is None and not any(data.get(k) for k in ('jar','rom','settings','saveParent')):
        previous=[]
        try:
            for d in ROOT.parent.iterdir():
                if d!=ROOT and d.is_dir() and ('soullink' in d.name.lower().replace('_','') or 'nuzlocke' in d.name.lower()):
                    if (d/'config.json').is_file() or (d/'internal'/'config.json').is_file(): previous.append(d)
        except OSError: pass
        if len(previous)==1:
            try:
                old=read_config(previous[0])
                for k in KEYS:
                    if not data.get(k) and old.get(k): data[k]=old[k]
            except (OSError,ValueError): pass
    candidates={k:set() for k in ('jar','rom','settings','java','azahar','saveParent','output')}
    def add(k,p):
        try:
            if p.exists(): candidates[k].add(str(p.resolve()))
        except OSError: pass
    if roots is None:
        roots=[ROOT,ROOT.parent,home/'Desktop',home/'Downloads',home/'Documents']
        for v in ('ProgramFiles','ProgramFiles(x86)','LOCALAPPDATA'):
            if os.environ.get(v):
                b=Path(os.environ[v]); roots += [b/'Azahar',b/'Programs'/'Azahar',b/'Java',b/'Eclipse Adoptium',b/'Microsoft',b/'BellSoft']
        if os.environ.get('OneDrive'): roots += [Path(os.environ['OneDrive'])/'Desktop',Path(os.environ['OneDrive'])/'Documents']
    java=shutil.which('java.exe') or shutil.which('java')
    if java: add('java',Path(java))
    if os.environ.get('JAVA_HOME'): add('java',Path(os.environ['JAVA_HOME'])/'bin'/('java.exe' if os.name=='nt' else 'java'))
    az=shutil.which('azahar.exe')
    if az: add('azahar',Path(az))
    for k in ('jar','rom','settings','azahar','java'):
        if data.get(k): roots=list(roots)+[clean_path(data[k]).parent]
    skip={'node_modules','.git','__pycache__','sdmc','nand','cheats','savestates','states','appdata','windows','venv','.venv','cache'}
    visited=set(); start=time.monotonic(); max_entries=22000; count=0
    for base in dict.fromkeys(map(Path,roots)):
        if not base.is_dir() or time.monotonic()-start>7: continue
        for root,dirs,files in os.walk(base,followlinks=False):
            p=Path(root); count+=len(files)+len(dirs)
            if time.monotonic()-start>7 or count>max_entries: break
            if str(p).casefold() in visited: dirs[:]=[]; continue
            visited.add(str(p).casefold())
            dirs[:]=[d for d in dirs if d.lower() not in skip and not d.startswith('.') and not is_link(p/d)] if len(p.parts)-len(base.parts)<4 else []
            for name in files:
                low=name.lower(); f=p/name
                if low=='pokerandozx.jar': add('jar',f)
                elif low=='azahar.exe': add('azahar',f)
                elif low=='java.exe': add('java',f)
                elif low.endswith('.rnqs'): add('settings',f)
                elif low==DEST.lower(): add('output',p)
                elif low.endswith(('.3ds','.cci','.cxi')) and not any(x in low for x in ('random','seed','backup')):
                    try:
                        if program_id(f)==TITLE: add('rom',f)
                    except OSError: pass
    # Default and portable Azahar data, never search or open cheat files.
    storage=[]
    for var in ('APPDATA','LOCALAPPDATA'):
        if os.environ.get(var): storage.append(Path(os.environ[var])/'Azahar'/'sdmc')
    for p in candidates['azahar'] | ({data['azahar']} if data.get('azahar') else set()): storage.append(Path(p).parent/'user'/'sdmc')
    for sd in storage:
        for p in sd.glob('Nintendo 3DS/*/*/title/00040000'):
            if p.is_dir(): add('saveParent',p)
    if data.get('saveParent'):
        try: data['saveParent']=str(save_parent(data['saveParent']))
        except Exception: pass
    for k,vals in candidates.items():
        if not data.get(k) or not clean_path(data[k]).exists():
            if k=='java' and java: data[k]=str(Path(java).resolve())
            elif len(vals)==1: data[k]=next(iter(vals))
    if not data.get('output'): data['output']=str(ROOT/'ROMs')
    return data,{k:sorted(v) for k,v in candidates.items()}
