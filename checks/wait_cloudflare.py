"""Require the Cloudflare check for this exact Main commit before online smoke."""
import json
import os
import time
from urllib.request import Request, urlopen

repo = os.environ["GITHUB_REPOSITORY"]
sha = os.environ["GITHUB_SHA"]
url = f"https://api.github.com/repos/{repo}/commits/{sha}/check-runs?per_page=100"
deadline = time.monotonic() + 150
while time.monotonic() < deadline:
    req = Request(url, headers={
        "Authorization": "Bearer " + os.environ["GH_TOKEN"],
        "Accept": "application/vnd.github+json",
        "User-Agent": "SoulLinkManager-release-check",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    with urlopen(req, timeout=10) as response:
        checks = json.load(response)["check_runs"]
    matches = [c for c in checks if c["name"] == "Workers Builds: soul-link-relay"
               and c["head_sha"] == sha and c.get("app", {}).get("slug") == "cloudflare-workers-and-pages"]
    # Cloudflare app slugs may change; accept the exact check name only from
    # a Cloudflare-owned dashboard URL and app name if the known slug differs.
    if not matches:
        matches = [c for c in checks if c["name"] == "Workers Builds: soul-link-relay"
                   and c["head_sha"] == sha
                   and (c.get("details_url") or "").startswith("https://dash.cloudflare.com/")
                   and "cloudflare" in (c.get("app", {}).get("name") or "").lower()]
    if matches:
        check = max(matches, key=lambda c: c["id"])
        print("Cloudflare:", check["status"], check.get("conclusion"), flush=True)
        if check["status"] == "completed":
            if check["conclusion"] != "success":
                raise SystemExit("Cloudflare production deployment did not succeed.")
            print("PASS: Cloudflare deployment of exact Main commit", sha, flush=True)
            break
    else:
        print("Cloudflare check not yet reported for this commit", flush=True)
    time.sleep(8)
else:
    raise SystemExit("Cloudflare deployment not verified within bounded wait.")
