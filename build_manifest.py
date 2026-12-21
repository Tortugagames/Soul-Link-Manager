"""Run before publishing a version. Never adds personal data to the repository."""
from pathlib import Path
import hashlib, json, runpy
root=Path(__file__).resolve().parent
version=runpy.run_path(str(root/'app'/'version.py'))['VERSION']
files=('manager.py','core.py','engine.py','startsave.py','localdata.py','updater.py','version.py','desktop.py','design.py','live.py','lobbies.py','lobby_session.py','game_profiles.py','seed_transaction.py','seed_participant.py','v5_runtime.py','v5_ui.py','v5_simulator.py','online.py','online_crypto.py','online_tls.py','levelcap.py')
manifest={'version':version,'files':{n:hashlib.sha256((root/'app'/n).read_bytes()).hexdigest() for n in files}}
(root/'update.json').write_bytes((json.dumps(manifest,indent=2)+'\n').encode('utf-8'))
