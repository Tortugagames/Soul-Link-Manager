"""Public GitHub version manifest. Download and verify code only, then restart.
No configs, saves, ROMs, cheats or statistics are included in the update.
"""
import base64, hashlib, json, logging, os, re, secrets, shutil, ssl, subprocess, sys, tempfile, time, urllib.request, urllib.parse
from pathlib import Path
from version import VERSION, REPOSITORY, BRANCH
ROOT=Path(__file__).resolve().parent.parent
REQUIRED={'manager.py','core.py','engine.py','startsave.py','localdata.py','updater.py','version.py','desktop.py','design.py','live.py','lobbies.py','lobby_session.py','game_profiles.py','seed_transaction.py','seed_participant.py','v5_runtime.py','v5_ui.py','v5_simulator.py','online.py','online_crypto.py','online_tls.py','levelcap.py'}
MAX_FILE=8*1024*1024
MAX_TOTAL=30*1024*1024
API_REFRESH=180 # 2 unauthenticated API requests per 3 minutes, plus installation
_api_checked=None
_api_manifest=None

def version_key(v):
    if not isinstance(v,str) or not re.fullmatch(r'\d{1,5}\.\d{1,5}\.\d{1,5}',v): raise ValueError('Ungültige Versionsnummer.')
    return tuple(map(int,v.split('.')))

def base_url(repo=REPOSITORY,branch=BRANCH):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repo) or not re.fullmatch(r'[A-Za-z0-9_.-]+',branch): raise ValueError('Ungültige GitHub-Adresse.')
    return f'https://raw.githubusercontent.com/{repo}/{branch}/'

def download_context():
    # Lazy import: the standalone swap helper never downloads anything.
    # Preserve the platform's trusted roots and hostname checks, without a
    # global SSL monkeypatch or a fallback that skips verification.
    if os.name == 'nt':
        from online_tls import SSLContext
        context = SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    else:
        context = ssl.create_default_context()
    if context.verify_mode != ssl.CERT_REQUIRED or not context.check_hostname:
        raise RuntimeError('Unsichere HTTPS-Konfiguration abgelehnt.')
    return context

def fetch(url, limit=MAX_FILE):
    host=urllib.parse.urlsplit(url).hostname
    if host not in ('raw.githubusercontent.com','api.github.com') or not url.startswith('https://'):
        raise ValueError('Unerwartete Downloadadresse.')
    url += ('&' if '?' in url else '?') + 'slm=' + secrets.token_hex(8)
    headers={'User-Agent':'SoulLinkManager-Updater','Cache-Control':'no-cache, no-store, max-age=0','Pragma':'no-cache'}
    if host=='api.github.com':headers['Accept']='application/vnd.github+json'
    req=urllib.request.Request(url,headers=headers)
    with urllib.request.urlopen(req,timeout=12,context=download_context()) as r:
        target=urllib.parse.urlsplit(r.geturl())
        if target.scheme!='https' or target.hostname!=host:raise ValueError('Unerwartete Downloadadresse.')
        b=r.read(limit+1)
    if len(b)>limit: raise ValueError('Update-Datei ist zu groß.')
    return b

def api_base():
    base_url() # validate repository and branch names
    return f'https://api.github.com/repos/{REPOSITORY}/'

def valid_commit(value):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9a-f]{40}',value):raise ValueError('Ungültiger GitHub-Commit.')
    return value

def api_content(commit,path,limit=MAX_FILE,get=None):
    get=get or fetch
    commit=valid_commit(commit)
    if path!='update.json' and not re.fullmatch(r'app/[A-Za-z_][A-Za-z0-9_]*\.py',path):raise ValueError('Unzulässiger Update-Pfad.')
    url=api_base()+'contents/'+path+'?ref='+commit
    obj=json.loads(get(url,limit*2+8192))
    if obj.get('type')!='file' or obj.get('encoding')!='base64' or obj.get('path')!=path:raise ValueError('Ungültige GitHub-Dateiantwort.')
    b=base64.b64decode(''.join(obj['content'].split()),validate=True)
    if len(b)>limit or obj.get('size')!=len(b):raise ValueError('Ungültige GitHub-Dateigröße.')
    return b

def pinned_manifest(get=None):
    get=get or fetch
    ref=json.loads(get(api_base()+'git/ref/heads/'+BRANCH,256*1024))
    if ref.get('ref')!='refs/heads/'+BRANCH or ref.get('object',{}).get('type')!='commit':raise ValueError('Ungültige GitHub-Branch-Antwort.')
    commit=valid_commit(ref['object']['sha'])
    m=check_manifest(json.loads(api_content(commit,'update.json',256*1024,get)))
    return {**m,'_commit':commit}

