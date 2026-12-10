"""Exercise the actual production updater HTTPS path against GitHub."""
import hashlib
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import updater

manifest = updater.pinned_manifest()
assert manifest["version"] == updater.VERSION, "Production manifest version mismatch"
commit = manifest["_commit"]
assert commit == __import__("os").environ["GITHUB_SHA"], "Production commit mismatch"
raw = updater.fetch(updater.base_url(branch=commit) + "app/version.py")
api = updater.api_content(commit, "app/version.py")
assert raw == api
assert hashlib.sha256(raw).hexdigest() == manifest["files"]["version.py"]
print("PASS: verified native HTTPS GitHub API and Raw downloads, exact commit and SHA-256", flush=True)
