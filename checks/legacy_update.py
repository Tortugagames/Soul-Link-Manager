"""Exercise the actual V4.6.3 updater against the complete V5 checkout."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

root = Path(__file__).resolve().parents[1]
old = sys.argv[1] if len(sys.argv)>1 else "e0f4a142167716b1b92a293912da97a7ad3791b2"
old_version = sys.argv[2] if len(sys.argv)>2 else "4.6.3"
manifest = json.loads((root / "update.json").read_text(encoding="utf-8"))
target_version = manifest["version"]

with tempfile.TemporaryDirectory() as folder:
    install = Path(folder) / "legacy"
    install.mkdir()
    raw = subprocess.check_output(["git", "archive", "--format=zip", old, "app", "Start_Manager.bat"], cwd=root)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        z.extractall(install)
    sys.path.insert(0, str(install / "app"))
    import updater
    assert updater.VERSION == old_version
    data = Path(folder) / "personal-data"
    data.mkdir()
    sentinel = data / "tracker.json"
    sentinel.write_bytes(b'{"run":7}')
    def get(url, limit):
        path = url.split("/app/", 1)[1]
        value = (root / "app" / path).read_bytes()
        assert len(value) <= limit
        return value
    work = updater.stage(manifest, root=install, get=get, base="https://example.invalid/")
    updater.swap(install, work)
    assert sentinel.read_bytes() == b'{"run":7}'
    for name, digest in manifest["files"].items():
        assert hashlib.sha256((install / "app" / name).read_bytes()).hexdigest() == digest
    subprocess.run([sys.executable, "-c", "import manager, version; assert version.VERSION == " + repr(target_version)],
                   cwd=install / "app", check=True)
    updater.rollback(install, work)
    assert sentinel.read_bytes() == b'{"run":7}'
    subprocess.run([sys.executable, "-c", "import version; assert version.VERSION == " + repr(old_version)],
                   cwd=install / "app", check=True)
print(f"Actual {old_version} updater staged and swapped all {target_version} source files, imported target, and rolled back successfully.")