def check_manifest(m):
    if not isinstance(m,dict): raise ValueError('Ungültiges Update-Manifest.')
    version_key(m.get('version'))
    files=m.get('files')
    if not isinstance(files,dict) or not REQUIRED.issubset(files) or len(files)>80: raise ValueError('Unvollständiges Update.')
    for name,digest in files.items():
        # Only plain program source files, no traversal or personal data.
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*\.py',name) or name.lower() in {'config.py','tracker.py','secrets.py','credentials.py'}: raise ValueError('Unzulässige Update-Datei.')
        if not isinstance(digest,str) or not re.fullmatch(r'[a-f0-9]{64}',digest): raise ValueError('Ungültige Prüfsumme.')
    if len({n.lower() for n in files})!=len(files): raise ValueError('Doppelte Dateinamen.')
    return m

def check(get=None, base=None):
    global _api_checked,_api_manifest
    if get is not None or base is not None:
        get=get or fetch; base=base or base_url()
        manifest=check_manifest(json.loads(get(base+'update.json',256*1024)))
        return manifest if version_key(manifest['version'])>version_key(VERSION) else None
    # Keep the 10-second raw check, with a rate-limited authoritative API check
    # even when raw incorrectly reports the installed version as current.
    raw=None; error=None
    try:raw=check_manifest(json.loads(fetch(base_url()+'update.json',256*1024)))
    except Exception as e:error=e
    now=time.monotonic()
    if _api_checked is None or now-_api_checked>=API_REFRESH:
        _api_checked=now
        try:_api_manifest=pinned_manifest()
        except Exception as e:logging.warning('GitHub API Versionsprüfung: %s',e)
    candidates=[m for m in (_api_manifest,raw) if m is not None]
    if not candidates:raise error or RuntimeError('Update-Server nicht erreichbar.')
    manifest=max(candidates,key=lambda m:version_key(m['version']))
    return manifest if version_key(manifest['version'])>version_key(VERSION) else None

def stage(manifest, root=ROOT, get=None, base=None):
    manifest=check_manifest(manifest); root=Path(root)
    production=get is None and base is None
    get=get or fetch
    commit=None
    if production:
        # Resolve one immutable GitHub revision at installation time. Never
        # trust a mutable branch URL or mix its files with a cached manifest.
        wanted=version_key(manifest['version'])
        manifest=pinned_manifest(get)
        commit=manifest['_commit']
        if version_key(manifest['version'])<wanted:raise ValueError('GitHub-Stand hat sich geändert. Bitte erneut prüfen.')
        base=base_url(branch=commit)
    else:base=base or base_url()
    if version_key(manifest['version'])<=version_key(VERSION): raise ValueError('Keine neuere Version.')
    work=Path(tempfile.mkdtemp(prefix='.slm-update-',dir=root)); app=work/'new_app'; app.mkdir()
    try:
        total=0
        for name,digest in manifest['files'].items():
            actual='kein Download'; b=None
            for attempt in range(3):
                try:
                    candidate=get(base+'app/'+name,MAX_FILE)
                    actual=hashlib.sha256(candidate).hexdigest()
                    if actual==digest:b=candidate;break
                except Exception as e:
                    if not production:raise
                    logging.warning('Raw-Download %s: %s',name,e)
                if attempt<2:time.sleep(.25*(attempt+1))
            if b is None and commit:
                # Independent transport for the exact same immutable commit.
                try:
                    candidate=api_content(commit,'app/'+name,MAX_FILE,get)
                    actual=hashlib.sha256(candidate).hexdigest()
                    if actual==digest:b=candidate
                except Exception as e:logging.warning('API-Dateidownload %s: %s',name,e)
            if b is None:
                logging.error('Update-Prüfsumme %s Commit=%s erwartet=%s erhalten=%s',name,commit,digest,actual)
                raise ValueError(f'Update-Datei stimmt nicht mit der Prüfsumme überein: {name}. Bitte erneut versuchen.')
            total+=len(b)
            if total>MAX_TOTAL:raise ValueError('Update ist zu groß.')
            compile(b,name,'exec'); (app/name).write_bytes(b)
        if not re.search(r'^VERSION\s*=\s*[\'\"]'+re.escape(manifest['version'])+r'[\'\"]\s*$',(app/'version.py').read_text(encoding='utf-8'),re.M): raise ValueError('Versionsnummer stimmt nicht überein.')
        (app/'_installed_manifest.json').write_text(json.dumps(manifest),encoding='utf-8')
        # Helper is copied from the installed, trusted app, outside the directory being replaced.
        shutil.copyfile(Path(__file__),work/'apply_update.py')
        shutil.copyfile(Path(__file__).with_name('version.py'),work/'version.py')
        return work
    except BaseException:
        shutil.rmtree(work,ignore_errors=True); raise

