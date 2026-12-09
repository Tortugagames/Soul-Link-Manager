"""Windows integration; no persistent console, no game data changes."""
import base64, json, os, sys, subprocess, logging, ctypes, hashlib
from pathlib import Path
from localdata import DATA_DIR, PREVIEW
from version import VERSION
ROOT=Path(__file__).resolve().parent.parent
TITLE='Soul Link Manager – V4.4 Test' if PREVIEW else 'Soul Link Manager'
APP_ID='Tortugagames.SoulLinkManager.Dev44' if PREVIEW else 'Tortugagames.SoulLinkManager'
PREF=DATA_DIR/'appearance.json'
ICON=DATA_DIR/'SoulLinkManager.ico'
ICON_DATA = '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'

def prefs():
    try:
        val=json.loads(PREF.read_text(encoding='utf-8'))
        return val if isinstance(val,dict) else {}
    except (OSError,ValueError): return {}

def save_prefs(values):
    from engine import atomic_json
    DATA_DIR.mkdir(parents=True,exist_ok=True); atomic_json(PREF,values)

def icon_file():
    DATA_DIR.mkdir(parents=True,exist_ok=True)
    raw=base64.b64decode(ICON_DATA)
    if not ICON.is_file() or ICON.read_bytes()!=raw:
        from startsave import atomic_bytes
        atomic_bytes(ICON,raw)
    return ICON

def init_logging():
    DATA_DIR.mkdir(parents=True,exist_ok=True)
    from logging.handlers import RotatingFileHandler
    h=RotatingFileHandler(DATA_DIR/'manager.log',maxBytes=512000,backupCount=2,encoding='utf-8')
    logging.basicConfig(level=logging.INFO,handlers=[h],format='%(asctime)s %(levelname)s %(message)s')

def python_gui():
    p=Path(sys.executable)
    q=p.with_name('pythonw.exe')
    if os.name=='nt' and not q.is_file() and p.name.lower()!='pythonw.exe':raise FileNotFoundError('pythonw.exe fehlt. Bitte die normale Windows-Python-Installation verwenden.')
    return str(q if os.name=='nt' and q.is_file() else p)

_mutex=None

def acquire_instance():
    global _mutex
    if os.name!='nt': return True
    k=ctypes.WinDLL('kernel32',use_last_error=True); k.CreateMutexW.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p]; k.CreateMutexW.restype=ctypes.c_void_p; k.CloseHandle.argtypes=[ctypes.c_void_p]
    h=k.CreateMutexW(None,False,'Local\\'+APP_ID)
    err=ctypes.get_last_error()
    if not h: raise OSError('Windows-Instanzprüfung fehlgeschlagen.')
    if err==183:
        k.CloseHandle(h); u=ctypes.windll.user32; u.FindWindowW.argtypes=[ctypes.c_wchar_p,ctypes.c_wchar_p]; u.FindWindowW.restype=ctypes.c_void_p; hwnd=u.FindWindowW(None,TITLE)
        if hwnd:
            u.ShowWindow.argtypes=[ctypes.c_void_p,ctypes.c_int]; u.SetForegroundWindow.argtypes=[ctypes.c_void_p]; u.ShowWindow(hwnd,9); u.SetForegroundWindow(hwnd)
        return False
    _mutex=h; ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID); return True

def set_icon(window):
    if os.name=='nt': window.iconbitmap(default=str(icon_file()))

def shortcut_path():
    return Path(os.environ['APPDATA'])/'Microsoft'/'Windows'/'Start Menu'/'Programs'/'Soul Link Manager.lnk'

LEGACY_START_SHA='11b67ea4a6a51f60b9f151921b76baf2f6036b88cd1a9e2acd344a7a12664a94'
NEW_LAUNCHER='@echo off\ncd /d "%~dp0"\nwhere pyw >nul 2>nul\nif not errorlevel 1 (\n    start "" pyw -3 "%~dp0app\\manager.py"\n    exit /b\n)\nwhere pythonw >nul 2>nul\nif not errorlevel 1 (\n    start "" pythonw "%~dp0app\\manager.py"\n    exit /b\n)\necho Python 3.10 oder neuer wurde nicht gefunden.\npause\n'

def repair_launcher():
    p=ROOT/'Start_Manager.bat'
    if not p.exists() or (p.is_file() and hashlib.sha256(p.read_bytes().replace(b'\r\n',b'\n').replace(b'\n',b'\r\n')).hexdigest()==LEGACY_START_SHA):
        from startsave import atomic_bytes
        atomic_bytes(p,NEW_LAUNCHER.replace('\n','\r\n').encode('ascii'))

