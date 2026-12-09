"""Per-Windows-user data, never distributed in an update."""
import os, json, shutil, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
STABLE_DIR = Path(os.environ.get('LOCALAPPDATA') or (Path.home()/'.local'/'share'))/'SoulLinkManager'
PREVIEW = os.environ.get('SLM_DEV_PROFILE')=='1' or (ROOT/'DEV_PREVIEW').is_file()
DATA_DIR = STABLE_DIR.with_name('SoulLinkManager-Dev44') if PREVIEW else STABLE_DIR
NAMES = ('config.json','tracker.json','start_template.bin','azahar_path.txt')

def legacy_files(folder):
    folder = Path(folder)
    files = {}
    for name in NAMES:
        for p in (folder/name, folder/'internal'/name):
            if p.is_file():
                files[name]=p
                break
    return files

def candidates(root):
    root=Path(root)
    if legacy_files(root): return [root]
    result=[]
    try:
        for d in root.parent.iterdir():
            if d==root or not d.is_dir(): continue
            if not ('soullink' in d.name.lower().replace('_','').replace(' ','') or 'nuzlocke' in d.name.lower()): continue
            if legacy_files(d) and ((d/'app'/'manager.py').is_file() or (d/'manager.py').is_file() or (d/'Neuer_Run.bat').is_file()): result.append(d)
    except OSError: pass
    return sorted(result)

def copy_missing(source, dest):
    dest=Path(dest); dest.mkdir(parents=True,exist_ok=True)
    copied=[]
    for name,p in legacy_files(source).items():
        target=dest/name
        if target.exists(): continue
        # Reject malformed JSON without erasing the original file.
        if name.endswith('.json'):
            if not isinstance(json.loads(p.read_text(encoding='utf-8-sig')),dict): raise ValueError(f'Ungültige alte Datei: {p}')
        fd,tmp=tempfile.mkstemp(prefix='.migration-',dir=dest); os.close(fd)
        try:
            shutil.copyfile(p,tmp)
            if not target.exists(): os.replace(tmp,target); copied.append(name)
        finally: Path(tmp).unlink(missing_ok=True)
    return copied

def prepare(root=ROOT, dest=DATA_DIR, choose=None):
    dest=Path(dest); dest.mkdir(parents=True,exist_ok=True)
    if PREVIEW:
        # Copy only configuration; never change the stable tracker or game saves.
        if not (dest/'config.json').exists() and (STABLE_DIR/'config.json').is_file():
            shutil.copyfile(STABLE_DIR/'config.json',dest/'config.json')
        return []
    marker=dest/'.migration-v42'
    if marker.exists(): return []
    # Already-established local profiles must never be merged with a different old run.
    if any((dest/n).exists() for n in NAMES):
        marker.touch(); return []
    options=candidates(root)
    source=options[0] if len(options)==1 else (choose(options) if choose else None)
    copied=copy_missing(source,dest) if source else []
    marker.touch()
    return copied