def ensure_program_only(app):
    app=Path(app)
    if app.is_symlink() or not app.is_dir(): raise ValueError('Programmordner ist ungültig.')
    for p in app.iterdir():
        if p.is_symlink(): raise ValueError(f'Verknüpfung im Programmordner: {p.name}')
        if p.name=='__pycache__' and p.is_dir(): continue
        if p.is_file() and (p.name in REQUIRED or p.name in {'test_manager.py','test_updater.py','test_desktop.py','test_live.py','test_lobbies.py','test_lobby_session.py','test_seed_transaction.py','test_game_profiles.py','test_distributed_seed.py','test_v5_runtime.py','test_v5_simulator.py','test_v5_ui.py','test_online.py','test_levelcap.py','_installed_manifest.json'}): continue
        if p.is_file() and (app/'_installed_manifest.json').is_file():
            old=check_manifest(json.loads((app/'_installed_manifest.json').read_text(encoding='utf-8')))
            if p.name in old['files']: continue
        raise ValueError(f'Unbekannte Datei im Programmordner: {p.name}. Update abgebrochen, damit keine Daten verloren gehen.')

def wait_parent(pid, timeout=30):
    if os.name=='nt':
        import ctypes
        k=ctypes.WinDLL('kernel32',use_last_error=True)
        k.OpenProcess.argtypes=[ctypes.c_ulong,ctypes.c_int,ctypes.c_ulong]; k.OpenProcess.restype=ctypes.c_void_p
        k.WaitForSingleObject.argtypes=[ctypes.c_void_p,ctypes.c_ulong]; k.WaitForSingleObject.restype=ctypes.c_ulong
        k.CloseHandle.argtypes=[ctypes.c_void_p]
        h=k.OpenProcess(0x00100000,False,pid)
        if not h:
            if ctypes.get_last_error()==87: return
            raise OSError('Der laufende Manager konnte nicht geprüft werden.')
        try:
            if k.WaitForSingleObject(h,timeout*1000)!=0: raise TimeoutError('Manager wurde nicht beendet.')
        finally:k.CloseHandle(h)
    else:
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            try:os.kill(pid,0)
            except ProcessLookupError:return
            time.sleep(.2)
        raise TimeoutError('Manager wurde nicht beendet.')

def swap(root,work):
    root,work=Path(root),Path(work); current=root/'app'; backup=work/'old_app'; new=work/'new_app'
    ensure_program_only(current)
    os.replace(current,backup)
    try:os.replace(new,current)
    except BaseException:os.replace(backup,current); raise
    return backup

def rollback(root,work):
    root,work=Path(root),Path(work); backup=work/'old_app'; current=root/'app'
    if backup.exists():
        if current.exists():os.replace(current,work/'failed_app')
        os.replace(backup,current)

def notify(text):
    if os.name=='nt':
        import ctypes
        ctypes.windll.user32.MessageBoxW(None,str(text),'Soul Link Manager – Update',0x10)
    else: print(text,file=sys.stderr)

def gui_python():
    p=Path(sys.executable); q=p.with_name('pythonw.exe')
    return str(q if os.name=='nt' and q.is_file() else p)

def start_helper(work, root=ROOT):
    return subprocess.Popen([gui_python(),str(Path(work)/'apply_update.py'),'--apply',str(root),str(work),str(os.getpid())],cwd=str(root),creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))

def helper(root,work,pid):
    root,work=Path(root),Path(work); child=None; installed=False
    try:
        wait_parent(pid); swap(root,work); installed=True
        ready=work/'ready'; env=dict(os.environ,SLM_UPDATE_READY=str(ready))
        child=subprocess.Popen([gui_python(),str(root/'app'/'manager.py')],cwd=str(root),env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        deadline=time.monotonic()+40
        while time.monotonic()<deadline:
            if ready.is_file():
                # Old code is only discarded after the new UI initialized.
                shutil.rmtree(work/'old_app',ignore_errors=True); return 0
            if child.poll() is not None:break
            time.sleep(.25)
        raise RuntimeError('Neue Version konnte nicht gestartet werden.')
    except Exception as e:
        if child and child.poll() is None:child.terminate(); child.wait(timeout=10)
        try:
            if installed:rollback(root,work)
            if installed:subprocess.Popen([gui_python(),str(root/'app'/'manager.py')],cwd=str(root),creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            notify(f'Update fehlgeschlagen: {e}\nDie alte Programmversion bleibt erhalten.')
        except Exception as rb:notify(f'Update fehlgeschlagen: {e}\nWiederherstellung fehlgeschlagen: {rb}\nSicherung: {work}/old_app')
        return 1
    finally:
        # On Windows the running helper may remain locked; harmless temp code only.
        if not (work/'old_app').exists():shutil.rmtree(work,ignore_errors=True)

if __name__=='__main__' and len(sys.argv)==5 and sys.argv[1]=='--apply':
    sys.exit(helper(sys.argv[2],sys.argv[3],int(sys.argv[4])))