def install_shortcut(force=False):
    if PREVIEW or os.name!='nt': return False
    try:repair_launcher()
    except OSError:logging.exception('Launcher konnte nicht aktualisiert werden')
    icon=icon_file(); link=shortcut_path(); link.parent.mkdir(parents=True,exist_ok=True)
    stamp=DATA_DIR/'shortcut.json'; desired={'target':python_gui(),'script':str(ROOT/'app'/'manager.py'),'icon':str(icon),'version':VERSION}
    try: current=json.loads(stamp.read_text(encoding='utf-8'))
    except (OSError,ValueError): current={}
    if not force and link.is_file() and current==desired: return True
    # WScript Shell writes a real .lnk; the hidden, short-lived helper exits immediately.
    env=dict(os.environ,SLM_LINK=str(link),SLM_PY=desired['target'],SLM_SCRIPT=desired['script'],SLM_ROOT=str(ROOT),SLM_ICON=str(icon))
    code="$w=New-Object -ComObject WScript.Shell; $s=$w.CreateShortcut($env:SLM_LINK); $s.TargetPath=$env:SLM_PY; $s.Arguments='\"'+$env:SLM_SCRIPT+'\"'; $s.WorkingDirectory=$env:SLM_ROOT; $s.IconLocation=$env:SLM_ICON+',0'; $s.Description='Soul Link Manager'; $s.Save()"
    subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-WindowStyle','Hidden','-Command',code],env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),capture_output=True,check=True,timeout=15)
    if not link.is_file(): raise RuntimeError('Startmenü-Verknüpfung konnte nicht erstellt werden.')
    from engine import atomic_json
    atomic_json(stamp,desired); return True


def _chrome_handles(window):
    """Use the real Tk top-level HWND, not the child drawing surface."""
    user=ctypes.WinDLL('user32',use_last_error=True)
    user.GetAncestor.argtypes=[ctypes.c_void_p,ctypes.c_uint];user.GetAncestor.restype=ctypes.c_void_p
    hwnd=user.GetAncestor(window.winfo_id(),2)
    if not hwnd:raise OSError('Fensterhandle nicht verfügbar')
    return user,hwnd


def dark_caption(window, background, foreground):
    if os.name!='nt':return
    try:
        _,hwnd=_chrome_handles(window);dwm=ctypes.WinDLL('dwmapi')
        dwm.DwmSetWindowAttribute.argtypes=[ctypes.c_void_p,ctypes.c_uint,ctypes.c_void_p,ctypes.c_uint]
        def colorref(s):
            r,g,b=bytes.fromhex(s[1:]);return r|(g<<8)|(b<<16)
        dark=ctypes.c_int(int(sum(bytes.fromhex(background[1:]))<384))
        for attr,value in ((20,dark),(35,ctypes.c_uint(colorref(background))),(36,ctypes.c_uint(colorref(foreground)))):
            dwm.DwmSetWindowAttribute(hwnd,attr,ctypes.byref(value),ctypes.sizeof(value))
    except (OSError,ValueError,AttributeError):logging.debug('Native Titelleistenfarbe nicht verfügbar',exc_info=True)


def integrated_chrome(window, background, foreground):
    """Remove only the caption, preserving native resizable frame/taskbar/system menu.
    Fall back to the normal Windows caption if the native change is rejected.
    """
    if os.name!='nt':return False
    dark_caption(window,background,foreground)
    try:
        user,hwnd=_chrome_handles(window)
        user.GetWindowLongW.argtypes=[ctypes.c_void_p,ctypes.c_int];user.GetWindowLongW.restype=ctypes.c_long
        user.SetWindowLongW.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_long];user.SetWindowLongW.restype=ctypes.c_long
        user.SetWindowPos.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_uint];user.SetWindowPos.restype=ctypes.c_int
        style=user.GetWindowLongW(hwnd,-16);caption=0x00C00000;framechanged=0x0037
        if not style&caption:return True
        ctypes.set_last_error(0);previous=user.SetWindowLongW(hwnd,-16,style&~caption)
        if not previous and ctypes.get_last_error():return False
        if not user.SetWindowPos(hwnd,None,0,0,0,0,framechanged) or user.GetWindowLongW(hwnd,-16)&caption:
            user.SetWindowLongW(hwnd,-16,style);user.SetWindowPos(hwnd,None,0,0,0,0,framechanged);return False
        return True
    except (OSError,AttributeError,ValueError):
        logging.exception('Integrierte Titelleiste nicht verfügbar');return False


def drag_caption(window):
    if os.name!='nt':return False
    try:
        user,hwnd=_chrome_handles(window);user.ReleaseCapture();user.SendMessageW.argtypes=[ctypes.c_void_p,ctypes.c_uint,ctypes.c_size_t,ctypes.c_ssize_t];user.SendMessageW.restype=ctypes.c_ssize_t
        x,y=window.winfo_pointerxy();user.SendMessageW(hwnd,0x00A1,2,((y&0xffff)<<16)|(x&0xffff));return True
    except (OSError,AttributeError):return False
